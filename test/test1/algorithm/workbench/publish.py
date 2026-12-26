"""Emit the final report only when all frozen comparisons have evidence. No fallback to development results."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import tempfile
import subprocess
import sys
from collections import Counter

from common import HERE, WORK, IDS, FOCUS, SNAP, digest, load, write
from collect import BATCHES, METHODS, aggregate, export_tables
from evaluate import read_trial
from evidence import archive, verify
from dependencies import identify
from analysis_tables import GROUPS
from dashboard import render

OUT = WORK / "published"


def verify_whole(study):
    output = []
    for sid in IDS:
        batches = ("confirmed", "confirmed") if sid in FOCUS else ("all18", "completeM")
        data = [
            read_trial(WORK / "runs" / name / (sid + "-O." + method + ".1.json.gz"))
            for name, method in zip(batches, ("M0", "M"))
        ]
        matched = {
            k: data[0][k] == data[1][k]
            for k in ("frameHash", "world", "steps", "ticks", "resources", "status")
        }
        output.append(dict(scene=sid, **matched))
        if not all(matched.values()):
            raise ValueError("Compare original orders " + sid)
    study["orders_agree"] = output
    if not all(r["consistent"] for r in study["scenes"]):
        raise ValueError("Non-repeatable whole order")
    if any(x["verdict"] in ("not-triggered", "unresolved") for x in study["primary"]):
        raise ValueError("Review actual injection and unresolved outcomes")


def check_lock():
    freeze = load(WORK / "freeze.json")
    differences = [rel for rel, h in freeze["inputs"].items() if digest(SNAP / rel) != h]
    if differences:
        raise ValueError("Changed frozen input " + str(differences[:8]))
    for key in BATCHES:
        lock = load(WORK / "runs" / key / "lock.json")
        for name, value in lock.get("sources", {}).items():
            source = HERE.parents[1]/"dataset/workbench"/name if name=="protocol.json" else HERE/name
            if digest(source) != value:
                raise ValueError("Batch source mismatch " + key + " " + name)
    if load(WORK / "runs/confirmed/lock.json")["executable"] != digest(WORK / "bin/replay.mjs"):
        raise ValueError("Wrong revision of executable")
    if load(WORK / "dependencies.json") != identify():
        raise ValueError("Runtime package versions changed")
    if digest(WORK / "matrix.json") != freeze["matrix"]:
        raise ValueError("Untracked corrections to candidate design")
    if load(WORK / "cases/reviewed.json") != load(HERE.parents[1] / "dataset/workbench/实验用例矩阵.json"):
        raise ValueError("Candidate list changed")
    if digest(WORK / "cases/build-41.json") != digest(WORK / "cases/build-73.json"):
        raise ValueError("Variant build discrepancy")
    return freeze


def provenance(study, archive_info, freeze):
    return {
        "batch": "AC1-replay",
        "design_version": "1.0",
        "candidate_version": "1.1",
        "git_base": freeze["commit"],
        "source_count": len(freeze["inputs"]),
        "working_copy_deltas": [x for x in freeze["source_delta"] if x.startswith("apps/")],
        "platform": freeze["platform"],
        "python": freeze["python"],
        "node": freeze["node"],
        "packages": freeze["deps"],
        "external": identify(),
        "step": freeze["timestep"],
        "bound_ticks": freeze["budgets"],
        "mode": "validation",
        "seeds": [41, 73],
        "candidate_edits": digest(WORK / "cases/cards.json"),
        "original_builds": freeze["builds"],
        "scope": "§2.3.1, §2.3.2, §2.3.3(1), §2.3.3(3), §2.3.3(4)",
        "candidate_executions": len(study["primary"]),
        "expected_families": list(GROUPS),
        "main_design": list(METHODS),
        "archive": archive_info,
        "compiler_status": dict(Counter(x["diagnosis"] for x in study["primary"])),
        "repeatability_definition": "Exact decompressed trial JSON and gzip digest comparisons, excluding measured host wall clock. Identical simulations have one stored trace.",
        "source_locations": "freeze.json and snapshot/ in evidence.zip. Only local overrides and the S16 modules are bundled.",
        "design_digest_at_freeze": freeze["design"],
        "protocol": load(HERE.parents[1] / "dataset/workbench/protocol.json"),
    }


def write_sums(out):
    lines = [
        f"{digest(p)}  {p.name}"
        for p in sorted(out.iterdir())
        if p.is_file() and p.name != "checksums.sha256"
    ]
    (out / "checksums.sha256").write_text("\n".join(lines) + "\n", encoding="utf8", newline="\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    frozen = check_lock()
    obj = aggregate(strict=True)
    verify_whole(obj)
    staging = Path(tempfile.mkdtemp(prefix="AC1-ship-", dir=WORK))
    export_tables(staging, obj)
    from paper import export
    export(staging)
    summary = archive(staging)
    from claims import claims

    write(staging / "case-evidence.json", claims(staging))
    render(staging, obj)
    pdf_python = os.environ.get("AC1_REPORT_PYTHON", sys.executable)
    subprocess.run([pdf_python, "-B", "-X", "utf8", str(HERE / "briefing.py"), str(staging)], check=True)
    verified = provenance(obj, summary, frozen)
    write(staging / "environment.json", verified)
    write_sums(staging)
    verify(staging)
    args.out.mkdir(parents=True, exist_ok=True)
    for path in staging.iterdir():
        temp = args.out / (path.name + ".publishing")
        shutil.copyfile(path, temp)
        if digest(path) != digest(temp):
            raise ValueError("Copy failed " + path.name)
        temp.replace(args.out / path.name)
    print("Release", args.out, summary, flush=True)


if __name__ == "__main__":
    main()
