"""Small structured IR. Binding expressions are parsed as DSL data, never eval'ed."""
from __future__ import annotations

import ast
from collections import Counter
from copy import deepcopy
import re

from ac3.core import one, require

DEFAULTS = {
    "parallel": True, "withdraw": "item", "stop": True, "feed_first": True,
    "reverse_lanes": False, "machine_order": "plan", "grasp": "declared",
    "binding": "symbolic", "add_home": True,
}


def seq(*nodes):
    children = [n for n in nodes if n is not None]
    require(bool(children), "No steps in sequence")
    return children[0] if len(children) == 1 else {"kind": "seq", "children": children}


def par(*nodes):
    children = [n for n in nodes if n is not None]
    require(bool(children), "No parallel lanes")
    return children[0] if len(children) == 1 else {"kind": "par", "join": "all", "children": children}


def loop(var, collection, node, limit=None):
    limits = {"pallet": "task.pallet_count", "item": "task.max_items_per_pallet",
              "job": "task.job_count"}
    return {"kind": "repeat", "over": collection, "bind": var, "limit": limit or limits[var],
            "children": [node]}


def invoke(op, device=None, behavior=None, *, fields=None, reason=None, **args):
    origins = op if isinstance(op, list) else [op]
    head = origins[0]
    return dict(kind="invoke", device=device or head["device"], behavior=behavior or head["behavior"],
                args=args, fields=fields or {}, sources=[o["transition"] for o in origins],
                reason=reason or head["op"])


def subject(material):
    return f"subject_id({material})"


def quantity(value, unit="m"):
    return f"quantity({value}, {unit!r})"


def position(op, mat, target, dev=None):
    return invoke(op, dev, "transport_to_position", subject_id=subject(mat), target=target)


def exit_line(op, mat, dev=None):
    return invoke(op, dev, "transport_to_exit", subject_id=subject(mat))


def release(op, mat, dev=None):
    return invoke(op, dev, "release_material", subject_id=subject(mat))


def stop(op, dev=None):
    return invoke(op, dev, "stop_conveying", reason="drive_stationary")


def home(op, dev=None):
    device = dev or op["device"]
    return invoke(op, device, "move_to_pose", reason="arm_clear", fields={"target": device+".home"})


def pick(op, material, src, dst, grasp=None, **extra):
    fields = dict(material=material, source=src, target=dst, **extra)
    if grasp:
        fields["grasp"] = repr(grasp)
    return invoke(op, fields=fields)


def walk(node, scope=()):
    yield node, scope
    children = node.get("children", [])
    if node["kind"] == "repeat":
        scope += (node["bind"],)
    for c in children:
        yield from walk(c, scope)


def assign_ids(body):
    counts = Counter()
    for node, _ in walk(body):
        label = node["kind"]
        if label == "invoke":
            label = f"{node['device']}_{node['behavior']}"
        counts[label] += 1
        node["id"] = f"{label}_{counts[label]}"
    return body


def emit(sid, production, body):
    """Closed pretty-printer. The workbench parser independently checks every file."""
    require(sid.isidentifier(), "Bad scene ID")
    values = ", ".join(f"{k}={v!r}" for k, v in production.items())
    rows = [f"with process({sid!r}, version='ac-declarative/0.4', devices='./device', "
            f"task=production({values}), goal='./task-spec.json'):"]

    def write_node(n, depth):
        require(depth <= 64, "Control tree too deep")
        indent = "    " * depth
        k, tag = n["kind"], repr(n["id"])
        extra = ""
        if k == "invoke":
            d, b = n["device"], n["behavior"]
            require(d.isidentifier() and b.isidentifier(), "Bad invocation")
            fields = dict(n["args"])
            if n["fields"]:
                body = ", ".join(f"{name}={v}" for name, v in n["fields"].items())
                fields["payload"] = f"payload('{d}.{b}', {body})"
            tail = "".join(f", {name}={v}" for name, v in fields.items())
            rows.append(indent + f"invoke({tag}, {d}, {b!r}{tail})")
            return
        if k == "repeat":
            extra = f", over={n['over']}, bind={n['bind']!r}, limit={n['limit']}"
        elif k == "par":
            extra = ", join='all'"
        elif k == "branch":
            extra = f", mode={n['mode']!r}, timeout=seconds({n['timeout']})"
        elif k != "seq":
            raise ValueError(f"Unexpected tree node {k}")
        rows.append(indent + f"with {k}({tag}{extra}):")
        for i, child in enumerate(n["children"]):
            if k == "branch":
                guard = n["guards"][i]
                label = f"case({guard})" if guard else "otherwise()"
                rows.append(indent + "    with " + label + ":")
            write_node(child, depth + 1 + int(k == "branch"))

    write_node(body, 1)
    return "\n".join(rows) + "\n"


def carrier_task(x):
    name, prefab = one(((k, v["prefab"]) for k, v in x.devices.items() if v["prefab"]), "carrier")
    head = dict(carrier_template=name, count=len(x.pallets))
    if prefab["kind"] == "empty_carrier":
        counts = Counter(s["category"] for s in prefab["slots"])
        require(sum(counts.values()) * len(x.pallets) == len(x.materials), "Carrier quantity mismatch")
        head["per_carrier"] = dict(counts)
    return head


def jobs_task(x, rows):
    require([row["material"] for row in rows] == x.materials, "Job identity order mismatch")
    return dict(jobs=rows, pallets=[])


def simple_jobs(x, prototype, start, end):
    return jobs_task(x, [dict(id=f"J{i+1:02d}", material=m, prototype=prototype, input=start, target=end)
                         for i, m in enumerate(x.materials)])


def grouped_by_step(x):
    return [(step, x.ops(step=step["id"])) for step in x.steps]


def precedes(a, b, steps):
    by_id = {s["id"]: s for s in steps}
    pending = list(by_id[b]["after"])
    seen = set()
    while pending:
        k = pending.pop()
        if k == a:
            return True
        if k not in seen:
            pending += by_id[k]["after"]
            seen.add(k)
    return False
