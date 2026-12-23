"""Post-study extension: recover malformed calls before applying the causal patcher.

Assign only same-owner/compatible-skill slots, preserve the original call IDs and
task header. Reconstructed arguments use typed, public data; one slot cannot
satisfy two candidate leaves. Unmatched actions remain explicit in the edit log.
"""

from __future__ import annotations

import ast, json, re
from collections import Counter, defaultdict
from copy import deepcopy
from ac3.core import require, read, sha, write
from ac3.generation.tree import walk
from ac3.verification.inspect_dsl import keywords, literal, parse
from .patching import tag, parent, index, provenance, snapshot_signature
from .planning import network
from .cardinality import improve


def surface(code):
    notes = []

    def prefix(match):
        notes.append(dict(op="block", reason="restore missing with"))
        return match[1] + "with " + match[2]

    normalized = re.sub(r"(?m)^([ \t]*)((?:seq|par|repeat|branch)\([^\n]+\):[ \t]*$)", prefix, code)
    tree = ast.parse(normalized)
    for item in ast.walk(tree):
        if not isinstance(item, ast.Expr) or not isinstance(item.value, ast.Call):
            continue
        node = item.value
        if ast.unparse(node.func) != "invoke":
            continue
        if len(node.args) > 3:
            extra = node.args[3:]
            if all(
                isinstance(a, ast.Call) and ast.unparse(a.func) in ("subject_id", "quantity", "payload")
                for a in extra
            ):
                for expr in extra:
                    kind = ast.unparse(expr.func)
                    if kind == "payload" and not any(z.arg == "payload" for z in node.keywords):
                        node.keywords.append(ast.keyword(arg="payload", value=expr))
                del node.args[3:]
                notes.append(dict(op="arity", line=node.lineno))
    return ast.unparse(ast.fix_missing_locations(tree)) + "\n", notes


def field_key(expr):
    if isinstance(expr, str):
        expr = ast.parse(expr, mode="eval").body
    if isinstance(expr, ast.Constant):
        return str(expr.value)
    return ast.unparse(expr)


def cost(c, slot):
    n = slot["command"]
    equal = c.behavior == n["behavior"]
    if c.device.strip("'\"") != n["device"]:
        return None
    if not equal and {c.behavior, n["behavior"]} != {"transport_to_exit", "transport_to_position"}:
        return None
    value = 0 if equal else 5
    props = n["fields"] or n["args"]
    for k in set(props) | set(c.arguments):
        if k not in props or k not in c.arguments:
            value += 1
        elif field_key(c.arguments[k]) != field_key(props[k]):
            value += 5 if k in ("material", "target", "source", "subject_id", "angleTag") else 2
    target = next((c.get(k) for k in ("target", "source") if c.get(k)), None)
    if isinstance(target, str) and any(v == target for v in props.values()):
        value -= 3
    if slot["scope"] and slot["scope"] == c.scope:
        value -= 6
    return value


def prototypes(g):
    result = []

    def add(node, scope):
        if node["kind"] == "invoke":
            result.append({"command": node, "scope": scope})
        else:
            if node["kind"] == "repeat":
                scope = scope + (node["over"],)
            for c in node["children"]:
                add(c, scope)

    outer = (g.outer[1],) if g.outer else ()
    for b in g.nodes.values():
        add(b.block, outer)
    return result


def restore(x, code):
    src, changes = surface(code)
    root, calls = parse(src)
    g = network(x)
    slots = prototypes(g)
    if any(tag(node) == "branch" for node in ast.walk(root)):
        return src, changes
    grouping = defaultdict(list)
    for j, slot in enumerate(slots):
        grouping[slot["command"]["device"]].append(j)
    pairs = []
    for i, c in enumerate(calls):
        for j in grouping[c.device.strip("'\"")]:
            v = cost(c, slots[j])
            if v is not None:
                pairs.append((v, abs(i / len(calls) - j / len(slots)), i, j))
    chosen = {}
    assigned = set()
    for _, _, i, j in sorted(pairs):
        if i in chosen or j in assigned:
            continue
        chosen[i] = j
        assigned.add(j)
    # No full program replacement. Require at least 60% of required operations
    # to have actual device/skill anchors in the submitted program.
    if len(chosen) < 0.6 * len(slots):
        return src, changes
    inventory = Counter((s["command"]["device"], s["command"]["behavior"]) for s in slots)
    seen = set()
    for i, c in enumerate(calls):
        name = c.device.strip("'\"")
        if i not in chosen:
            if name in x.devices and (
                x.devices[name]["type"] in ("material_source_station", "conveyor")
                or inventory[name, c.behavior] > 0
            ):
                p = parent(root, c.raw)
                p.body.pop(index(p, c))
                changes.append(
                    dict(
                        node=c.node,
                        op="remove_unmatched",
                        reason="unassigned service or redundant capacity",
                    )
                )
            continue
        n = slots[chosen[i]]["command"]
        fields = n["fields"] or n["args"]
        old = snapshot_signature(c.raw)
        node = c.node
        if node in seen:
            node = f"patch_{i}_{node}"
        seen.add(node)
        # Preserve local bind names when they denote the same row.
        aliases = {}
        for var, scope in c.loops:
            for collection, kind in [("items", "item"), ("pallets", "pallet"), ("jobs", "job")]:
                if collection in scope and isinstance(var, str):
                    aliases[kind] = var
        kw = []
        for key, val in fields.items():
            arg = ast.parse(val, mode="eval").body
            for t in ast.walk(arg):
                if isinstance(t, ast.Name) and t.id in aliases:
                    t.id = aliases[t.id]
            kw.append(ast.keyword(arg=key, value=arg))
        if n["fields"]:
            kw = [
                ast.keyword(
                    arg="payload",
                    value=ast.Call(
                        func=ast.Name(id="payload", ctx=ast.Load()),
                        args=[ast.Constant(n["device"] + "." + n["behavior"])],
                        keywords=kw,
                    ),
                )
            ]
        c.raw.args = [
            ast.Constant(node),
            ast.Name(id=n["device"], ctx=ast.Load()),
            ast.Constant(n["behavior"]),
        ]
        c.raw.keywords = kw
        if old != snapshot_signature(c.raw):
            changes.append(
                dict(op="typed_assignment", node=node, skill=n["behavior"], sources=n["sources"])
            )
    if not changes:
        return code, []

    # Remove newly empty containers. Never leave an empty/fabricated process body.
    def clean(p):
        for child in list(p.body):
            if not isinstance(child, ast.With):
                continue
            clean(child)
            if not child.body:
                p.body.remove(child)
            elif tag(child) == "par" and len(child.body) == 1:
                p.body[p.body.index(child)] = child.body[0]

    clean(root.body[0])
    require(root.body[0].body, "Empty result")
    return ast.unparse(ast.fix_missing_locations(root)) + "\n", changes


