"""Constrained local edits on the candidate AST.

Use public, typed leaves to recover a missing field or obligation. Do not use a
gold source, a mutation script, the evaluation goal or known bug locations.
Unresolved regions are offered to the model as bounded line edits.
"""

from __future__ import annotations
import ast
from collections import Counter
from copy import deepcopy
import json

from ac3.core import sha, require
from ac3.generation.catalog import extract
from ac3.generation.tree import emit, assign_ids
from ac3.generation.model import ask
from ac3.generation.prompts import generation_messages
from .inspect_dsl import parse, keywords, literal
from .feedback import summary, feedback_info


def enclosing(root):
    places = {}
    for b in ast.walk(root):
        for i, n in enumerate(
            getattr(b, "body", []) if isinstance(getattr(b, "body", None), list) else []
        ):
            if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call):
                places[n.value] = (b, i)
    return places


def partners(calls, c):
    return [
        q for q in calls if q.behavior == c.behavior and q.device == c.device and q.scope == c.scope
    ]


def closest(prototypes, c, scope=True):
    pool = partners(prototypes, c) if scope else []
    if not pool:
        pool = [p for p in prototypes if (p.device, p.behavior) == (c.device, c.behavior)]
    if not pool:
        return None
    return max(pool, key=lambda p: sum(c.get(k) == p.get(k) for k in p.arguments))


def fresh(stmt, existing):
    s = deepcopy(stmt)
    for n in ast.walk(s):
        if isinstance(n, ast.Call) and ast.unparse(n.func) in ("seq", "par", "repeat", "invoke"):
            token = "repair_" + str(literal(n.args[0]))
            while token in existing:
                token += "_"
            n.args[0] = ast.Constant(token)
            existing.add(token)
    return s


def restore_argument(root, c, p, issue):
    key = issue["field"]
    call = c.raw
    if key == "payload" and c.binding:
        keywords(call)["payload"].args[0] = ast.Constant(c.device + "." + c.behavior)
        return True
    if p is None or key not in p.arguments:
        return False
    container = keywords(call).get("payload", call)
    if not isinstance(container, ast.Call):
        return False
    # Bind against the lexical scope of this candidate, not names from a template.
    expr = deepcopy(p.arguments[key])
    names = {a[0]: b[0] for a, b in zip(p.loops, c.loops)}
    for n in ast.walk(expr):
        if isinstance(n, ast.Name) and n.id in names:
            n.id = names[n.id]
    if key in c.arguments:
        item = next(q for q in container.keywords if q.arg == key)
        if ast.unparse(item.value) == ast.unparse(expr):
            return False
        item.value = expr
    else:
        container.keywords.append(ast.keyword(arg=key, value=expr))
    return True


def local_rule(x, code, issues):
    """Repair one causal defect per round. Unaffected statements are retained."""
    root, calls = parse(code)
    places = enclosing(root)
    byid = {c.node: c for c in calls}
    # Derive possible providers independently from order, transfers, points and skills.
    header, default, _, _ = extract(x)
    _, templates = parse(emit(x.scene, header, assign_ids(default)))
    existing = {n.value for n in ast.walk(root) if isinstance(n, ast.Constant) and type(n.value) == str}
    for fault in issues:
        kind = fault["code"]
        c = byid.get(fault.get("node"))
        dev = fault.get("device")
        edit = None
        if c and "field" in fault:
            p = closest(templates, c)
            if p and c.behavior == "rotate_to_station":
                # Repeated rotations have positional meaning; request ordinal selects the point.
                same = [q for q in calls if q.device == dev and q.behavior == c.behavior]
                options = [q for q in templates if q.device == dev and q.behavior == c.behavior]
                p = options[same.index(c) % len(options)]
            if restore_argument(root, c, p, fault):
                edit = "bind:" + fault["field"]
        elif c and fault.get("producer"):
            provider = byid.get(fault["producer"]["node"])
            if not provider:
                continue
            parent, i = places[c.raw]
            previous, j = places[provider.raw]
            if parent is previous and i < j:
                # Reestablish the producer, clearance and consumption order inside one sequence.
                consumer = parent.body.pop(i)
                at = j
                while at < len(parent.body):
                    row = parent.body[at]
                    if not isinstance(row, ast.Expr):
                        break
                    other = next((p for p in calls if p.raw is row.value), None)
                    if not other or other.behavior not in (
                        "move_to_pose",
                        "lift_to_level",
                        "move_to_position",
                        "stop_conveying",
                    ):
                        break
                    if kind == "RELEASE_ORDER" and other.behavior == "stop_conveying":
                        break
                    at += 1
                parent.body.insert(at, consumer)
                edit = "restore-precedence"
        elif kind in ("NO_DELIVERY", "NO_OPERATION", "NO_RETREAT"):
            if kind == "NO_DELIVERY":
                ops = [
                    v
                    for v in calls
                    if v.behavior.startswith("transport_to_")
                    and (
                        (c and c.scope == v.scope and str(v.get("target")).endswith(".exit"))
                        or (not c and v.device == dev)
                    )
                ]
                for p in ops:
                    if any(
                        q.device == p.device
                        and q.behavior == "release_material"
                        and q.scope == p.scope
                        and q.material == p.material
                        for q in calls
                    ):
                        continue
                    if not p.arguments.get("subject_id"):
                        continue
                    parent, j = places[p.raw]
                    atom = ast.parse(
                        f"invoke('deliver', {p.device}, 'release_material', "
                        f"subject_id={p.get('subject_id')})"
                    ).body[0]
                    parent.body.insert(j + 1, fresh(atom, existing))
                    edit = "deliver-after-arrival"
                    break
            if kind == "NO_OPERATION":
                if c and c.behavior == "carry_material":
                    points = [p for p in templates if p.behavior == "process_material"]
                    program = [p for p in calls if p.behavior == "rotate_to_station"]
                    if points and len(program) > 1:
                        op = points[0]
                        parent, j = places[program[-1].raw]
                        parent.body.insert(j, fresh(ast.Expr(op.raw), existing))
                        edit = "insert-required-process"
                else:
                    needed = next(
                        (v for v in templates if v.behavior == "machine_material" and v.device == dev),
                        None,
                    )
                    for q in calls:
                        if (
                            needed
                            and q.behavior == "pick_and_place"
                            and q.scope == needed.scope
                            and q.get("source") in (dev + ".work", dev + ".chuck", "job.station")
                        ):
                            parent, j = places[q.raw]
                            parent.body.insert(j, fresh(ast.Expr(needed.raw), existing))
                            edit = "process-before-return"
                            break
            if kind == "NO_RETREAT" and c:
                parent, j = places[c.raw]
                missing = {a["device"] for a in x.ops("unload_slot")} - {
                    p.device for p in calls if p.behavior == "move_to_pose"
                }
                for dev in sorted(missing):
                    p = next(n for n in templates if n.device == dev and n.behavior == "move_to_pose")
                    parent.body.insert(j, fresh(ast.Expr(p.raw), existing))
                    edit = "clear-before-departure"
        if edit:
            return ast.unparse(ast.fix_missing_locations(root)) + "\n", dict(
                type="local", edit=edit, evidence=fault
            )
    return "", {}


