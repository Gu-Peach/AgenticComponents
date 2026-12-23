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
    require(summary["main_inputs"] == summary["main_equal"] == 16, "Dynamic input scope")
    require(summary["complete_cases"] == 8 and summary["incorrect_main"] == 0, "Nominal tasks or incorrect effects")
    off = [r for r in pair if r["case_id"] == "S08-D4-off"]
    require(len(off) == 3 and all(r[b+"_bad_units"] == "4" and r[b+"_complete"] == "False"
                                 for r in off for b in ("N", "P")), "Missing negative control")
    require(read(out / "checks/replication.json")["native_skip_counter"] == 5, "Timing replication")
    # Each of the three panels of the scene overview is a separate SVG.
    for n in ("14a", "14b", "14c", "15", "16", "17", "18"):
        svg, = (RESULTS / "figures").glob(f"图2-{n}-*.svg")
        require(ElementTree.parse(svg).getroot().tag.endswith("svg"), svg.name)
    call(".", "chapter_table.py", "--check")
    call(".", "chapter_figures.py", "--check")
    verify_chapter()
    print("PASS chapter 2: compilation and delivery, OpenPLC, six methods, three ablations.")


def verify_chapter():
    # The grouping uses registered instances before order expansion.
    registry = [read(f) for f in sorted((DATA / "scenes").glob("S??/scene.json"))]
    counts = sorted(len(s["devices"]) for s in registry)
    require(len(counts) == 18 and sum(counts) == 291, "Scene population")
    gaps = sorted(((b-a, a, b) for a,b in zip(counts, counts[1:])), reverse=True)
    require(gaps[:2] == [(14,25,39),(6,10,16)], "Complexity boundaries")
    require([sum(lo<=n<=hi for n in counts) for lo,hi in [(5,10),(16,25),(39,41)]] == [9,7,2],
            "Scene groups")
    study = read(RESULTS / "workbench/summary.json")
    require(study["compiled"] == 18, "Compilation")
    nominal = [r for r in study["primary"] if r["case"] in ("O","V1","V2","V3")]
    for method in study["totals"]:
        group = [r for r in nominal if r["method"] == method]
        require(len(group) == 24 and sum(r["complete"] for r in group) == 22, method)
        require({(r["scene"],r["case"]) for r in group if r["expected_stop"]}
                == {("S06","O"),("S06","V1")}, method)
    # A physically completed delivery and a correctly attributed feedback event are distinct.
    for method, completed, wrong in [("M",3,0), ("M-A2",5,5)]:
        group = [r for r in study["primary"] if r["method"]==method and r["case"]=="F1"]
        require(len(group)==6 and sum(r["complete"] for r in group)==completed
                and sum(r["false_match"] for r in group)==wrong, "F1 "+method)
    for method in ("B1","B2","B1+","B2+","M0","M"):
        group = [r for r in study["primary"] if r["method"]==method and r["case"]=="F2"]
        require(len(group)==6 and {r["scene"] for r in group if r["verdict"]=="stop-confirmed"}
                == {"S01","S08","S14"}, "F2 "+method)
        require(not any(study["evidence"][r["trace_id"]]["stop"]["submissions_after_fault"]
                        for r in group), "Subsequent submissions: "+method)


if __name__ == "__main__":
    verify()
