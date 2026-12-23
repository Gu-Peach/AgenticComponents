"""Exploratory second-step arbitration on the same first edits as the typed study.

Do not consult the other policy's second submission or success flag. For a
partial alignment, match the entire set of material-consuming operations, and
require at least half of ALL calls to match. Classify those outcomes separately.
"""

from __future__ import annotations

import ast
from collections import Counter, defaultdict
from ac3.core import require, read, write, sha
from ac3.datasets.inputs import source
from ac3.verification.inspect_dsl import parse, diagnose
from .common import batch, freeze_files
from .cohort import measure, first_cases
from .patching import tag, provenance
from .joint import calls_under
from .reconcile import reflow, identity, WindowEdits
from .planning import network
from .repair_study import extra_inputs

POSITIONING = (
    "move_to_pose",
    "stop_conveying",
    "transport_to_position",
    "move_to_location",
    "lift_to_level",
)
POLICY = dict(
    common_first="typed/1",
    attempts=2,
    strict_fraction=0.7,
    motion_only_fraction=0.5,
    motion_only_skills=list(POSITIONING),
    motion_only_requires="100% nonempty exact multiset match of remaining typed actions",
    ranking="a local window edit covering all roles and joins before a supported realignment",
    post_hoc=True,
)


def inventory(code, *, work_only=False):
    return Counter(identity(c) for c in parse(code)[1] if not work_only or c.behavior not in POSITIONING)


def covers_joins(x, code):
    """Every registered co-start must have an enclosing fork with distinct owners per lane."""
    groups = defaultdict(list)
    for item in network(x).nodes.values():
        if item.group:
            groups[item.group].append(set(item.owners))
    if not groups:
        return True
    tree, calls = parse(code)
    forks = [
        [{c.device for c in calls_under(lane, calls)} for lane in n.body]
        for n in ast.walk(tree)
        if tag(n) == "par"
    ]

    def cover(needed, lanes):
        if not needed:
            return True
        return any(
            needed[0] <= lane and cover(needed[1:], lanes[:i] + lanes[i + 1 :])
            for i, lane in enumerate(lanes)
        )

    return all(any(cover(g, lanes) for lanes in forks) for g in groups.values())


def projected(x, code):
    proposal = reflow(x, code, min_keep=POLICY["motion_only_fraction"])
    if not proposal:
        return None
    revised, notes = proposal
    report = notes[0]
    # The alignment procedure does not change, remove or duplicate unmatched
    # material-consuming actions in the additional, motion-only regime.
    if report["matched"] >= POLICY["strict_fraction"] * max(report["original"], report["required"]):
        report.update(regime="strict", min_keep=POLICY["strict_fraction"])
    else:
        before = inventory(code, work_only=True)
        if not before or before != inventory(revised, work_only=True):
            return None
        report.update(regime="motion_only", matched_non_motion=sum(before.values()))
    return revised, notes


def choose(x, code):
    """Select one second candidate using only static order, argument and fork information."""
    issues = diagnose(x, code)["issues"]
    local = WindowEdits(x, code, issues).propose()
    global_edit = projected(x, code)
    if not global_edit:
        return local or (code, [])
    if local and inventory(local[0]) == inventory(global_edit[0]) and covers_joins(x, local[0]):
        return local
    return global_edit


def trial(item, root):
    uid = item["uid"]
    first = root / "typed" / uid
    dest = root / "alignment" / uid
    initial = item["code"]
    require(sha(initial) == sha(root / "repair" / uid / "initial.py"), "Different input")
    original = read(first / "1/result.json")
    if (dest / "result.json").exists():
        saved = read(dest / "result.json")
        require(
            saved["initial"] == sha(initial) and saved["first_digest"] == sha(original),
            "Different first attempt",
        )
        return saved
    row = dict(
        uid=uid,
        case=item["case"],
        kind=item["kind"],
        initial=sha(initial),
        first=original["passed"],
        first_digest=sha(original),
        passed=False,
    )
    code = initial
    if original.get("changed"):
        code = (first / "1/process.py").read_bytes().decode()
        require(sha(code) == original["source"], "First submitted source changed")
    verdict = original
    row["path"] = "typed/1"
    row["mode"] = "first"
    if not original["passed"]:
        row["path"] = "alignment/2"
        f = source(item["case"])
        try:
            updated, edits = choose(f.inputs, code)
            if edits:
                row["mode"] = edits[0].get("regime", "window")
            else:
                row["mode"] = "unresolved"
            verdict = measure(f, code, updated, edits, dest / "2")
            if verdict.get("changed"):
                code = updated
        except (
            SyntaxError,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            StopIteration,
            RecursionError,
            AttributeError,
        ) as ex:
            verdict = dict(passed=False, status="invalid_edit", changed=False, error=str(ex)[:180])
            row["mode"] = "invalid_edit"
        write(dest / "2/result.json", verdict)
    row.update(
        passed=verdict["passed"],
        status=verdict["status"],
        key=verdict.get("key"),
        error=verdict.get("error"),
    )
    if row["passed"]:
        base = initial
        try:
            parse(base)
        except (SyntaxError, ValueError):
            from .binding_repair import surface

            base = surface(base)[0]
        retention = provenance(base, code)
        fraction = retention["untouched_calls"] / max(retention["before"], retention["after"])
        scope = (
            "large_change"
            if fraction < 0.7
            else ("reflow" if row["mode"] in ("motion_only", "strict") else "local")
        )
        row.update(retention=retention, unchanged=fraction, repair_type=scope, source=sha(code))
        require(row["source"] == verdict["source"], "Final source mismatch")
        write(dest / "final.py", code)
    write(dest / "result.json", row)
    return row


def study(root, workers=4):
    freeze_files(root, "alignment", ["alignment.py", "binding_repair.py", "reconcile.py"], POLICY)
    items = first_cases() + extra_inputs()
    return batch(sorted(items, key=lambda t: t["case"] != "S02"), lambda it: trial(it, root), workers)
