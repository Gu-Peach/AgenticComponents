"""Read-only checks of the archived examples quoted in the prototype chapter."""

import csv
import json
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

APPS = Path(__file__).resolve().parents[2]
BASE = APPS / "docs/development-plans/evidence/017"


def read(path):
    return json.loads(path.read_bytes())


def verify_archive(archive):
    def load(scene, name):
        return json.loads(archive.read(f"{scene}/{name}.json"))

    runs = {}
    for scene, count, ticks in [("S01", 36, 44874), ("S08", 4, 9258), ("W01", 1, 1685)]:
        run = load(scene, "acceptance")
        audit = load(scene, "audit")
        result = load(scene, "result")
        compiled = result["compiled"]
        source = archive.read(f"{scene}/process.py")
        assert result["status"] == "ready" and run["status"] == "succeeded" and run["verified"]
        assert audit["status"] == "passed" and audit["delivered"] == count
        assert audit["runId"] == run["runId"] and run["ticks"] == ticks
        assert sha256(source).hexdigest() == compiled["hash"] == run["sourceHash"] == audit["sourceHash"]
        assert compiled["pointsHash"] == run["candidate"] == load(scene, "points")["candidate_sha256"]
        assert compiled["goalHash"] == run["goalHash"] and not run["resources"]
        runs[scene] = run

    one = runs["S01"]
    assert len(load("S01", "stage1/steps")["steps"]) == 6
    assert load("S01", "observation/id-map")["entities"]["C2"] == "C3"
    bindings = load("S01", "points")["bindings"]
    assert bindings["support"] == "C2" and round(bindings["offset_m"], 4) == 1.0005
    assert one["overlap"] == 31263
    receipts = one["proof"]["world/state"]["receipts"]
    for kind, count in [("material_delivered", 36), ("carrier_departed", 3)]:
        ids = [r["subjectId"] for r in receipts if r["kind"] == kind and r["runId"] == one["runId"]]
        assert len(ids) == len(set(ids)) == count
    overlay = read(BASE / "s01-overlay.json")
    unique = {tuple(round(x, 5) for x in p["xyz"]) for p in overlay["actual"]}
    assert (overlay["logicalPoints"], len(unique), overlay["segments"]) == (23, 20, 17)
    print("S01: 36 deliveries, 3 pallets, 23 logical points at 20 positions")

    eight = runs["S08"]
    assert eight["runId"] == "177dc133-ae04-49a8-8592-8c3e0c2d2b30"
    calls = load("S08", "call-map")
    log = [json.loads(line) for line in archive.read("S08/runtime.jsonl").splitlines()]
    intervals = [(3, 432), (434, 764), (766, 1548), (1550, 1880), (1882, 2313)]
    for i, (start, end) in enumerate(intervals, 1):
        rows = [r for r in log if r.get("requestId") == str(i)]
        assert all(r["runId"] == eight["runId"] and r["programHash"] == eight["sourceHash"] for r in rows)
        assert [r["type"] for r in rows] == ["submit", "accepted", "succeeded"]
        assert [r["tick"] for r in rows] == [start, start, end]
        call = calls[rows[0]["node"]]
        assert call["line"] == i + 5 and call["step"] == f"s{i:02d}"
    points = {r["id"]: tuple(round(x, 3) for x in r["position_m"]) for r in load("S08", "points")["points"]}
    assert points["p2"] == points["p3"] == (-0.48, 0.7, 0)
    assert points["p4"] == points["p5"] == (0.48, 0.7, 0)
    assert points["p6"] == (0.303, 0.810, 0.098)
    work = eight["proof"]["indexing/state"]
    assert [(r["tick"], r["measuredAngleDeg"]) for r in work["rotations"][:2]] == [(764, 180), (1880, 0)]
    assert work["operations"][0]["material"] == "M01" and work["delivered"][0]["tick"] == 2313
    tree = next(r for r in read(BASE / "st-coverage.json") if r["scene"] == "S08")
    assert (tree["nodes"], tree["calls"], tree["states"]) == (7, 20, 25)
    fault = next(r for r in read(BASE / "generated-feedback.json")["rows"]
                 if r["id"] == "S08" and r["variant"] == "no-acceptance")
    assert fault["status"] == "failed" and not fault["successorRequests"] and not fault["delivered"]
    print("S08: five linked requests for M01, separate ST and feedback checks")

    six = load("S06", "result")
    assert six["status"] == "blocked" and not six.get("program")
    error = load("S06", "points")["error"]
    assert (error["device"], error["material"], error["reference"]) == ("L1", "M04", "STORE.slot4")
    assert round(error["required_m"] - error["available_m"], 3) == 0.090
    print("S06: blocked before generation, 90 mm deficit")
    transfer = runs["W01"]
    assert [transfer[k] for k in ("arrived", "held", "released")] == [112, 478, 1296]
    print("W01: observed arrival, grasp and release")


def verify_welding_control():
    path = APPS.parent / "test/test1/results/openplc/pair_verdicts.csv"
    with path.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    for case in ("S08-D4", "S08-D4-off"):
        selected = [r for r in rows if r["case_id"] == case]
        assert len(selected) == 3
        for record in selected:
            for side in ("N_", "P_"):
                if case == "S08-D4":
                    assert record[side + "diagnosis"] == "release-guard"
                    assert record[side + "first_tick"] == "1097"
                else:
                    assert record[side + "first_bad"] == "1529" and record[side + "bad_units"] == "4"
    print("S08-D4: release guard and negative control, three paired repeats each")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O to enable assertions")
    with ZipFile(BASE / "dashscope-evidence.zip") as evidence:
        verify_archive(evidence)
    verify_welding_control()
