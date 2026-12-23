"""Second round. Evidence-driven regional edits then optional control-flow realignment.

Reflow is explicitly separate from local success. It reassigns *existing* operations
to transaction windows, imposing a minimum reuse ratio on both sides. This is
never presented as a successful local patch or a new model sample.
"""

from __future__ import annotations

import ast
from collections import defaultdict, Counter
from copy import deepcopy
from ac3.core import require, one
from ac3.verification.inspect_dsl import parse, keywords
from ac3.generation.tree import emit, walk
from .planning import network
from .patching import parent, index, tag, header, provenance
from .joint import Joint, calls_under


class WindowEdits(Joint):
    def align_carriage(self):
        x = self.x
        if not x.ops("carry_rail") or not x.ops("lift_accept_release") or not x.ops("process_machine"):
            return
        rail = x.ops("carry_rail")[0]["device"]
        positions = x.devices[rail]["locations"]
        for take in self.calls:
            if (
                take.behavior != "accept_material"
                or take.get("source") != x.ops("lift_accept_release")[0]["source"]
            ):
                continue
            ref = rail + ".feed"
            if ref not in positions:
                continue
            if any(a.device == rail and a.get("target") == ref and a.earlier(take) for a in self.calls):
                continue
            self.insert(
                take,
                f"invoke('align',{rail},'move_to_location',target={ref})",
                "gantry must align with the source before acquiring a load",
            )

    def material_flow(self):
        """Move a feeder into the admission fork. Serialize row transfer and retraction."""
        x = self.x
        if not x.push:
            return
        e = x.env
        roller = e["roller"]
        fork = first = None
        for group in list(ast.walk(self.root)):
            if tag(group) != "par":
                continue
            lanes = [calls_under(n, self.calls) for n in group.body]
            moves = {v.device for lane in lanes for v in lane}
            if e["deck"] in moves and e["lift"] in moves and roller not in moves:
                fork = group
            if roller in moves and e["pusher"] in moves:
                for sub, actions in zip(group.body, lanes):
                    if actions and all(v.device == roller for v in actions) and first is None:
                        first = (group, sub)
                self.serial(group)
                self.note("serialize", "row present before push")
        if fork is not None and first:
            parent_seq, staging = first
            parent_seq.body.remove(staging)
            fork.body = [self.region("seq", fork.body), staging]
            self.note("parallel", "allow first row intake while the pallet arrives")

    def bind_assembly(self):
        """Resolve constant subject references when a one-off assembly has no job scope."""
        x = self.x
        if not x.env.get("member") or not x.env.get("root") or not x.env.get("operations"):
            return
        e = x.env
        outside = [c for c in self.calls if not c.loops]
        if len(outside) != len(self.calls):
            return
        load = next(
            (c for c in outside if c.device == e.get("loader") and c.behavior == "pick_and_place"), None
        )
        if not load:
            return
        for c in list(outside):
            if c.device == e["line"]:
                if c.behavior == "transport_to_exit":
                    c.raw.args[2] = ast.Constant("transport_to_position")
                    c.behavior = "transport_to_position"
                    self.set_field(c, "target", e["exit"], "use registered coupled endpoint")
                if c.behavior == "transport_to_position" and c.get("target") not in (
                    e["dock"],
                    e["exit"],
                ):
                    self.delete(c, "unregistered intermediate motion")
                if "subject_id" in c.arguments:
                    self.set_field(
                        c, "subject_id", "subject_id(" + e["root"] + ")", "assembly root identity"
                    )
            elif c.behavior in ("pick_and_place", "process_material"):
                self.set_field(c, "material", e["member"], "physical workpiece at fixture")
        for ref in (e["dock"], e["exit"]):
            same = [
                c
                for c in self.calls
                if id(c.raw) not in self.removed
                and c.device == e["line"]
                and c.behavior == "transport_to_position"
                and c.get("target") == ref
            ]
            for duplicate in same[1:]:
                self.delete(duplicate, "duplicate request on a coupled drive")
        self.clean(self.root.body[0])
        for p in list(ast.walk(self.root)):
            if tag(p) != "par" or load.raw not in ast.walk(p):
                continue
            lane = next(k for k in p.body if load.raw in ast.walk(k))
            rest = [v for v in p.body if v is not lane]
            if not any(
                c.behavior == "process_material" for q in rest for c in calls_under(q, self.calls)
            ):
                continue
            outer = next(n for n in ast.walk(self.root) if isinstance(n, ast.With) and p in n.body)
            p.body = rest
            outer.body.insert(outer.body.index(p), lane)
            self.note("order", "mount the member before the processing fan-out", load)
            if not any(c.device == load.device and c.behavior == "move_to_pose" for c in self.calls):
                self.insert(
                    load,
                    f"invoke('clear',{load.device},'move_to_pose',payload=payload('{load.device}.move_to_pose',target={load.device}.home))",
                    "clear the loading tool",
                    True,
                )

    def propose(self):
        self.align_carriage()
        self.material_flow()
        self.bind_assembly()
        if not self.actions:
            return None
        self.clean(self.root.body[0])
        return ast.unparse(ast.fix_missing_locations(self.root)) + "\n", self.actions


