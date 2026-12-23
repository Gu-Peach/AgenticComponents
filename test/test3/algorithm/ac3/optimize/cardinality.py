"""Explicit-batch multiplicity and owning-resource checks.

A supplementary iteration. Redundant explicit invocations can be pruned only when
all their typed signatures are explainable. Large reductions are labelled as such,
even when the remaining *second* edit is small.
"""

from __future__ import annotations
import ast
from collections import Counter
from ac3.core import sha, require, read, write
from ac3.datasets.inputs import source
from ac3.generation.tree import walk
from ac3.verification.inspect_dsl import parse, diagnose
from .patching import header, provenance, parent, index, tag
from .joint import apply, Joint, calls_under
from .reconcile import identity, second
from .cohort import first_cases, measure
from .common import freeze_files, batch
from .planning import network

PARAMS = dict(
    max_rounds=2,
    minimum_unique_coverage=0.85,
    max_region_change=0.3,
    compare="original unchanged program IDs and typed calls, count large reductions separately",
)


def frozen_signature(node):
    # Only literal strings require normalization. No evaluation of DSL source.
    def norm(v):
        try:
            val = ast.literal_eval(v)
        except (SyntaxError, ValueError):
            return str(v)
        return str(val)

    pairs = tuple(sorted((k, norm(v)) for k, v in (node["args"] or node["fields"]).items()))
    return (node["device"], node["behavior"]), pairs


def quota(x, code):
    tree, calls = parse(code)
    if any(tag(node) in ("repeat", "branch") for node in ast.walk(tree)):
        return code, []
    graph = network(x)
    slots = Counter(
        frozen_signature(n)
        for w in graph.nodes.values()
        for n, _ in walk(w.block)
        if n["kind"] == "invoke"
    )
    present = Counter(identity(c) for c in calls)
    if (
        not present.keys() <= slots.keys()
        or len(present) < len(slots) * PARAMS["minimum_unique_coverage"]
    ):
        return code, []
    duplicates = present - slots
    if not duplicates:
        return code, []
    editor = Joint(x, code, [])
    used = Counter()
    for c in editor.calls:
        k = identity(c)
        used[k] += 1
        if used[k] > slots[k]:
            editor.delete(c, "explicit invocation exceeds registered multiplicity")
    editor.clean(editor.root.body[0])
    text = ast.unparse(ast.fix_missing_locations(editor.root)) + "\n"
    require(header(text) == header(code), "Order changed")
    return text, [
        dict(
            op="prune_explicit",
            surplus=sum(duplicates.values()),
            distinct=len(present),
            required=len(slots),
            removals=editor.actions,
        )
    ]


def clearance(x, code):
    # The common picker in an accumulator may only withdraw once all parts on
    # the same sheet have left the machine. Only move existing home requests.
    if not (x.ops("process_machine") and x.ops("retrieve") and x.ops("transfer")):
        return code, []
    editor = Joint(x, code, [])
    devices = {t["device"] for t in x.ops("transfer")}
    for arm in devices:
        actions = [c for c in editor.calls if c.device == arm]
        takes = [c for c in actions if c.behavior == "pick_and_place"]
        homes = [c for c in actions if c.behavior == "move_to_pose" and c.get("target") == arm + ".home"]
        if not homes or not takes or len(takes) != len(x.ops("transfer")):
            continue
        if not any(c.raw.lineno < takes[-1].raw.lineno for c in homes):
            continue
        if not all(c.scope == takes[-1].scope for c in actions):
            continue
        last = homes[-1]
        for h in homes[:-1]:
            editor.delete(h, "hold clearance until all dependent sheet transfers finish")
        if last.raw.lineno < takes[-1].raw.lineno:
            src = parent(editor.root, last.raw)
            old = src.body.pop(index(src, last))
            dst = parent(editor.root, takes[-1].raw)
            dst.body.insert(index(dst, takes[-1]) + 1, old)
            editor.note("order", "clear only after last transfer", last)
        editor.clean(editor.root.body[0])
    if not editor.actions:
        return code, []
    return ast.unparse(ast.fix_missing_locations(editor.root)) + "\n", editor.actions


def improve(x, code, issues):
    text, first = apply(x, code, issues)
    text, pruned = quota(x, text)
    text, moved = clearance(x, text)
    return text, first + pruned + moved


def validate(item, root):
    dest = root / "refinement" / item["uid"]
    status = dest / "verdict.json"
    f = source(item["case"])
    x = f.inputs
    if status.exists():
        verdict = read(status)
        require(verdict["initial"] == sha(item["code"]), "Draft changed")
        return verdict
    before = item["code"]
    write(dest / "initial.py", before)
    report = dict(
        case=item["case"], kind=item["kind"], uid=item["uid"], initial=sha(before), attempts=[]
    )
    code = before
    reflow = False
    for label in ("joint", "second"):
        try:
            func = improve if label == "joint" else second
            diag = item["issues"] if code == before else diagnose(x, code)["issues"]
            revision, notes = func(x, code, diag)
            stage = measure(f, code, revision, notes, dest / label)
        except (
            ValueError,
            IndexError,
            KeyError,
            AttributeError,
            TypeError,
            StopIteration,
            SyntaxError,
        ) as e:
            stage = dict(changed=False, passed=False, status="invalid_edit", error=str(e)[:202])
        if stage["changed"]:
            code = revision
            reflow |= any(t["op"] == "region_reflow" for t in notes)
        write(dest / label / "result.json", stage)
        report["attempts"].append(
            dict(
                stage=label,
                passed=stage["passed"],
                status=stage["status"],
                error=stage.get("error"),
                key=stage.get("key"),
                changed=stage["changed"],
            )
        )
        if stage["passed"]:
            break
    passed = stage["passed"]
    report.update(
        passed=passed,
        first=report["attempts"][0]["passed"],
        rounds=sum(t["changed"] for t in report["attempts"]),
        repair_type="unresolved" if not passed else "reflow" if reflow else "local",
    )
    if passed:
        footprint = provenance(before, code)
        fraction = footprint["untouched_calls"] / max(footprint["before"], footprint["after"])
        report.update(retention=footprint, unchanged_fraction=fraction, source=sha(code))
        if fraction < 1 - PARAMS["max_region_change"]:
            report["repair_type"] = "large_change"
        write(dest / "final.py", code)
    write(status, report)
    return report


def run_refinement(root, workers=5):
    freeze_files(root, "refinement", ["cardinality.py"], PARAMS)
    return batch(first_cases(), lambda item: validate(item, root), workers)