def normalize_and_patch(x, code, issues):
    if any(
        v["layer"] in ("L1", "L1/L2", "L2")
        or any(
            text in v.get("message", "")
            for text in ("Coupled group", "no registered factory", "Invalid", "Unknown")
        )
        for v in issues
    ):
        base, edits = restore(x, code)
    else:
        base, edits = code, []
    result, actions = improve(x, base, issues)
    return result, edits + actions


def study_one(item, root):
    """Exploratory reanalysis on the same inputs, two replay opportunities maximum."""
    from ac3.datasets.inputs import source
    from ac3.verification.inspect_dsl import diagnose
    from .cohort import measure
    from .reconcile import second

    f = source(item["case"])
    initial = item["code"]
    dest = root / "typed" / item["uid"]
    out = dest / "result.json"
    if out.exists():
        saved = read(out)
        require(sha(initial) == saved["initial"], "Input hash changed")
        return saved
    code = initial
    row = dict(
        case=item["case"],
        initial=sha(code),
        kind=item["kind"],
        uid=item["uid"],
        attempts=[],
        passed=False,
    )
    used_reflow = False
    for i, func in enumerate((normalize_and_patch, second), 1):
        try:
            diag = item["issues"] if code == initial else diagnose(f.inputs, code)["issues"]
            candidate, edits = func(f.inputs, code, diag)
            base = code
            if code == initial and edits:
                # For a pre-parse failure, compare the original order header, and
                # report arity normalization separately from changes to control flow.
                try:
                    parse(code)
                except (ValueError, SyntaxError):
                    base, notes = surface(code)
                    require(
                        base.splitlines()[0]
                        == ast.unparse(ast.parse(initial.splitlines()[0] + "\n    pass")).splitlines()[
                            0
                        ],
                        "Task header mismatch",
                    )
                    write(dest / "syntax_normalized.py", base)
            stage = measure(f, base, candidate, edits, dest / str(i))
            if stage.get("changed"):
                code = candidate
                used_reflow |= any(e["op"] == "region_reflow" for e in edits)
        except (
            KeyError,
            ValueError,
            AttributeError,
            TypeError,
            IndexError,
            StopIteration,
            SyntaxError,
            RecursionError,
        ) as e:
            stage = dict(changed=False, passed=False, status="invalid_edit", error=str(e)[:180])
        write(dest / str(i) / "result.json", stage)
        row["attempts"].append(
            {k: stage.get(k) for k in ("stage", "status", "passed", "source", "changed", "key", "error")}
        )
        if stage.get("passed"):
            row["passed"] = True
            row["reflow"] = used_reflow
            row["source"] = sha(code)
            row["retention"] = provenance(
                (
                    (dest / "syntax_normalized.py").read_bytes().decode()
                    if (dest / "syntax_normalized.py").exists()
                    else initial
                ),
                code,
            )
            write(dest / "final.py", code)
            break
    write(out, row)
    return row


def study(root, workers=4):
    from .common import batch, freeze_files
    from .repair_study import extra_inputs
    from .cohort import first_cases

    freeze_files(root, "typed", ["binding_repair.py"], dict(rounds=2, minimum_role_anchors=0.6))
    panel = first_cases() + extra_inputs()
    return batch(
        sorted(panel, key=lambda v: v["case"] == "S02"), lambda it: study_one(it, root), workers
    )
