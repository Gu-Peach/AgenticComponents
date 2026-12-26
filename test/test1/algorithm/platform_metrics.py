"""Recompute per-run action and timing metrics for the two recorded control backends.

N is the workbench reference. P drives a separate simulator from OpenPLC.
The two traces share a simulation clock, not a wall clock. Duration in
record.json includes the whole cold run, including startup and logging.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

LAB = Path(__file__).resolve().parents[1]
SOURCE = LAB / "results/openplc"
OUT = LAB / "results/platform_metrics.csv"
HZ = 60


def action_metrics(native, plc):
    """Use original submission order, including within-tick parallel calls.

    Missing or extra actions cost one mismatch per unpaired position. An
    argument match requires the corresponding action to match. A time delta
    is meaningful only for a complete one-to-one sequence. Empty denominators
    produce blank cells, including when neither endpoint issued any command.
    """
    size = max(len(native), len(plc))
    sequence = arguments = ticks = 0
    keys = ("activation", "device", "behavior", "subject_id")
    for ref, test in zip(native, plc):
        if all(ref[k] == test[k] for k in keys):
            sequence += 1
            if ref["args"] == test["args"] and ref.get("payload") == test.get("payload"):
                arguments += 1
            ticks += abs(test["tick"] - ref["tick"])
    return dict(
        positions=size, sequence_matches=sequence, argument_matches=arguments,
        sequence_pct=f"{100 * sequence / size:.6f}" if size else "",
        arguments_pct=f"{100 * arguments / size:.6f}" if size else "",
        mean_abs_delta_ms=f"{1000 * ticks / (HZ * size):.6f}" if size and sequence == size else "",
    )


def trace(backend):
    actions = defaultdict(list)
    origins = set()
    with (SOURCE / f"trace_events_{backend}.jsonl").open(encoding="utf-8-sig") as stream:
        for line in stream:
            event = json.loads(line)
            key = event["case_id"], event["rep"]
            if event["backend"] != backend:
                raise ValueError(f"Unexpected backend in {backend} trace: {key}")
            if event["event"] == "state" and event["tick"] == 0 and event["status"] == "running":
                if key in origins:
                    raise ValueError(f"Repeated start of {backend} run: {key}")
                origins.add(key)
                actions[key] = []
            if event["event"] == "submit":
                if key not in origins or not isinstance(event.get("args"), dict):
                    raise ValueError(f"Missing origin or argument data: {backend} {key}")
                actions[key].append(event)
    return actions


def elapsed(archive, pair, backend):
    name = f"formal/{pair['case_id']}/{backend}{pair['rep']}/record.json"
    rec = json.loads(archive.read(name))
    if (not rec["complete"] or rec["backend"] != backend or rec["key"] != pair["case_id"]
            or rec["replicate"] != int(pair["rep"]) or rec["bundle"] != pair["bundle_sha256"]
            or rec["id"] != pair[backend + "_run_id"] or rec["duration_s"] <= 0):
        raise ValueError(f"Unmatched timing record: {name}")
    return f"{rec['duration_s']:.9f}"


def rows():
    # Read only the frozen main batch. Separate timing replays lack a paired N run.
    digests = {name: sha for sha, name in (line.split(maxsplit=1) for line in
               (SOURCE / "checksums.sha256").read_text(encoding="utf-8-sig").splitlines() if line)}
    for name in ("trace_events_N.jsonl", "trace_events_P.jsonl", "pair_verdicts.csv", "evidence.zip"):
        if hashlib.sha256((SOURCE / name).read_bytes()).hexdigest() != digests[name]:
            raise ValueError(f"Unexpected source digest for {name}")
    criteria = json.loads((LAB / "dataset/openplc/criteria.json").read_text(encoding="utf-8"))
    settings = criteria["settings"]
    if f"frame step 1/{HZ} second" not in settings["timing"]:
        raise ValueError("Review the simulation clock")
    expected = {(case, rep) for tier in criteria["tiers"].values() for case in tier
                for rep in range(1, settings["replicates"] + 1)}
    with (SOURCE / "pair_verdicts.csv").open(encoding="utf-8-sig", newline="") as stream:
        pairs = list(csv.DictReader(stream))
    events = {b: trace(b) for b in ("N", "P")}
    keys = [(row["case_id"], int(row["rep"])) for row in pairs]
    if len(keys) != len(expected) or set(keys) != expected or any(set(t) != expected for t in events.values()):
        raise ValueError("Incomplete or repeated trial set")
    with ZipFile(SOURCE / "evidence.zip") as archive:
        for key, pair in zip(keys, pairs):
            if pair["evaluable"] != "True":
                raise ValueError(f"Unscorable pair: {key}")
            row = dict(case_id=key[0], rep=key[1], cohort=pair["cohort"])
            for b in ("N", "P"):
                commands = events[b][key]
                ticks = int(pair[b + "_ticks"])
                times = [r["tick"] for r in commands]
                if (len(commands) != int(pair[b + "_submitted"])
                        or len({r["request"] for r in commands}) != len(commands)
                        or times != sorted(times) or any(t < 0 or t > ticks for t in times)):
                    raise ValueError(f"Invalid submission trace: {b} {key}")
                row[b + "_actions"] = len(commands)
                row[b + "_ticks"] = ticks
                row[b + "_sim_s"] = f"{ticks / HZ:.6f}"
                row[b + "_last_submit_s"] = f"{times[-1] / HZ:.6f}" if times else ""
                row[b + "_wall_s"] = elapsed(archive, pair, b)
                for field in ("out", "required", "complete", "verdict", "bad_units"):
                    row[b + "_" + field] = pair[b + "_" + field]
            row.update(action_metrics(events["N"][key], events["P"][key]))
            yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare the CSV without modifying it")
    args = parser.parse_args()
    results = list(rows())
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(results[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(results)
    if args.check:
        if OUT.read_text(encoding="utf-8-sig") != stream.getvalue():
            raise ValueError(f"Metrics have changed: {OUT}")
    else:
        OUT.write_bytes(stream.getvalue().encode("utf-8"))
    print(f"{OUT.name}: {len(results)} paired runs, {sum(r['positions'] for r in results)} positions")


if __name__ == "__main__":
    main()
