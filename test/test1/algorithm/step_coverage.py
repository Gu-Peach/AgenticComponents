"""Step coverage in the 18 source programs and actual submissions per original order."""
from __future__ import annotations

import argparse
import ast
from collections import Counter, defaultdict
import csv
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path
from zipfile import ZipFile

LAB = Path(__file__).resolve().parents[1]
SCENES = LAB / "dataset/scenes"
WB = LAB / "results/workbench"
OUT = LAB / "results/step_coverage.csv"
CONTROLS = ("seq", "repeat", "par")
# These six groups describe the invoked behaviours, not additional DSL operators.
GROUPS = {
    "transfer": {"transport_to_position", "transport_to_exit", "stop_conveying",
                 "transport_group", "accept_material", "release_material"},
    "grasp": {"pick_and_place", "pick_and_handoff", "place_held_material", "grip", "release"},
    "position": {"move_to_pose", "move_to_location", "move_to_position", "lift_to_level"},
    "index": {"rotate_to_station"},
    "process": {"process_material", "machine_material"},
    "human": {"carry_material"},
}
FIELDS = ("scene", *CONTROLS, *GROUPS, "requests")


def source_flags(sid, frozen, calls):
    path = SCENES / sid / "process.py"
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != frozen["sources"]["process.py"]:
        raise ValueError(f"{sid}: program differs from the frozen source")
    tree = ast.parse(raw, filename=str(path))
    counts = Counter()
    actions = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            continue
        name = node.func.id
        if name in frozen["controls"]:
            counts[name] += 1
        if name == "invoke":
            actions.add((node.args[1].id, ast.literal_eval(node.args[2])))
    if counts != Counter(frozen["controls"]) or counts["invoke"] != calls:
        raise ValueError(f"{sid}: source node counts differ from the published inventory")
    if set(counts) - {*CONTROLS, "invoke"}:
        raise ValueError(f"{sid}: the table does not cover all control operators")
    if {f"{device}.{name}" for device, name in actions} != set(frozen["actions"]):
        raise ValueError(f"{sid}: source calls differ from the published inventory")
    names = {name for _, name in actions}
    for name in names:
        if sum(name in group for group in GROUPS.values()) != 1:
            raise ValueError(f"{sid}: expected one category for {name}")
    return {**{op: int(counts[op] > 0) for op in CONTROLS},
            **{label: int(bool(group & names)) for label, group in GROUPS.items()}}


def submissions(archive, runs, trial):
    sid = trial["scene"]
    trace_id = trial["trace_id"]
    repeats = runs[trace_id]
    if sorted(r["repeat"] for r in repeats) != ["1", "2", "3"]:
        raise ValueError(f"{trace_id}: missing or duplicate repeats")
    # Each trial ends at the actual terminal frame, including the S06 controlled stop.
    for run in repeats:
        raw = archive.read(run["path"])
        if sha256(raw).hexdigest() != run["sha256"]:
            raise ValueError(f"{trace_id}: trace digest mismatch")
        data = json.loads(gzip.decompress(raw))
        if (data["scene"], data["variant"], data["method"]) != (sid, "O", "M"):
            raise ValueError(f"{trace_id}: unexpected scene, variant or method")
        actual = sum(event[1] == "submit" for event in data["events"])
        if actual != int(trial["requests"]):
            raise ValueError(f"{trace_id}: submission count differs in repeat {run['repeat']}")
    return int(trial["requests"])


def coverage_rows():
    with (WB / "scenes.csv").open(encoding="utf-8-sig", newline="") as stream:
        trials = sorted((r for r in csv.DictReader(stream) if r["method"] == "M"),
                        key=lambda r: r["scene"])
    if [r["scene"] for r in trials] != [f"S{i:02d}" for i in range(1, 19)]:
        raise ValueError("Expected one original order per scene")
    runs = defaultdict(list)
    with (WB / "runs.csv").open(encoding="utf-8-sig", newline="") as stream:
        for run in csv.DictReader(stream):
            if run["method"] == "M" and run["case"].endswith("-O"):
                runs[f"{run['batch']}:{run['case'][:-2]}:O:M"].append(run)
    rows = []
    with ZipFile(WB / "evidence.zip") as archive:
        raw = (WB / "e1-inventory.json").read_bytes()
        if sha256(raw).hexdigest() != json.loads(archive.read("freeze.json"))["inventory"]:
            raise ValueError("Original inventory digest mismatch")
        inventory = json.loads(raw)["scenes"]
        for trial in trials:
            sid = trial["scene"]
            flags = source_flags(sid, inventory[sid], int(trial["calls"]))
            rows.append({"scene": sid, **flags, "requests": submissions(archive, runs, trial)})
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check the published CSV without writing")
    args = parser.parse_args()
    rows = coverage_rows()
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    payload = buf.getvalue().encode("utf-8")
    if args.check:
        if OUT.read_bytes() != payload:
            raise SystemExit(f"{OUT.name} differs from the source programs or execution records")
    else:
        OUT.write_bytes(payload)
    print(f"{OUT.name}: {len(rows)} original orders, {sum(r['requests'] for r in rows)} "
          "submissions per round, three repeats checked.")
