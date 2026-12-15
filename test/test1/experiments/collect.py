"""Read-only join of physical reports, frozen inputs and independent assessments.

The revision archive uses content addressing to preserve every repetition without
saving identical traces multiple times. No retry replaces a failed original.
"""

from __future__ import annotations

import csv
import gzip
import json
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

from analysis_tables import GROUPS, PRIMARY, LABELS, UNITS, compare, impact, inventory_summary, summarize
from audit_challenges import run as audit_mutants
from common import SCENES, HERE, FOCUS, IDS, WORK, canonical, digest, load, sha, write
from evaluate import control_projection, evaluate, read_trial, reference
from run import SCOPE, FULL, VALID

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
        or data["scene"] != ("S08" if scene == "single" else scene)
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
    scope = "single" if scene == "single" else "st-sort" if scene == "S01" and method == "ST" else "main"
    assessed = evaluate(data, scope=scope)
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
                        verdict=evaluate(other, scope=scope)["summary"],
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
    if data.get("control", {}).get("scans") is not None:
        assessed["extension"] = {
            k: v
            for k, v in data["control"].items()
            if k in ("scans", "framework", "halted", "checks", "steps")
        }
    return assessed


def aggregate(strict=True, preview=False):
    batches = ["confirmed", "main", "all18", "completeM", "extra", "followup", "post"]
    groups = trial_groups(batches)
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
                if key not in groups and preview:
                    key = ("main", sid, v, method)
                result = take(key)
                if result:
                    cases.append(result)
    if strict:
        if len(cases) != 456 or sum(q["method"] in PRIMARY for q in cases) != 336:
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
    challenge_inputs = {}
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
            if method == "M0":
                evidence = sample if sid != "S06" else group_map.get((sid, "M0", "V3"))
                if evidence and evidence["complete"]:
                    challenge_inputs[sid] = (
                        read_trial(witnesses[evidence["trace_id"]]),
                        reference(sid, evidence["case"])[0],
                    )
    if strict and (len(challenge_inputs) != 18 or len(full) != 36):
        raise ValueError("Whole-scene reference incomplete")
    changes = impact(cases)
    aliases = []
    for sid in FOCUS:
        for method in GROUPS:
            a, b = (group_map.get((sid, method, v)) for v in ("O", "V1"))
            if a and b:
                aliases.append(
                    dict(
                        scene=sid,
                        method=method,
                        identical=a["projection"] == b["projection"],
                        O=a["projection"],
                        V1=b["projection"],
                    )
                )
    extra = []
    for key in sorted(groups):
        if key[0] == "extra":
            extra.append(take(key))
    if strict and len(extra) != 30:
        raise ValueError("Extension results incomplete")
    drift = take(("followup", "S16", "O", "M0"))
    comparisons = []
    for row in cases:
        key = "main", row["scene"], row["case"], row["method"]
        if key not in groups or row["batch"] != "confirmed":
            continue
        archive = groups[key]
        before = read_trial(archive[min(archive)][0])
        if strict and len(archive) != (1 if before["status"] == "rejected" else 3):
            raise ValueError("Initial batch incomplete")
        after = read_trial(witnesses[row["trace_id"]])
        matching = before.get("frameHash") == after.get("frameHash") and before.get(
            "world"
        ) == after.get("world")
        equal = (
            matching
            and before["ticks"] == after["ticks"]
            and before["status"] == after["status"]
            and before.get("steps") == after.get("steps")
        )
        comparisons.append(
            dict(
                case=row["scene"] + "-" + row["case"],
                method=row["method"],
                ticks_before=before["ticks"],
                ticks_after=after["ticks"],
                status_before=before["status"],
                status_after=after["status"],
                identical_decisions_and_world=equal,
                first_overlap=before.get("world", {}).get("overlapTicks"),
                final_overlap=after.get("world", {}).get("overlapTicks"),
            )
        )
    regression = []
    for key in sorted(groups):
        if key[0] == "post":
            x = read_trial(groups[key][1][0])
            a = group_map[(key[1], key[3], "O")]
            regression.append(
                dict(
                    scene=key[1],
                    method=key[3],
                    identical=a["projection"] == control_projection(x),
                    receipt=groups[key][1][1]["sha256"],
                )
            )
    if strict and (len(regression) != 24 or not all(x["identical"] for x in regression)):
        raise ValueError("Check O after reverting case changes")
    challenge = audit_mutants(challenge_inputs)
    if strict and not all(x["passed"] for x in challenge):
        raise ValueError("A ledger negative control survived")
    frozen = load(WORK / "freeze.json")
    repro = []
    for sid in IDS:
        m0 = next((q for q in full if q["method"] == "M0" and q["scene"] == sid), None)
        if not m0:
            continue
        released = read_trial(witnesses[m0["trace_id"]])
        source = RUNS / "survey" / (sid + "-O.M0.1.json.gz")
        if source.exists():
            initial = read_trial(source)
            repro.append(
                dict(
                    scene=sid,
                    unchanged=all(
                        initial[k] == released[k]
                        for k in ("world", "frameHash", "ticks", "leases", "status", "resources")
                    ),
                )
            )
    drift_check = {}
    if drift:
        earlier = next((q for q in full if q["method"] == "M0" and q["scene"] == "S16"), None)
        if earlier:
            a, b = (read_trial(witnesses[x["trace_id"]]) for x in (earlier, drift))
            drift_check = dict(
                files=load(WORK / "current-S16/versions.json"),
                ticks=b["ticks"],
                repeated=drift["identical"],
                same={k: a[k] == b[k] for k in ("frameHash", "world", "ticks", "arrivals")},
            )
    scenarios = load(WORK / "cases/cards.json")
    controls = load(WORK / "micro/results.json")
    opens = load(WORK / "micro/open-loop.json")
    compile_ok = sum(v["41"] == v["73"] == v["published"] for v in frozen["builds"].values())
    result = dict(
        scenes=full,
        totals=summarized,
        inventory=inventory,
        design=scenarios,
        compiled=compile_ok,
        forms=changes,
        renames=aliases,
        comparisons=comparisons,
        regression=regression,
        reproduction=repro,
        drift=drift_check,
        primary=cases,
        extra=extra,
        relations=comparable,
        micro=controls,
        open_loop=opens,
        challenges=challenge,
        groups=list(GROUPS),
        evidence=ledger,
    )
    if (RUNS / "transfer/lock.json").exists() and len(
        list((RUNS / "transfer").glob("*.receipt.json"))
    ) == 48:
        import transfer

        result["transfer"] = transfer.verify()
    else:
        result["transfer"] = []
    if strict and len(result["transfer"]) != 16:
        raise ValueError("Post-freeze transfer incomplete")
    return result


def export_tables(folder, study):
    folder.mkdir(exist_ok=True, parents=True)
    write(folder / "summary.json", study, pretty=False)
    for filename, rows in (
        ("scenes", study["scenes"]),
        ("matrix", study["primary"]),
        ("extensions", study["extra"]),
        ("pairwise", study["relations"]),
        ("changes", study["forms"]),
        ("revisions", study["comparisons"]),
        ("ledger-controls", study["challenges"]),
        ("micro", study["micro"]),
        ("recovery", study["regression"]),
        ("transfer", study["transfer"]),
    ):
        if rows:
            csv_table(folder / (filename + ".csv"), rows)
    write(folder / "e1-inventory.json", load(WORK / "inventory.json"))


if __name__ == "__main__":
    # A private draft helps inspect early failures. Only publish.py can release a complete batch.
    data = aggregate(strict=False, preview=True)
    export_tables(WORK / "draft", data)
    print("DRAFT", len(data["scenes"]), len(data["primary"]), len(data["extra"]))
    print("Audits", len(data["challenges"]), sum(y["passed"] for y in data["challenges"]))
    print(Counter(x["verdict"] for x in data["primary"]))
