"""Paired comparison registry. No selection on the old or new repair endpoint."""

from __future__ import annotations
from ac3.core import write, read, sha, require
from ac3.datasets.inputs import source
from ac3.verification.inspect_dsl import diagnose
from .cohort import first_cases, trial, measure
from .common import batch, previous, prior_json, freeze_files
from .reconcile import second
from .patching import provenance

LOCK = ["patching.py", "cohort.py", "joint.py", "reconcile.py", "repair_study.py"]
SETTINGS = dict(
    rounds=2,
    reuse_fraction=0.70,
    frame_limit=500000,
    model_calls=0,
    local="batched typed argument and state-based statement edits",
    second="targeted motion or resource fix, otherwise control reflow retaining >=70% on each side",
)


def extra_inputs():
    rows = []
    with previous() as z:
        for l in z.read("study/natural.jsonl").splitlines():
            import json

            row = json.loads(l)
            if row.get("selected") or not row.get("has_source"):
                continue
            path = row["origins"][0]
            code = z.read("study/" + path + "/process.py").decode("utf-8")
            require(sha(code) == row["input"], "Checksum on held-out program")
            d = prior_json(z, path + "/diagnosis.json")
            rows.append(
                dict(kind="extension", uid=row["id"], case=row["case"], code=code, issues=d["issues"])
            )
    return rows


def repair_pair(item, root):
    f = source(item["case"])
    folder = root / "repair" / item["uid"]
    if (folder / "verdict.json").is_file():
        record = read(folder / "verdict.json")
        require(record["initial"] == sha(item["code"]), "Changed input program")
        return record
    r1 = trial(item, root, "joint")
    first_path = folder / "joint"
    report = dict(
        case=item["case"],
        kind=item["kind"],
        uid=item["uid"],
        initial=sha(item["code"]),
        round1=r1["passed"],
        rounds=1 if r1.get("changed") else 0,
        repair_type="local" if r1.get("changed") else "unresolved",
    )
    last = r1
    if not r1["passed"]:
        p = folder / "second"
        code = (
            (first_path / "process.py").read_bytes().decode("utf8")
            if (first_path / "process.py").exists()
            else item["code"]
        )
        try:
            changed, edits = second(f.inputs, code, diagnose(f.inputs, code)["issues"])
            r2 = measure(f, code, changed, edits, p)
        except (
            SyntaxError,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            StopIteration,
            AttributeError,
        ) as exc:
            r2 = dict(passed=False, status="invalid_edit", error=str(exc)[:180])
        write(p / "result.json", r2)
        if r2.get("changed"):
            report.update(
                repair_type="reflow" if r2["edits"][0]["op"] == "region_reflow" else "local",
                rounds=report["rounds"] + 1,
            )
            last = r2
            first_path = p
    report.update(
        passed=last["passed"],
        status=last["status"],
        error=last.get("error"),
        key=last.get("key"),
        local_pass=last["passed"] and report["repair_type"] == "local",
        last=first_path.name,
    )
    if last["passed"]:
        final = (first_path / "process.py").read_bytes().decode("utf-8")
        report.update(source=sha(final), retention=provenance(item["code"], final))
        write(folder / "final.py", final)
    write(folder / "verdict.json", report)
    return report


def study(root, *, cohort="paired", workers=5):
    freeze_files(root, "repair", LOCK, SETTINGS)
    cases = first_cases() if cohort == "paired" else extra_inputs()
    return batch(cases, lambda it: repair_pair(it, root), workers)
