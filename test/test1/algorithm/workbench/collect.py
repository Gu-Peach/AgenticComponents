"""Join only the measured populations used in Chapter 2.

Each repetition points to the unchanged source trace. Never replace a missing record by
another batch or an earlier revision.
"""

from __future__ import annotations

import csv
from collections import defaultdict

from analysis_tables import GROUPS, LABELS, UNITS, compare, inventory_summary, summarize
from common import FOCUS, IDS, WORK, canonical, digest, load, write
from evaluate import control_projection, evaluate, read_trial
from run import SCOPE, FULL

BATCHES = ("confirmed", "all18", "completeM")
METHODS = ("B1", "B2", "B1+", "B2+", "M0", "M")

RUNS = WORK / "runs"


def short_id(k):
    return ":".join(k)


def csv_table(path, values):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(values[0].keys()))
        writer.writeheader()
        for row in values:
            writer.writerow(
                {k: canonical(q) if isinstance(q, (dict, list)) else q for k, q in row.items()}
            )


def read_batches(batches):
    for batch in batches:
        folder = RUNS / batch
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.receipt.json")):
            case, method, rep = path.name.split(".")[:3]
            scene, variant = case.split("-")
            stem = path.name.removesuffix(".receipt.json")
            yield (batch, scene, variant, method), int(rep), folder / (stem + ".json.gz"), load(path)


def trial_groups(batches):
    groups = defaultdict(dict)
    for key, rep, file, info in read_batches(batches):
        if rep in groups[key]:
            raise ValueError("Duplicate repetition " + str(key))
        groups[key][rep] = (file, info)
    return groups


def summarize_group(key, records, strict=True):
    batch, scene, variant, method = key
    p, meta = records[min(records)]
    data = read_trial(p)
    static = data["status"] == "rejected"
    if (
        data["variant"] != variant
        or data["method"] != method
        or data["scene"] != scene
    ):
        raise ValueError("Report identity differs " + str(key))
    if strict:
        if set(records) != ({1} if static else {1, 2, 3}):
            raise ValueError("Missing repetitions " + str(key))
        if data.get("closeError") or data["stage"] in ("connect", "integrity", "assembly", "runtime"):
            raise ValueError("Controller infrastructure error " + str(key) + str(data.get("error")))
    for file, item in records.values():
        if digest(file) != item["sha256"]:
            raise ValueError("Raw report changed " + str(file))
    identical = len({m["sha256"] for f, m in records.values()}) == 1
    assessed = evaluate(data, scope="main")
    first = assessed["summary"]
    attempts = len(records) if not static else 0
    first.update(
        batch=batch,
        label=scene,
        sha256=meta["sha256"],
        attempts=attempts,
        replays=attempts if data["stage"] == "finished" else 0,
        identical=identical if attempts == 3 else None,
        process_hash=data.get("frameHash"),
        guards=len(data.get("control", {}).get("guards", [])),
        activations=len(data.get("activations", [])),
        kernel=method,
        trace_id=short_id(key),
        input_digest=meta["input"],
        error=data.get("error", ""),
    )
    # Distinguish a controller's own fault from a secondary stop timeout.
    if not identical:
        assessed["differences"] = []
        for rep, (file, _) in records.items():
            other = read_trial(file)
            issue = next(
                (k for k in sorted(set(data) | set(other)) if data.get(k) != other.get(k)), None
            )
            if issue:
                a, b = data.get("events", []), other.get("events", [])
                index = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
                assessed["differences"].append(
                    dict(
                        rep=rep,
                        field=issue,
                        at=index,
                        first=a[max(0, index - 1) : index + 2],
                        other=b[max(0, index - 1) : index + 2],
                        verdict=evaluate(other, scope="main")["summary"],
                    )
                )
    checked = assessed["assessment"]
    if data.get("world") is not None:
        world = data["world"]
        control = data.get("control", {})
        rejected = next((g for g in control.get("guards", []) if not g["passed"]), None)
        records = world.get("records", [])
        sample = {
            "inhibitor": rejected,
            "identity": control.get("mismatches", []),
            "fixture": world.get("tableMaterial"),
            "retained": world.get("retained"),
            "pockets": world.get("inventory", {}).get("occupancy"),
            "mounts": world.get("mounts"),
            "machined": (
                len(world.get("machining", {}).get("operations", [])) if "machining" in world else None
            ),
            "operations": len(world.get("operations", [])) if "operations" in world else None,
            "departures": [
                [x["subjectId"], x["tick"]]
                for x in world.get("receipts", [])
                if x.get("kind") == "carrier_departed"
            ],
            "occupancy": world.get("occupied"),
            "orientation": data.get("orientation"),
            "overlap": data.get("overlap") if data.get("scene") == "S01" else world.get("overlapTicks"),
            "drivers": data.get("drivers", []),
            "leases": len(data.get("resources", {})),
            "physical": data.get("stepper", {}).get("status"),
            "states": [[t, q] for t, k, q in data.get("events", []) if k == "state"],
            "scene_failure": data.get("firstFault"),
        }
        assessed["boundary"] = {k: v for k, v in sample.items() if v is not None and v != [] and v != {}}
    first["failing_checks"] = [k for k, v in checked["checks"].items() if not v]
    first["missing_units"] = sum(not x["ok"] for x in checked["units"].values())
    first["mismatch_count"] = len(data.get("control", {}).get("mismatches", []))
    first["hold"] = bool(assessed.get("stop", {}).get("retained_for_attention"))
    first["termination"] = data.get("stepper", {}).get("status", "")
    if variant in ("O", "V1") and not static:
        first["projection"] = control_projection(data)
    else:
        first["projection"] = None
    return assessed


