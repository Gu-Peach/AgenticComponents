"""Batched causal edits to a submitted DSL. No program lookup, labels or case IDs.

The local pass does not lower a new tree. It indexes typed leaves/roles, keeps
candidate identifiers, and edits the candidate's arguments or statement lists.
"""

import ast
from copy import deepcopy
from collections import Counter, defaultdict

from ac3.core import require
from ac3.generation.tree import walk, emit, assign_ids
from ac3.verification.inspect_dsl import parse, keywords, literal
from .planning import network


def tag(stmt):
    return ast.unparse(stmt.items[0].context_expr.func) if isinstance(stmt, ast.With) else ""


def parent(root, raw):
    return next(
        p
        for p in ast.walk(root)
        if isinstance(p, ast.With) and any(isinstance(t, ast.Expr) and t.value is raw for t in p.body)
    )


def statement(c):
    return ast.Expr(value=c.raw)


def index(p, c):
    return next(i for i, n in enumerate(p.body) if isinstance(n, ast.Expr) and n.value is c.raw)


def snapshot_signature(expr):
    return ast.dump(expr, include_attributes=False)


def header(code):
    root = ast.parse(code)
    require(len(root.body) == 1 and tag(root.body[0]) == "process", "Invalid process header")
    return snapshot_signature(root.body[0].items[0].context_expr)


def provenance(old, new):
    require(header(old) == header(new), "Editing the task declaration is prohibited")
    _, a = parse(old)
    _, b = parse(new)
    prior = {c.node: c for c in a}
    after = {c.node: c for c in b}
    common = prior.keys() & after.keys()
    same = [k for k in common if snapshot_signature(prior[k].raw) == snapshot_signature(after[k].raw)]
    kept = [
        k
        for k in common
        if (prior[k].device.strip("'\""), prior[k].behavior)
        == (after[k].device.strip("'\""), after[k].behavior)
    ]
    return dict(
        before=len(a),
        after=len(b),
        kept_roles=len(kept),
        untouched_calls=len(same),
        removed=sorted(prior.keys() - after.keys()),
        inserted=sorted(after.keys() - prior.keys()),
        changed=sorted(common - set(same)),
    )


