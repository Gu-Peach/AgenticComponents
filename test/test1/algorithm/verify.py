
"""Offline verification of the released chapter 2 experiments, from any working directory."""
from pathlib import Path
from collections import Counter
from xml.etree import ElementTree
import csv
import json
import os
import subprocess
import sys

BASE = Path(__file__).resolve().parent
LAB = BASE.parent
DATA = LAB / "dataset"
RESULTS = LAB / "results"


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def call(section, name, *args):
    env = dict(os.environ, PYTHONUTF8="1")
    for k in ("AC1_WORK", "AC1_DEPS", "AC_V4_EVIDENCE", "PYTHONOPTIMIZE"):
        env.pop(k, None)
    subprocess.run([sys.executable, "-B", "-X", "utf8", name, *args],
                   cwd=BASE / section, env=env, check=True)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def verify():
    call("workbench", "audit_release.py")
    call("workbench", "test_oracle.py")
    call("workbench", "paper.py")
    call("openplc", "preflight.py", "--check")
    call("openplc", "archive.py", "--verify")
    out = RESULTS / "openplc"
    summary = read(out / "summary.json")
    profiles = read(out / "profiles.json")
    pair = rows(out / "pair_verdicts.csv")
    metrics = rows(out / "plc_runtime_metrics.csv")
    cfg = read(DATA / "openplc/criteria.json")
    require({c for g in cfg["tiers"].values() for c in g} == profiles.keys(), "OpenPLC scope")
    require(Counter(r["case_id"] for r in pair) == {k:3 for k in profiles}, "Pair coverage")
    require(len(pair) == len(metrics) == summary["pairs"] == 51, "PLC runs")
    require(sum(int(r["scans"]) for r in metrics) == summary["scans"] == 730992, "Scan count")
    require(sum(int(r["overruns"]) for r in metrics) == summary["overruns"] == 40, "Skipped periods")
    require(all(r["semantic_match"] == r["strict_match"] == "True" for r in pair), "Control mismatch")
    require(sum(int(r["P_ticks"]) for r in pair) == summary["ticks"] == 717207, "Logical ticks")
    require(len(rows(out / "static-rejections.csv")) == 4, "Common rejections")
    require(len(read(out / "migration_manifest.json")["packages"]) == 12, "PLC packages")
    require(len(rows(out / "ppr-details.csv")) == 22, "PPR changes")
    require(read(out / "checks/replication.json")["native_skip_counter"] == 5, "Timing replication")
    for n in range(14,26):
        svg, = (RESULTS / 'figures').glob(f"图2-{n}-*.svg")
        require(ElementTree.parse(svg).getroot().tag.endswith('svg'), svg.name)
    print("PASS chapter 2: 12 figures, both execution backends and the separate timing replication.")


if __name__ == "__main__":
    verify()