def aggregate(strict=True):
    groups = trial_groups(BATCHES)
    ledger = {}
    witnesses = {}

    def take(key):
        if key not in groups:
            if strict:
                raise ValueError("Trial missing " + str(key))
            return None
        value = summarize_group(key, groups[key], strict)
        uid = value["summary"]["trace_id"]
        ledger[uid] = value
        witnesses[uid] = groups[key][min(groups[key])][0]
        return value["summary"]

    cases = []
    for sid in FOCUS:
        for v in FULL:
            for method in GROUPS:
                if v not in SCOPE[method]:
                    continue
                key = ("confirmed", sid, v, method)
                result = take(key)
                if result:
                    cases.append(result)
    if strict:
        if len(cases) != 456 or sum(q["method"] in METHODS for q in cases) != 360:
            raise ValueError("Matrix incomplete")
        if len([k for k in groups if k[0] == "confirmed"]) != 456:
            raise ValueError("Incorrect matrix scope")
        if any(x["verdict"] in ("not-triggered", "unresolved") for x in cases):
            print("Review untriggered inputs or unresolved physical outcomes before interpretation")
    summarized = summarize(cases)
    comparable = compare(cases)
    group_map = {(x["scene"], x["method"], x["case"]): x for x in cases}
    inv = load(WORK / "inventory.json")
    inventory = inventory_summary(inv)
    full = []
    for sid in IDS:
        i = inv["scenes"][sid]
        for method in ("M0", "M"):
            if sid in FOCUS:
                sample = group_map.get((sid, method, "O"))
            else:
                sample = take(("all18" if method == "M0" else "completeM", sid, "O", method))
            if not sample:
                continue
            raw = read_trial(witnesses[sample["trace_id"]])
            full.append(
                dict(
                    scene=sid,
                    name=LABELS[sid],
                    method=method,
                    unit=UNITS[sid],
                    required=sample["required"],
                    delivered=sample["out"],
                    ticks=sample["ticks"],
                    complete=sample["complete"],
                    stop=sample["expected_stop"],
                    consistent=sample["identical"],
                    calls=i["controls"]["invoke"],
                    requests=sample["submitted"],
                    profile=i["profile"],
                    structured=i["conditions"].get("structured", 0),
                    opaque=i["conditions"].get("opaque", 0),
                    guard_calls=sample["guards"],
                    terminal=sample["terminal"],
                    observation=raw["observationKey"],
                    trace_id=sample["trace_id"],
                    blockers=len(i["blockers"]),
                    active=i["active"],
                    others=i["passive"],
                )
            )
    if strict and (len(full) != 36 or len(ledger) != len(groups)):
        raise ValueError("Whole-scene reference incomplete or unexpected trial")
    frozen = load(WORK / "freeze.json")
    scenarios = load(WORK / "cases/cards.json")
    compile_ok = sum(v["41"] == v["73"] == v["published"] for v in frozen["builds"].values())
    return dict(
        scenes=full,
        totals=summarized,
        inventory=inventory,
        design=scenarios,
        compiled=compile_ok,
        primary=cases,
        relations=comparable,
        groups=list(GROUPS),
        evidence=ledger,
    )


def export_tables(folder, study):
    folder.mkdir(exist_ok=True, parents=True)
    write(folder / "summary.json", study, pretty=False)
    csv_table(folder / "scenes.csv", study["scenes"])
    csv_table(folder / "matrix.csv", study["primary"])
    write(folder / "e1-inventory.json", load(WORK / "inventory.json"))
