"""Joint, bounded AST corrections prior to an independent replay.

Rules are triggered by actual bindings, scope and read/write conflicts. There is
no scene lookup or known-mutant check. Existing call identities survive edits.
"""

from __future__ import annotations

import ast
from copy import deepcopy
from ac3.core import require
from ac3.verification.inspect_dsl import keywords, literal, parse
from ac3.verification.repair import motion_edits
from .patching import Editor, tag, index, parent, statement, header, provenance


def calls_under(block, calls):
    refs = {id(n) for n in ast.walk(block) if isinstance(n, ast.Call)}
    return [a for a in calls if id(a.raw) in refs]


class Joint(Editor):
    def region(self, kind, statements):
        syntax = (
            "with par('parallel', join='all'):\n pass" if kind == "par" else "with seq('serial'):\n pass"
        )
        stmt = ast.parse(syntax).body[0]
        stmt.items[0].context_expr.args[0] = ast.Constant(self.fresh(kind))
        stmt.body = statements
        return stmt

    def serial(self, node):
        expr = node.items[0].context_expr
        expr.func.id = "seq"
        expr.keywords = []

    def fix_transport(self):
        """Only reduce an entry/exit to one motion when it has a unique published owner."""
        takeaways = [s["source"] for s in self.x.services if s.get("kind") == "empty_carrier_takeaway"]
        for call in self.calls:
            if call.behavior not in ("transport_to_exit", "transport_to_position"):
                continue
            device = call.device
            if not self.slots.get((device, "transport_to_position")):
                continue
            ref = call.get("target")
            if call.behavior == "transport_to_exit" and not self.slots.get((device, call.behavior)):
                matches = [
                    o
                    for o in self.x.ops("deliver_exit")
                    if o["device"] == device and o["target"].endswith(".exit")
                ]
                names = {o["target"] for o in matches}
                if len(names) == 1:
                    call.raw.args[2] = ast.Constant("transport_to_position")
                    call.behavior = "transport_to_position"
                    self.set_field(call, "target", names.pop(), "logical endpoint of a coordinated exit")
                    if isinstance(call.arguments.get("subject_id"), ast.Attribute):
                        self.set_field(
                            call,
                            "subject_id",
                            f"subject_id({call.get('subject_id')})",
                            "registry lookup",
                        )
            elif str(ref).endswith(".entry") and any(loc.split(".")[0] == device for loc in takeaways):
                if any(c.device == device and c.get("target") == "scene.sorting" for c in self.calls):
                    self.delete(call, "entry is supplied by coordinated motion to the joint stop")

    def lexical(self):
        # Recover accidentally emitted loop catalogue handles using unique machine names
        # from calls in the body. Do not decode magic L1/L2/L3 aliases by integer.
        for node in list(ast.walk(self.root)):
            if tag(node) != "repeat":
                continue
            ctrl = node.items[0].context_expr
            kw = keywords(ctrl)
            if "over" not in kw:
                continue
            domain = kw["over"]
            if isinstance(domain, ast.Name) and domain.id.startswith("L") and domain.id[1:].isdigit():
                group = calls_under(node, self.calls)
                machines = [t.device for t in group if t.behavior == "machine_material"]
                if len(machines) == 1:
                    ref = f"select(task.jobs, machine={machines[0]!r})"
                elif self.x.env.get("dispatch_order") and all(
                    t.behavior == "transport_to_position" for t in group
                ):
                    ref = "task.jobs"
                else:
                    continue
                next(arg for arg in ctrl.keywords if arg.arg == "over").value = ast.parse(
                    ref, mode="eval"
                ).body
                self.note("loop-domain", "resolve collection by consumer role", expression=ref)
        # Hoist the binding to the lowest common sequence containing all its uses.
        for seq_node in list(ast.walk(self.root)):
            if tag(seq_node) != "seq":
                continue
            for k, stmt in enumerate(seq_node.body):
                if tag(stmt) != "repeat":
                    continue
                kw = keywords(stmt.items[0].context_expr)
                var = literal(kw.get("bind"))
                if not var:
                    continue
                others = [v for v in seq_node.body if v is not stmt]
                if any(tag(a) == "repeat" for a in others):
                    continue

                def used(q):
                    return any(isinstance(n, ast.Name) and n.id == var for n in ast.walk(q))

                indexes = [i for i, a in enumerate(seq_node.body) if i == k or used(a)]
                if len(indexes) == 1:
                    continue
                low, high = min(indexes), max(indexes)
                parts = seq_node.body[low:k] + stmt.body + seq_node.body[k + 1 : high + 1]
                stmt.body = [self.region("seq", parts)]
                seq_node.body[low : high + 1] = [stmt]
                self.note("scope", "include free variable uses in owning cycle", bind=var)
                break

    def fix_machine_transfer(self):
        for step in [c for c in self.calls if c.behavior == "machine_material"]:
            seq_node = parent(self.root, step.raw)
            group = [v for v in self.calls if parent(self.root, v.raw) is seq_node]
            takes = [
                v
                for v in group
                if v.behavior == "pick_and_place" and v.get("target") == step.device + ".work"
            ]
            homes = [v for v in group if v.behavior == "move_to_pose"]
            if len(takes) == 1 and homes:
                i = index(seq_node, takes[0])
                clearance = index(seq_node, homes[0])
                if not i < clearance < index(seq_node, step):
                    stmt = seq_node.body.pop(clearance)
                    seq_node.body.insert(index(seq_node, takes[0]) + 1, stmt)
                    self.note("order", "withdraw before machining the same part", homes[0])

    def tool_return(self):
        for put in [c for c in self.calls if c.behavior == "release"]:
            p = parent(self.root, put.raw)
            if tag(p) != "seq":
                continue
            moves = [
                v
                for v in self.calls
                if v.device == put.device
                and v.behavior == "move_to_pose"
                and v.get("target") == self.x.env.get("coupling")
                and parent(self.root, v.raw) is p
            ]
            if moves and index(p, moves[-1]) > index(p, put):
                stmt = p.body.pop(index(p, put))
                p.body.insert(index(p, moves[-1]) + 1, stmt)
                self.note("order", "couple the tool to the stand before release", put)

    def fix_warehouse(self):
        incoming = next(a for a in self.x.ops("lift_accept_release") if a["source"].endswith(".exit"))
        belt = self.x.endpoint(incoming["source"])
        for node in list(ast.walk(self.root)):
            if tag(node) != "repeat":
                continue
            group = calls_under(node, self.calls)
            acc = [
                t for t in group if t.behavior == "accept_material" and t.device == incoming["device"]
            ]
            if len(acc) != 1:
                continue
            c = acc[0]
            p = parent(self.root, c.raw)
            # No outbound transport may count as evidence for the inbound belt.
            stops = [t for t in group if t.device == belt and t.behavior == "stop_conveying"]
            if stops:
                stop = stops[0]
                if parent(self.root, stop.raw) is p and index(p, stop) > index(p, c):
                    p.body.insert(0, p.body.pop(index(p, stop)))
                    self.note("order", "empty docking precedes receiving from stopped belt", c)
                if not any(
                    t.behavior == "transport_to_exit" and t.device == belt for t in group
                ) and not any("transport_to_exit" in a.get("call", "") for a in self.actions):
                    self.insert(
                        stop,
                        f"invoke('feed',{belt},'transport_to_exit',subject_id=subject_id({c.material}))",
                        "restore missing inbound motion",
                    )
            departures = [v for v in group if v.behavior == "accept_material" and v.device != c.device]
            if not departures:
                continue
            # A repeated pair of storage/retrieval actions violates the all-stored barrier.
            if len(node.body) == 1 and tag(node.body[0]) == "seq" and len(node.body[0].body) == 2:
                left, right = node.body[0].body
                if c.raw in ast.walk(left) and departures[0].raw in ast.walk(right):
                    new = deepcopy(node)
                    new.items[0].context_expr.args[0] = ast.Constant(self.fresh("retrieval"))
                    new.body = [right]
                    node.body = [left]
                    owner = next(
                        z for z in ast.walk(self.root) if isinstance(z, ast.With) and node in z.body
                    )
                    owner.body.insert(owner.body.index(node) + 1, new)
                    self.note("split", "complete storage batch before retrieval batch", c)

    def close_conflicts(self):
        for block in list(ast.walk(self.root)):
            if tag(block) != "par":
                continue
            sets = [calls_under(c, self.calls) for c in block.body]
            if any(not lane for lane in sets):
                continue
            device_sets = [{a.device for a in lane} for lane in sets]
            if self.x.ops("unload_slot") and not self.x.ops("dock"):
                # A bin pickup and its outfeed share the same item.
                part = next(
                    (i for i, v in enumerate(sets) if any(c.behavior == "pick_and_place" for c in v)),
                    None,
                )
                belt = next(
                    (i for i, v in enumerate(sets) if any(c.behavior == "transport_to_exit" for c in v)),
                    None,
                )
                if part is not None and belt is not None and part != belt:
                    self.serial(block)
                    block.body.insert(0, block.body.pop(part))
                    self.note("serialize", "release after pickup of same item")
            elif self.x.ops("tool_take"):
                continue
            elif self.x.ops("retrieve") and self.x.ops("process_machine"):
                if all(
                    any(c.behavior == "pick_and_place" for c in lane) for lane in sets
                ) and set.intersection(*device_sets):
                    self.serial(block)
                    self.note("serialize", "one picker owns all part transfers")
            elif self.x.env.get("dispatch_order"):
                # Move a single terminal park outside the fork.
                parks = [
                    (i, lane[0])
                    for i, lane in enumerate(sets)
                    if len(lane) == 1 and lane[0].behavior == "move_to_pose"
                ]
                if len(parks) == 1 and len(block.body) > 2:
                    pos, c = parks[0]
                    owner = next(
                        v for v in ast.walk(self.root) if isinstance(v, ast.With) and block in v.body
                    )
                    owner.body.insert(owner.body.index(block) + 1, block.body.pop(pos))
                    self.note("join", "park only after the tending branches finish", c)

    def repair(self):
        self.normalize()
        self.calls = [c for c in self.calls if id(c.raw) not in self.removed]
        self.fix_transport()
        self.calls = [c for c in self.calls if id(c.raw) not in self.removed]
        self.clean(self.root.body[0])
        self.lexical()
        if self.x.axes:
            self.restore_axes()
            self.fix_warehouse()
        self.fix_machine_transfer()
        self.tool_return()
        self.close_conflicts()
        self.restore_precedence()
        self.recover_missing()
        self.clean(self.root.body[0])
        base = ast.unparse(ast.fix_missing_locations(self.root)) + "\n"
        # This clearance repair is valid for repeated pallet handling. A tending
        # robot serving multiple lathes has a different ownership boundary.
        if self.x.pallets and not self.x.env.get("lanes") and not self.x.env.get("sides"):
            adjustment, info = motion_edits(self.x, base, self.diag)
            if adjustment:
                base = adjustment
                self.note(
                    "scope", "per-item clearance before advancing to next item", count=info["changed"]
                )
        if not self.actions:
            return self.original, []
        require(header(base) == header(self.original), "Inconsistent task")
        return base, self.actions


def apply(x, code, issues):
    return Joint(x, code, issues).repair()