class Editor:
    def __init__(self, x, code, diag):
        self.x = x
        self.original = code
        self.root, self.calls = parse(code)
        self.diag = diag
        self.actions = []
        self.names = {
            k.value for k in ast.walk(self.root) if isinstance(k, ast.Constant) and type(k.value) == str
        }
        self.slots = defaultdict(list)
        plan = network(x)
        self.domains = []
        for block in plan.nodes.values():
            for node, _ in walk(block.block):
                if node["kind"] == "invoke":
                    self.slots[node["device"], node["behavior"]].append(node)
                if node["kind"] == "repeat":
                    self.domains.append(node)
        self.removed = set()

    def note(self, op, reason, c=None, **detail):
        self.actions.append(dict(op=op, reason=reason, node=c.node if c else None, **detail))

    def fresh(self, name):
        key = "repair_" + name
        while key in self.names:
            key += "_"
        self.names.add(key)
        return key

    def delete(self, c, reason):
        p = parent(self.root, c.raw)
        del p.body[index(p, c)]
        self.removed.add(id(c.raw))
        self.note("remove", reason, c)

    def insert(self, c, cmd, reason, after=False):
        p = parent(self.root, c.raw)
        expr = ast.parse(cmd).body[0]
        expr.value.args[0] = ast.Constant(self.fresh("invoke"))
        p.body.insert(index(p, c) + int(after), expr)
        self.note("insert", reason, c, call=ast.unparse(expr))

    def wrap(self, n):
        template = ast.parse("with seq('placeholder'):\n    pass").body[0]
        template.items[0].context_expr.args[0] = ast.Constant(self.fresh("sequence"))
        template.body = n.body
        n.body = [template]
        self.note("wrap", "single bounded loop body")

    def clean(self, node):
        for c in list(node.body):
            if not isinstance(c, ast.With):
                continue
            self.clean(c)
            if not c.body and tag(c) in ("seq", "par"):
                node.body.remove(c)
            if tag(c) == "par" and len(c.body) == 1:
                c.items[0].context_expr.func.id = "seq"
                c.items[0].context_expr.keywords = []
        if tag(node) in ("repeat", "process") and len(node.body) > 1:
            self.wrap(node)

    def set_field(self, c, key, expr, reason):
        obj = keywords(c.raw).get("payload", c.raw)
        expr = ast.parse(expr, mode="eval").body
        if key in c.arguments and snapshot_signature(c.arguments[key]) == snapshot_signature(expr):
            return
        target = next((q for q in obj.keywords if q.arg == key), None)
        before = ast.unparse(target.value) if target else None
        if target:
            target.value = expr
        else:
            obj.keywords.append(ast.keyword(arg=key, value=expr))
        c.arguments[key] = expr
        self.note("field", reason, c, key=key, before=before, after=ast.unparse(expr))

    def block(self, slot, key):
        return (slot["args"] or slot["fields"]).get(key)

    def candidate(self, c, choices):
        # Retain valid endpoints and use them to disambiguate repeated roles.
        def score(slot):
            values = slot["args"] or slot["fields"]
            return sum(
                1 for k, v in values.items() if k in c.arguments and str(c.get(k)) == str(v).strip("'\"")
            )

        return max(choices, key=score)

    def normalize(self):
        x = self.x
        service = {a["device"] for a in x.ops("source")}
        for c in self.calls:
            if isinstance(c.raw.args[1], ast.Constant) and c.raw.args[1].value in x.devices:
                c.device = c.raw.args[1].value
                c.raw.args[1] = ast.Name(id=c.device, ctx=ast.Load())
                self.note("field", "instance ref must be a symbol", c)
            if c.device in service and c.behavior in ("produce_material", "present_material"):
                self.delete(c, "environment supply")
                continue
            key = (c.device, c.behavior)
            if c.behavior.startswith("transport_to") and str(c.get("target")).endswith(".belt"):
                self.delete(c, "internal conveyor surface")
                continue
            if (
                c.device in x.devices
                and x.devices[c.device]["type"] == "conveyor"
                and not self.slots.get(key)
            ):
                if any(c.device in grp["members"] for grp in x.groups.values()) and not any(
                    dev == c.device for dev, skill in self.slots
                ):
                    self.delete(c, "passive member of coordinated drive")
                    continue
            if (
                c.behavior == "release_material"
                and not self.slots.get(key)
                and x.env.get("kind") == "finite_loaded_carrier_supply"
            ):
                if any(
                    v.get("kind") == "empty_carrier_takeaway"
                    and v.get("source", "").startswith(c.device + ".")
                    for v in x.services
                ):
                    self.delete(c, "empty carrier takeaway service")
                    continue
            if not self.slots.get(key):
                continue
            slot = self.candidate(c, self.slots[key])
            if c.binding and c.binding != c.device + "." + c.behavior:
                keywords(c.raw)["payload"].args[0] = ast.Constant(c.device + "." + c.behavior)
                self.note("owner", "payload ownership", c)
            aliases = {"job": "job", "item": "item", "pallet": "pallet"}
            for var, domain in c.loops:
                if "jobs" in domain:
                    aliases["job"] = var
                elif "pallets" in domain:
                    aliases["pallet"] = var
                elif "items" in domain:
                    aliases["item"] = var
            for name, val in (slot["fields"] or slot["args"]).items():
                if name not in c.arguments:
                    if isinstance(val, str) and val.split(".")[0] in aliases:
                        var = val.split(".")[0]
                        val = aliases[var] + val[len(var) :]
                    self.set_field(c, name, val, "required by published role")
            if "subject_id" in c.arguments:
                v = c.arguments["subject_id"]
                if isinstance(v, ast.Attribute):
                    self.set_field(c, "subject_id", f"subject_id({ast.unparse(v)})", "registry lookup")
            if c.behavior == "pick_and_handoff":
                for k in ("receiver", "giver_grasp", "receiver_grasp"):
                    self.set_field(c, k, slot["fields"][k], "two compatible grips on one item")
            for k in ("source", "target", "station"):
                if k not in c.arguments:
                    continue
                v = c.get(k)
                if isinstance(v, str) and "." in v:
                    dev = v.split(".")[0]
                    if dev in x.devices and v not in x.devices[dev]["locations"]:
                        expr = self.block(slot, k)
                        if expr and expr != v:
                            self.set_field(c, k, expr, "declared endpoint")
            if c.behavior == "process_material":
                for key in ("tool", "process"):
                    self.set_field(c, key, slot["fields"][key], "typed tool / process interface")
            if c.behavior == "carry_material" and x.ops("human_transfer"):
                self.set_field(c, "grasp", slot["fields"]["grasp"], "material frame")
            if c.behavior == "rotate_to_station" and x.ops("human_transfer"):
                pos = [t for t in self.calls if t.device == c.device and t.behavior == c.behavior].index(
                    c
                )
                if pos < len(self.slots[key]):
                    expr = self.slots[key][pos]["args"]["angleTag"]
                    self.set_field(c, "angleTag", expr, "absolute angle of the indexed fixture")

    def restore_precedence(self):
        # Limit the placement window by actual consumer role, not a list of motion names.
        for c in self.calls:
            if id(c.raw) in self.removed:
                continue
            p = parent(self.root, c.raw)
            if tag(p) != "seq":
                continue
            same = [
                v
                for v in self.calls
                if id(v.raw) not in self.removed
                and any(isinstance(a, ast.Expr) and a.value is v.raw for a in p.body)
            ]
            anchors = []
            if c.behavior == "release_material":
                anchors = [
                    a
                    for a in same
                    if a.device == c.device
                    and a.behavior.startswith("transport_to_")
                    and a.material == c.material
                ]
            if c.behavior == "place_held_material":
                anchors = [
                    a for a in same if a.behavior == "pick_and_handoff" and a.get("receiver") == c.device
                ]
                if anchors:
                    giver = anchors[0].device
                    anchors += [a for a in same if a.behavior == "move_to_pose" and a.device == giver]
            if c.behavior == "machine_material":
                anchors = [
                    a
                    for a in same
                    if a.behavior == "pick_and_place"
                    and a.get("target") in (c.device + ".work", c.device + ".chuck", "job.station")
                ]
                if anchors and any(a.behavior == "move_to_pose" for a in same):
                    ordered = [a for a in same if a.behavior == "move_to_pose"]
                    anchors.append(ordered[0])
            if c.behavior == "pick_and_place" and c.get("source") == "job.station":
                anchors = [a for a in same if a.behavior == "machine_material"]
            if not anchors:
                continue
            last = max(anchors, key=lambda a: index(p, a))
            if index(p, last) > index(p, c):
                stmt = p.body.pop(index(p, c))
                p.body.insert(index(p, last) + 1, stmt)
                self.note("precedence", "producer and clearance before consumer", c, provider=last.node)

    def restore_axes(self):
        x = self.x
        for take in [q for q in self.calls if q.behavior == "accept_material"]:
            wrap = parent(self.root, take.raw)
            # Search only the enclosing transaction, avoiding the next box / other axis.
            outer = next(
                (z for z in ast.walk(self.root) if tag(z) == "repeat" and take.raw in ast.walk(z)), wrap
            )
            body = [a for a in self.calls if a.raw in ast.walk(outer)]
            off = next(
                (c for c in body if c.device == take.device and c.behavior == "release_material"), None
            )
            if not off:
                continue
            op = next(o for o in x.ops("lift_accept_release") if o["device"] == take.device)
            axes = [v for v in x.axes if v["step"] == op["step"]]
            order = [
                a
                for a in body
                if a.behavior in ("move_to_position", "lift_to_level")
                and a.device in {v["key"] for v in axes}
            ]
            if len(axes) != 4 or len(order) != 4:
                continue
            inbound = op["source"].endswith("exit")
            bind = next((key for key, domain in take.loops if "task.jobs" in domain), "job")
            for a, v in zip(order, axes):
                label = "position" if v["role"] == "rail" else "height"
                name = "position_m" if label == "position" else "move_to_level"
                val = v["value"]
                if v["loaded"] == inbound:
                    val = f"{bind}.{'in' if inbound else 'out'}_slot_{label}"
                self.set_field(a, name, f"quantity({val}, 'm')", "match empty or loaded axis target")
            if inbound:
                self.set_field(off, "target", bind + ".slot", "same ordered cell")
            if all(parent(self.root, a.raw) is wrap for a in order):
                pre = order[1]
                if index(wrap, take) != index(wrap, pre) + 1:
                    stmt = wrap.body.pop(index(wrap, take))
                    wrap.body.insert(index(wrap, pre) + 1, stmt)
                    self.note(
                        "precedence", "accept after empty alignment and before loaded motion", take
                    )
            if inbound and not any(c.behavior == "transport_to_exit" for c in body):
                stop = next(
                    (
                        a
                        for a in body
                        if a.behavior == "stop_conveying" and a.device == x.endpoint(op["source"])
                    ),
                    None,
                )
                if stop:
                    self.insert(
                        stop,
                        f"invoke('feed',{stop.device},'transport_to_exit',subject_id=subject_id({bind}.material))",
                        "transport before stop",
                    )

    def recover_missing(self):
        x = self.x
        for issue in self.diag:
            key = issue["code"]
            if key == "NO_DELIVERY":
                consumer = next((p for p in self.calls if p.node == issue.get("node")), None)
                for p in self.calls:
                    if not p.behavior.startswith("transport_to_") or id(p.raw) in self.removed:
                        continue
                    if (
                        consumer
                        and (p.scope != consumer.scope or not str(p.get("target")).endswith(".exit"))
                    ) or (not consumer and p.device != issue.get("device")):
                        continue
                    if not self.slots.get((p.device, "release_material")):
                        continue
                    if any(
                        q.behavior == "release_material" and q.device == p.device and p.scope == q.scope
                        for q in self.calls
                    ):
                        continue
                    if not p.get("subject_id"):
                        continue
                    self.insert(
                        p,
                        f"invoke('send',{p.device},'release_material',subject_id={p.get('subject_id')})",
                        "pass subject to actual receiver",
                        True,
                    )
                    break
            elif key == "NO_OPERATION":
                d = issue.get("device")
                if x.ops("process_machine"):
                    candidates = [
                        a
                        for a in self.calls
                        if a.behavior == "pick_and_place"
                        and a.get("source") in (d + ".work", d + ".chuck", "job.station")
                    ]
                    if candidates:
                        c = candidates[0]
                        self.insert(
                            c,
                            f"invoke('process',{d},'machine_material',subject_id=subject_id({c.material}))",
                            "machine before returning item",
                        )
                elif x.ops("human_transfer") and not any(
                    a.behavior == "process_material" for a in self.calls
                ):
                    rotor = [a for a in self.calls if a.behavior == "rotate_to_station"]
                    if len(rotor) >= 2:
                        op = x.op("process_tool")
                        key = (op["device"], op["behavior"])
                        fields = self.slots[key][0]["fields"]
                        attrs = ", ".join(k + "=" + str(v) for k, v in fields.items())
                        self.insert(
                            rotor[-1],
                            f"invoke('work',{key[0]},'{key[1]}',payload=payload('{key[0]}.{key[1]}',{attrs}))",
                            "operation precedes fixture release",
                        )
            elif key == "NO_RETREAT":
                c = next((a for a in self.calls if a.node == issue["node"]), None)
                if c is None:
                    continue
                for a in x.ops("unload_slot"):
                    d = a["device"]
                    if not any(q.device == d and q.behavior == "move_to_pose" for q in self.calls):
                        self.insert(
                            c,
                            f"invoke('clear',{d},'move_to_pose',payload=payload('{d}.move_to_pose',target={d}.home))",
                            "clear tool before carrier departure",
                        )
                break

    def repair(self):
        self.normalize()
        self.clean(self.root.body[0])
        self.calls = [q for q in self.calls if id(q.raw) not in self.removed]
        if self.x.axes:
            self.restore_axes()
        self.restore_precedence()
        self.recover_missing()
        if not self.actions:
            return self.original, []
        corrected = ast.unparse(ast.fix_missing_locations(self.root)) + "\n"
        require(header(corrected) == header(self.original), "Frozen order changed")
        return corrected, self.actions
