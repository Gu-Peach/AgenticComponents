"""Expand finite task rows to a partial order and validate *executed* preconditions.
Purely offline. This extra monitor is not used to choose or regenerate submissions.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from ac3.core import require


class DynamicValue(ValueError):
    """The input requires a runtime-only provider."""


def value(expr, scope):
    kind = expr["kind"]
    if kind == "literal":
        return expr["value"]
    if kind == "ref":
        return scope.get(expr["name"], expr["name"])
    if kind == "field":
        obj = value(expr["base"], scope)
        return obj[expr["field"]] if isinstance(obj, dict) else str(obj) + "." + expr["field"]
    if kind in ("add", "sub"):
        a, b = value(expr["left"], scope), value(expr["right"], scope)
        return a + b if kind == "add" else a - b
    args = [value(v, scope) for v in expr.get("args", [])]
    kw = {k: value(v, scope) for k, v in expr.get("kwargs", {}).items()}
    if kind == "select":
        return [v for v in args[0] if all(v.get(k) == x for k, x in kw.items())]
    if kind == "chunks":
        step = kw["size"]
        return [args[0][j : j + step] for j in range(0, len(args[0]), step)]
    if kind == "quantity":
        return {"value": args[0], "unit": args[1]}
    if kind == "subject_id":
        return scope["$identity"][args[0]]
    if kind in ("eq", "ne"):
        return (args[0] == args[1]) == (kind == "eq")
    if kind == "payload":
        return kw
    raise DynamicValue(kind)


def expand(tree, task):
    """Join all parallel frontiers and propagate the last event of each predecessor.
    The resulting edges preserve causality without assigning an arbitrary order to lanes.
    """
    names = sorted(
        [r["material"] for r in task["jobs"]]
        + [v["material"] for p in task["pallets"] for v in p["items"]]
    )
    names.extend(sorted(p["id"] for p in task["pallets"]))
    registry = {name: i + 1 for i, name in enumerate(names)}
    events = []
    remaining = 200000
    counter = Counter()

    def visit(node, scope, previous, depth):
        nonlocal remaining
        remaining -= 1
        require(remaining >= 0 and depth <= 64, "Expansion exceeds budget")
        kind = node["kind"]
        if kind == "seq":
            for child in node["children"]:
                previous = visit(child, scope, previous, depth + 1)
            return previous
        if kind == "par":
            require(node["join"] == "all", "Unsupported parallel join")
            return set.union(*(visit(c, scope, previous, depth + 1) for c in node["children"]))
        if kind == "repeat":
            if "count" in node:
                rows = range(value(node["count"], scope))
            else:
                rows = value(node["over"], scope)
                require(len(rows) <= value(node["limit"], scope), "Bound exceeded")
            for row in rows:
                nested = {**scope, node["bind"]: row} if "bind" in node else scope
                previous = visit(node["body"], nested, previous, depth + 1)
            return previous
        if kind == "branch":
            true = [v for v in node["cases"] if value(v["condition"], scope)]
            require(node["mode"] == "ordered" or len(true) <= 1, "Ambiguous exclusive branch")
            return visit(true[0]["body"] if true else node["otherwise"], scope, previous, depth + 1)
        if kind == "delay":
            return previous
        if kind == "fail":
            raise DynamicValue("Explicit failure")
        require(kind == "invoke", "Unexpected node")
        args = {k: value(v, scope) for k, v in node.get("arguments", {}).items()}
        payload = value(node["payload"], scope) if "payload" in node else {}
        who = payload.get("material")
        if "subject_id" in args:
            number = args["subject_id"]
            require(type(number) is int and 1 <= number <= len(names), "Unknown subject registration")
            who = names[number - 1]
        key = node["id"]
        counter[key] += 1
        i = len(events)
        events.append(
            dict(
                index=i,
                node=key,
                occurrence=counter[key],
                device=value(node["device"], scope),
                behavior=node["behavior"],
                material=who,
                args=args,
                fields=payload,
                after=sorted(previous),
            )
        )
        return {i}

    visit(tree, {"task": task, "$identity": registry}, set(), 0)
    return events


def correlate(tree, task, d):
    events = expand(tree, task)
    by_node = defaultdict(list)
    accepted, done = {}, {}
    for ordinal, (tick, kind, row) in enumerate(d["events"]):
        if kind == "submit":
            by_node[row["activationId"].split("/")[-2]].append((row, (tick, ordinal)))
        if kind == "physical":
            for ack in row:
                if ack["status"] == "succeeded":
                    done[ack["requestId"]] = (tick, ordinal)
                if ack["status"] == "accepted":
                    accepted[ack["requestId"]] = (tick, ordinal)
    violations = []
    last_finish = {}
    for event in events:
        expected = by_node[event["node"]]
        index = event["occurrence"] - 1
        if index >= len(expected):
            violations.append(["missing", event["node"], index + 1])
            continue
        req, start = expected[index]
        rid = req["requestId"]
        ack, end = accepted.get(rid), done.get(rid)
        event.update(
            request=rid, activation=req["activationId"], sent=start, accepted=ack, completed=end
        )
        if (
            req["device"],
            req["behavior"],
            req["arguments"],
            req.get("payload", {}).get("fields", {}),
        ) != (event["device"], event["behavior"], event["args"], event["fields"]):
            violations.append(["binding", rid])
        if ack is None or end is None or not start <= ack <= end:
            violations.append(["ack", rid])
        if any(
            not events[i].get("completed") or events[i]["completed"] >= start for i in event["after"]
        ):
            violations.append(["dependency", rid])
    # Check real resource serialization by tick+event index, independently of traversal order.
    for event in sorted((r for r in events if r.get("sent")), key=lambda v: v["sent"]):
        dev = event["device"]
        if last_finish.get(dev) and last_finish[dev] >= event["sent"]:
            violations.append(["overlap", event["request"], dev])
        last_finish[dev] = event.get("completed")
    submitted = sum(len(v) for v in by_node.values())
    if submitted != len(events):
        violations.append(["multiplicity", len(events), submitted])
    return dict(
        expected=len(events),
        submitted=submitted,
        edges=sum(len(r["after"]) for r in events),
        passed=not violations,
        violations=violations,
        events=events,
    )
