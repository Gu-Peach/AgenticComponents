"""Read-only DSL diagnostics. No dynamic imports or evaluation of submitted code.

Trace an unmet requirement back to a producer in the same material scope, using
the lexical path to distinguish a predecessor from a concurrent sibling. This
is a deliberately partial proof; the physical oracle is always independent.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from collections import Counter, defaultdict
import re


def literal(n):
    if isinstance(n, ast.Constant):
        return n.value
    return ast.unparse(n) if n is not None else None


def keywords(n):
    return {item.arg: item.value for item in n.keywords}


@dataclass
class Call:
    raw: ast.Call
    node: str
    device: str
    behavior: str
    arguments: dict
    binding: str | None
    loops: tuple
    path: tuple

    def get(self, key):
        return literal(self.arguments.get(key))

    def earlier(self, other):
        """Can the syntax guarantee that this action happens before other?"""
        for a, b in zip(self.path, other.path):
            if a != b:
                return a[0] == "seq" and a[1] < b[1]
        return False

    @property
    def scope(self):
        return tuple(row[1] for row in self.loops)

    @property
    def material(self):
        raw = self.get("material") or self.get("subject_id")
        if isinstance(raw, str) and raw.startswith("subject_id("):
            return raw[11:-1]
        return raw

    def desc(self):
        return {
            "node": self.node,
            "line": self.raw.lineno,
            "device": self.device,
            "skill": self.behavior,
            "material": self.material,
            "scope": self.scope,
        }


def parse(code):
    root = ast.parse(code)
    calls = []

    def visit(body, control, loops, path):
        for i, stmt in enumerate(body):
            sub = (*path, (control, i))
            if isinstance(stmt, ast.With) and len(stmt.items) == 1:
                c = stmt.items[0].context_expr
                if not isinstance(c, ast.Call):
                    raise ValueError(f"Non-DSL statement at {stmt.lineno}")
                kind = ast.unparse(c.func)
                here = loops
                if kind == "repeat":
                    kw = keywords(c)
                    here = loops + (
                        (
                            literal(kw.get("bind")),
                            str(literal(kw.get("over")) or literal(kw.get("count"))),
                        ),
                    )
                visit(stmt.body, kind, here, sub)
            elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
                c = stmt.value
                if ast.unparse(c.func) != "invoke":
                    continue
                if len(c.args) != 3:
                    raise ValueError(f"invoke arity at {stmt.lineno}")
                kv = keywords(c)
                p = kv.pop("payload", None)
                binding = None
                if p is not None:
                    if not isinstance(p, ast.Call) or not p.args or ast.unparse(p.func) != "payload":
                        raise ValueError(f"Malformed payload at {stmt.lineno}")
                    binding = literal(p.args[0])
                    kv.update(keywords(p))
                tag, dev, bh = c.args
                calls.append(
                    Call(
                        c,
                        str(literal(tag)),
                        ast.unparse(dev),
                        str(literal(bh)),
                        kv,
                        binding,
                        loops,
                        sub,
                    )
                )
            else:
                raise ValueError(f"Unsupported statement at {stmt.lineno}")

    visit(root.body, "root", (), ())
    if not calls:
        raise ValueError("No invoke actions")
    return root, calls


def inspect(x, code, *, cross=True):
    findings, edges = [], []
    try:
        root, calls = parse(code)
    except (ValueError, SyntaxError, RecursionError) as exc:
        return {"issues": [dict(layer="L1", code="PARSE", message=str(exc)[:250])], "edges": []}

    def warn(key, reason, c=None, *, layer="L3", **extra):
        findings.append(
            {"layer": layer, "code": key, "message": reason, **(c.desc() if c else {}), **extra}
        )

    def need(consumer, providers, what, missing, wrong, relation=True):
        matched = [p for p in providers if p.earlier(consumer) or not relation]
        if matched:
            p = matched[-1]
            edges.append(
                {
                    "producer": p.node,
                    "consumer": consumer.node,
                    "state": what,
                    "subject": consumer.material,
                    "scope": consumer.scope,
                }
            )
        elif providers:
            warn(wrong, what, consumer, producer=providers[0].desc())
        else:
            warn(missing, what, consumer)

    def subset(behavior, device=None):
        return [c for c in calls if c.behavior == behavior and (not device or device == c.device)]

    ids = set()
    for c in calls:
        if c.node in ids:
            warn("DUPLICATE_ID", "Node ID already used", c, layer="L1")
        ids.add(c.node)
        device = x.devices.get(c.device)
        skill = (device or {}).get("skills", {}).get(c.behavior)
        if not skill:
            warn("UNPUBLISHED", "Missing finite skill on this instance", c, layer="L2")
            continue
        if c.binding and c.binding != c.device + "." + c.behavior:
            warn(
                "BINDING_OWNER",
                "Payload must match the owner of the request",
                c,
                layer="L2",
                field="payload",
            )
        required = set(skill["fields"]) | {k for k, s in skill["args"].items() if s.get("required")}
        for k in sorted(required - set(c.arguments)):
            warn("MISSING_FIELD", "Missing required argument " + k, c, layer="L2", field=k)
        for name, field in c.arguments.items():
            sig = skill["args"].get(name, {})
            unit = sig.get("unit", "1")
            if unit and unit != "1":
                if not (
                    isinstance(field, ast.Call)
                    and ast.unparse(field.func) == "quantity"
                    and len(field.args) == 2
                    and literal(field.args[1]) == unit
                ):
                    warn("UNIT", "Expected unit " + unit, c, layer="L2", field=name)
            if name in ("source", "target", "station") and isinstance(field, ast.Constant):
                loc = str(field.value)
                owner = loc.split(".")[0]
                if owner in x.devices and loc not in x.devices[owner]["locations"]:
                    warn("LOCATION", "Location not registered on instance", c, layer="L2", field=name)
        if c.get("tool") and x.profile == "human-indexed-processing@1":
            if c.get("tool") not in device["interfaces"]:
                warn("TOOL", "Unknown tool interface", c, layer="L2", field="tool")
        if c.behavior == "pick_and_handoff":
            if c.get("giver_grasp") == c.get("receiver_grasp"):
                warn(
                    "GRASP",
                    "Opposite grasp frames required for handoff",
                    c,
                    layer="L2",
                    field="receiver_grasp",
                )
        if c.behavior == "release_material" and x.ops("store") and x.ops("lift_release"):
            if any(
                t["device"] == c.device
                for t in x.ops("lift_release")
                if t["target"].split(".")[0] in {k["device"] for k in x.ops("store")}
            ):
                target = c.get("target")
                if isinstance(c.arguments.get("target"), ast.Attribute):
                    # Expand the literal job list; do not infer validity from a variable name.
                    header = root.body[0].items[0].context_expr
                    jobs = ast.literal_eval(keywords(keywords(header)["task"])["jobs"])
                    if any(j.get("slot") != j.get(target.split(".")[-1]) for j in jobs):
                        warn(
                            "SLOT_IDENTITY",
                            "The physical slot must match the order row",
                            c,
                            field="target",
                        )
    if not cross:
        return {"issues": [f for f in findings if f["layer"] != "L3"], "edges": []}
    # A coupled line admits only one logical owner.
    for group in x.groups.values():
        writers = {
            c.device
            for c in calls
            if c.device in group["members"]
            and c.behavior in ("transport_to_exit", "transport_to_position")
        }
        if len(writers) > 1:
            warn("MULTIPLE_OWNERS", "Multiple logical drive owners", owners=sorted(writers))

    for c in calls:
        if c.behavior == "place_held_material":
            need(
                c,
                [p for p in subset("pick_and_handoff") if p.get("receiver") == c.device],
                "Receiving arm must hold this material",
                "NO_HANDOFF",
                "HANDOFF_ORDER",
            )
        if (
            c.behavior == "release_material"
            and c.device in x.devices
            and x.devices[c.device]["type"] == "conveyor"
        ):
            previous = [
                p
                for p in calls
                if p.device == c.device
                and p.behavior.startswith("transport_to_")
                and p.scope == c.scope
                and p.material == c.material
            ]
            need(c, previous, "Same subject must reach the exit first", "NO_TRANSPORT", "RELEASE_ORDER")
        if c.behavior == "accept_material" and x.profile == "warehouse.virtual-linear@1":
            src = c.get("source")
            if isinstance(src, str) and src.endswith(".exit"):
                need(
                    c,
                    subset("transport_to_exit", src.split(".")[0]),
                    "Infeed must precede loaded transfer",
                    "NO_TRANSPORT",
                    "ACCEPT_ORDER",
                )
        if c.behavior == "machine_material" and x.profile in (
            "pallet-machining@1",
            "parallel-machine-tending@1",
        ):
            loads = [
                p
                for p in subset("pick_and_place")
                if p.scope == c.scope
                and p.get("target") in (c.device + ".work", c.device + ".chuck", "job.station")
            ]
            need(c, loads, "Same material must be loaded before processing", "NO_LOAD", "MACHINE_ORDER")
            returns = [
                p
                for p in subset("pick_and_place")
                if p.scope == c.scope
                and p.get("source") in (c.device + ".work", c.device + ".chuck", "job.station")
            ]
            for off in returns:
                need(
                    off,
                    [c],
                    "Same material must be processed before unload",
                    "NO_OPERATION",
                    "MACHINE_ORDER",
                )
    if x.profile == "human-indexed-processing@1":
        angles = [v["angle_deg"] for v in x.points if v["role"] == "index"]
        indices = subset("rotate_to_station")
        for c, expected in zip(indices, angles):
            expr = c.arguments.get("angleTag")
            if isinstance(expr, ast.Call) and expr.args and literal(expr.args[0]) != expected:
                warn(
                    "INDEX_TARGET",
                    "Wrong station for the planned operation",
                    c,
                    field="angleTag",
                    expected=expected,
                )
        for off in subset("carry_material"):
            if off.get("source") == x.ops("human_transfer")[0]["target"]:
                need(
                    off,
                    subset("process_material"),
                    "Weld receipt must precede unloading",
                    "NO_OPERATION",
                    "WELD_ORDER",
                )
    if x.profile in ("pallet-machining@1", "parallel-machine-tending@1"):
        for op in x.ops("process_machine"):
            if not subset("machine_material", op["device"]):
                warn(
                    "NO_OPERATION",
                    "Missing required machining operation",
                    device=op["device"],
                    skill="machine_material",
                    step=op["step"],
                )
    if x.profile in (
        "conveyor-cell",
        "layered-unloading@1",
        "robot-handoff@1",
        "parallel-machine-tending@1",
    ):
        carriers = {n for n, d in x.devices.items() if d["prefab"]}
        for op in x.ops("unload_slot"):
            picks = subset("pick_and_place", op["device"])
            if not picks:
                warn(
                    "MISSING_BRANCH",
                    "No transfer for category " + op["category"],
                    device=op["device"],
                    skill="pick_and_place",
                    step=op["step"],
                )
        for op in x.ops("deliver_exit"):
            if op["subject"] in carriers:
                continue
            if not subset("release_material", op["device"]):
                warn(
                    "NO_DELIVERY",
                    "Material must be handed to receiver before reuse",
                    device=op["device"],
                    skill="release_material",
                    step=op["step"],
                )
        if x.env.get("dispatch_order"):
            for op in x.ops("process_machine"):
                work = subset("machine_material", op["device"])
                if work and not any(c.scope == work[0].scope for c in subset("release_material")):
                    warn("NO_DELIVERY", "No release in this machine cycle", work[0])
        if x.ops("unload_slot") and x.ops("dock"):
            for operation in x.ops("unload_slot"):
                for departure in subset("transport_to_position"):
                    if not str(departure.get("target")).endswith(".exit"):
                        continue
                    homes = [
                        c
                        for c in subset("move_to_pose", operation["device"])
                        if c.get("target") == c.device + ".home"
                    ]
                    need(
                        departure,
                        homes,
                        "Clear robot " + operation["device"] + " before moving the carrier",
                        "NO_RETREAT",
                        "RETREAT_ORDER",
                    )
    return dict(issues=findings, edges=edges)


def diagnose(x, code, meta=None, data=None, cross=True):
    try:
        result = inspect(x, code, cross=cross)
    except (
        ValueError,
        AttributeError,
        TypeError,
        KeyError,
        IndexError,
        RecursionError,
        SyntaxError,
    ) as e:
        result = {"issues": [{"layer": "L1", "code": "INVALID", "message": str(e)[:300]}], "edges": []}
    if meta and not meta.get("compiled"):
        result["issues"].append(dict(layer="L1/L2", code="COMPILER", message=meta["error"]))
    if data and data.get("status") != "succeeded":
        pending = data.get("firstFault") or {}
        reason = str(data.get("error") or pending.get("reason") or data.get("status"))
        history = [
            {
                "tick": tick,
                "id": row.get("requestId"),
                "device": row["device"],
                "skill": row["behavior"],
                "subject": row.get("subjectId"),
            }
            for tick, kind, row in data.get("events", [])
            if kind == "submit"
        ]
        result["issues"].append(
            dict(
                layer="L4",
                code="EXECUTION",
                message=reason[:420],
                tick=pending.get("tick"),
                last_requests=history[-4:],
            )
        )
    return result