def owner(c):
    return c.device.strip("'\""), c.behavior


def identity(c):
    return (owner(c), tuple(sorted((k, str(c.get(k))) for k in c.arguments)))


def reflow(x, code, min_keep=0.7):
    """Recover broken fork/join scopes with a bijection on matching typed leaf instances.

    Only apply when there is substantial exact reuse in both the draft and proposed
    regions. Preserve all matched argument ASTs, source IDs, and the entire order.
    Cost is a multiset difference, not a textual comparison to a saved answer.
    """
    tree, original = parse(code)
    for stmt in ast.walk(tree):
        if isinstance(stmt, ast.With) and tag(stmt) in ("branch", "case", "otherwise"):
            return None
        if isinstance(stmt, ast.Expr) and ast.unparse(stmt.value.func) != "invoke":
            return None
    g = network(x)
    groups = defaultdict(list)
    for i, c in enumerate(original):
        groups[identity(c)].append((i, c))
    # Infer legal block priorities from the earliest retained action of each block.
    # No reference code or result of any other solver is used.
    first = {}
    for k, v in g.nodes.items():
        ids = []
        for a, _ in walk(v.block):
            if a["kind"] != "invoke":
                continue
            fields = a["fields"] or a["args"]
            args = tuple(
                sorted(
                    (key, str(ast.literal_eval(expr)) if expr.startswith(("'", '"')) else expr)
                    for key, expr in fields.items()
                )
            )
            ids.extend(i for i, c in groups.get(((a["device"], a["behavior"]), args), []))
        first[k] = min(ids, default=len(original))
    order = sorted(first, key=first.get)
    plan = g.default()
    plan["waves"] = [[k] for k in order]
    control, report = g.lower(x, plan)
    materialized, new = parse(emit(x.scene, g.head, control))
    matches = 0
    mapped = {}
    used = {c.node for c in original}
    counters = Counter()

    def fresh(base):
        counters[base] += 1
        name = f"edit_{base}_{counters[base]}"
        while name in used:
            name += "_"
        used.add(name)
        return name

    for n in ast.walk(materialized):
        if isinstance(n, ast.With) and tag(n) != "process":
            n.items[0].context_expr.args[0] = ast.Constant(fresh(tag(n)))
    for c in new:
        pool = groups.get(identity(c))
        if pool:
            _, old = pool.pop(0)
            c.raw.args = deepcopy(old.raw.args)
            c.raw.keywords = deepcopy(old.raw.keywords)
            matches += 1
            mapped[c.node] = old.node
        else:
            c.raw.args[0] = ast.Constant(fresh("required"))
    if matches < min_keep * max(len(original), len(new)):
        return None
    tree.body[0].body = materialized.body[0].body
    result = ast.unparse(ast.fix_missing_locations(tree)) + "\n"
    if result == code:
        return None
    return result, [
        dict(
            op="region_reflow",
            reason="recover control scopes preserving matched calls",
            matched=matches,
            original=len(original),
            required=len(new),
            min_keep=min_keep,
            priorities=order,
            retained=mapped,
            scheduled=report["execution"],
        )
    ]


def second(x, code, diag):
    modified = WindowEdits(x, code, diag).propose()
    if modified:
        return modified
    return reflow(x, code) or (code, [])
