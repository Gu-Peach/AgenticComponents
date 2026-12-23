"""Matched experiments use only the original submitted text, public diagnostics and upstream facts.
The hidden mutation label, reference answer and old repair are never passed to a repair function."""

from __future__ import annotations
import difflib, json
from pathlib import Path
from ac3.core import read, write, require, sha, lines
from ac3.datasets.inputs import source
from ac3.verification.inspect_dsl import diagnose
from ac3.verification.repair import motion_edits
from .common import previous, prior_json, batch, recheck
from .patching import Editor, provenance, header


def first_cases():
    controls = []
    with previous() as z:
        for kind in ("controlled", "natural"):
            for line in z.read("study/" + kind + ".jsonl").splitlines():
                item = json.loads(line)
                if not item.get("selected", True):
                    continue
                uid = item["id"]
                src = "paired/" + uid + "/first/"
                code = z.read("study/" + src + "process.py").decode()
                require(sha(code) == item["input"], "Paired program changed")
                a = prior_json(z, src + "assessment.json")
                require(not a["complete"], "Ineligible passed input")
                diag = prior_json(z, src + "diagnosis.json")
                controls.append(
                    dict(case=item["case"], uid=uid, kind=kind, code=code, issues=diag["issues"])
                )
    require(len(controls) == 42 and len({c["uid"] for c in controls}) == 42, "Cohort mismatch")
    return controls


def diff(before, after):
    return "".join(
        difflib.unified_diff(
            before.splitlines(True),
            after.splitlines(True),
            "initial/process.py",
            "candidate/process.py",
            n=2,
        )
    )


def repair_pass(x, code, issues):
    result, changes = Editor(x, code, issues).repair()
    edited, info = motion_edits(x, result, issues)
    if edited:
        result = edited
        changes.append(dict(op="scope", reason=info["edit"], count=info["changed"]))
    return result, changes


def measure(f, old, updated, changes, folder):
    if old == updated or not changes:
        return dict(passed=False, status="unresolved", source=sha(old), changed=False)
    footprint = provenance(old, updated)
    entry = dict(changed=True, edits=changes, footprint=footprint)
    write(folder / "patch.diff", diff(old, updated))
    entry.update(recheck(f, updated, folder))
    return entry


def trial(item, root, method="local"):
    folder = root / "repair" / item["uid"]
    dest = folder / method
    path = dest / "result.json"
    code = item["code"]
    if path.exists():
        r = read(path)
        require(sha(code) == r["initial"], "Paired input mismatch")
        return r
    f = source(item["case"])
    write(folder / "initial.py", code)
    write(folder / "diagnosis.json", item["issues"])
    row = dict(uid=item["uid"], kind=item["kind"], case=item["case"], method=method, initial=sha(code))
    try:
        if method == "joint":
            from .joint import apply

            updated, changes = apply(f.inputs, code, item["issues"])
        else:
            updated, changes = repair_pass(f.inputs, code, item["issues"])
        row.update(measure(f, code, updated, changes, dest))
    except (
        SyntaxError,
        ValueError,
        StopIteration,
        KeyError,
        AttributeError,
        TypeError,
        IndexError,
    ) as e:
        row.update(passed=False, status="invalid_edit", error=str(e)[:240])
    write(path, row)
    return row


def launch_local(root, workers=6):
    trials = first_cases()
    return batch(trials, lambda item: trial(item, root), workers)