def motion_edits(x, code, issues):
    """Resolve a stale position/blocked feeder by moving the arm withdrawal
    inside the iteration that produced the obstruction, preserving its branch."""
    runtime = next((v for v in issues if v["code"] == "EXECUTION"), None)
    if not runtime:
        return "", {}
    root, calls = parse(code)
    places = enclosing(root)
    fault = runtime["message"]
    count = 0
    if any(k in fault for k in ("waiting_preconditions", "Sustaining evidence lost")):
        for pick in calls:
            if pick.behavior != "pick_and_place" or not pick.loops:
                continue
            homes = [c for c in calls if c.device == pick.device and c.behavior == "move_to_pose"]
            if len(homes) != 1:
                continue
            back = homes[0]
            if len(back.loops) >= len(pick.loops):
                continue
            outer, _ = places[back.raw]
            inner, _ = places[pick.raw]
            if len(outer.body) < 2 or ast.unparse(inner.items[0].context_expr.func) != "seq":
                continue
            stmt = next(n for n in outer.body if isinstance(n, ast.Expr) and n.value is back.raw)
            outer.body.remove(stmt)
            j = next(
                j for j, n in enumerate(inner.body) if isinstance(n, ast.Expr) and n.value is pick.raw
            )
            inner.body.insert(j + 1, stmt)
            count += 1
    if count:
        return ast.unparse(ast.fix_missing_locations(root)) + "\n", dict(
            type="local", edit="restore-clearance-in-pick-loop", changed=count, evidence=runtime
        )
    return "", {}


def patch_text(code, edits):
    rows = code.splitlines()
    require(isinstance(edits, list) and 1 <= len(edits) <= 4, "One to four local edits required")
    last = len(rows) + 1
    for e in sorted(edits, key=lambda a: a["start"], reverse=True):
        i, j = e["start"], e["end"]
        require(
            type(i) == type(j) == int and 2 <= i <= j <= len(rows) and j < last,
            "Overlapping or invalid line span",
        )
        replacement = e["text"].splitlines()
        require(len(replacement) <= 16 and j - i < 12, "Edit too large for a local correction")
        rows[i - 1 : j] = replacement
        last = i
    return "\n".join(rows) + "\n"


def local(x, code, trace, method, folder, tag, attempt, online):
    issues = feedback_info(method, trace)
    if method != "A3":
        try:
            changed, info = local_rule(x, code, issues)
            if changed and sha(changed) != sha(code):
                return changed, info
            if method != "A5":
                changed, info = motion_edits(x, code, issues)
                if changed and sha(changed) != sha(code):
                    return changed, info
        except (
            SyntaxError,
            KeyError,
            ValueError,
            AttributeError,
            IndexError,
            TypeError,
            StopIteration,
        ):
            pass
    if not online:
        return "", dict(type="unresolved", error="No verified local operator")
    head, _, cat, loops = extract(x)
    messages = generation_messages(x, head, cat, loops, "M")
    messages[0]["content"] = (
        "你是工艺 DSL 局部修复器。根据工步和绑定及失败证据只给出最小修改。禁止修改订单头。"
        '只返回JSON对象 {"edits":[{"start":起始行号,"end":结束行号,"text":"替换的完整源码行，保留缩进"}]}。'
        "行号从1起，包含两端。最多4个互不重叠的替换，每个至多12行换16行。"
        "一个repeat需要一个子树，多步用seq。禁止普通Python语句，禁止写入外部文件。"
    )
    numbered = "\n".join(f"{i}: {s}" for i, s in enumerate(code.splitlines(), 1))
    messages[1]["content"] += json.dumps(dict(候选=numbered, 诊断=issues[:8]), ensure_ascii=False)
    rec = ask(tag, messages, folder / "model", limit=4096)
    try:
        result = patch_text(code, rec["parsed"]["edits"])
        return result, dict(type="model-local", request=summary(rec))
    except (KeyError, ValueError, TypeError, IndexError, AttributeError) as e:
        return code, dict(type="rejected-edit", request=summary(rec), error=str(e)[:190])
