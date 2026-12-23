"""Matched-input diagnostics and repair workflows. Labels are stored outside repair inputs."""

from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from ac3.core import WORK, read, write, sha, require, lines
from ac3.datasets.inputs import source, POSITIVES
from ac3.datasets.repairs import CELLS, mutation, calibration
from ac3.verification.inspect_dsl import diagnose
from .assess import initial, evaluate
from .repair import process, repair, body, REPAIR_GROUPS


def build_controlled(root, workers=4):
    calibration(root)
    jobs = [(s, i) for s in CELLS for i in range(1, 5)]

    def setup(item):
        case, i = item
        f = source(case)
        code, hidden = mutation(f.inputs, i)
        uid = sha([case, sha(code)])[:16]
        folder = root / "paired" / uid / "first"
        write(folder / "process.py", code)
        result, diagnosis = evaluate(f, folder, code)
        require(not result["complete"], f"Mutant has an allowed outcome: {uid}")
        print(case, i, uid, result["stage"], flush=True)
        return dict(
            id=uid,
            case=case,
            kind="controlled",
            input=sha(code),
            label=hidden,
            observed_stage=result["stage"],
        )

    with ThreadPoolExecutor(workers) as pool:
        rows = list(pool.map(setup, jobs))
    lines(root / "controlled.jsonl", rows)
    return rows


def natural(root, *, require_full=True):
    """Archive the whole failure census. Select one reproducible code failure per parent
    for the 7-way comparison. Never condition inclusion on the result of a repair.
    """
    pool = []
    for case in POSITIVES:
        f = source(case)
        bucket = {}
        for p in sorted((root / "generation" / case).glob("*/*/initial.json")):
            r = read(p)
            if r["method"] == "B0":
                continue
            folder = p.parent
            if r["status"] == "generated" and not (folder / "execution.json").exists():
                require(not require_full, "First submissions not yet complete")
                continue
            assessment = initial(f, folder)
            if assessment.get("complete"):
                continue
            source_hash = r.get("source") or sha(read(folder / "model/answer.json").get("text", ""))
            row = bucket.setdefault(
                source_hash,
                dict(
                    id=sha([case, source_hash])[:16],
                    input=source_hash,
                    case=case,
                    origins=[],
                    kind="natural",
                    observed_stage=assessment["stage"],
                    has_source=bool(r.get("source")),
                    selected=False,
                ),
            )
            row["origins"].append(str(folder.relative_to(root)).replace("\\", "/"))
        available = [r for r in bucket.values() if r["has_source"]]
        if available:
            # Target failures of the proposed generator first; no repair labels are inspected.
            row = min(
                available, key=lambda a: (not any("/M/" in name for name in a["origins"]), a["id"])
            )
            row["selected"] = True
            src = root / row["origins"][0]
            dst = root / "paired" / row["id"] / "first"
            for name in ("process.py", "assessment.json", "diagnosis.json"):
                write(dst / name, (src / name).read_bytes())
        pool.extend(bucket.values())
    lines(root / "natural.jsonl", pool)
    return [row for row in pool if row["selected"]]


def load_rows(root, kind):
    import json

    rows = [
        json.loads(line) for line in (root / f"{kind}.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    return [row for row in rows if row.get("selected", True)]


def compare(root, kind, *, methods=REPAIR_GROUPS, workers=4, online=False):
    rows = load_rows(root, kind)
    queue = [(r["id"], r["case"], method, r["input"]) for r in rows for method in methods]

    def trial(item):
        uid, case, method, digest = item
        path = root / "paired" / uid
        require(sha(path / "first/process.py") == digest, "Mismatched paired code")
        f = source(case)
        r = repair(f, path / "first", method, path / method, online=online)
        return r["passed"], r["rounds"]

    process(queue, trial, workers, root / f"paired-{kind}-errors.json")
