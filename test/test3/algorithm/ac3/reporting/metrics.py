"""All aggregate tables derive from attempt records. A blocked plan is never a delivery."""

from __future__ import annotations
from collections import Counter, defaultdict
import csv
import io
import json
import math
import random
from statistics import mean, median

from ac3.core import read, write, sha, require, lines
from ac3.datasets.inputs import source, POSITIVES
from ac3.experiments.portfolio import cases, rel, body
from ac3.experiments.paired import load_rows
from ac3.experiments.repair import REPAIR_GROUPS
from ac3.robustness.conditions import intended

GROUPS = ["B0", "B1", "B2", "B3", "M", "A1", "A2"]


def jsonl(file):
    return [json.loads(s) for s in file.read_text(encoding="utf-8").splitlines() if s.strip()]


def table(dest, rows):
    rows = list(rows)
    require(bool(rows), "No records for " + str(dest))
    s = io.StringIO()
    w = csv.DictWriter(s, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
    w.writeheader()
    for row in rows:
        w.writerow(
            {
                k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict, tuple)) else v)
                for k, v in row.items()
            }
        )
    write(dest, b"\xef\xbb\xbf" + s.getvalue().encode("utf8"))


def pairs(values):
    """One delta per parent scene, even when individual attempts are stochastic."""
    if not values:
        return {}
    rng = random.Random(1215)
    spread = sorted(mean(rng.choices(values, k=len(values))) for _ in range(3000))
    return dict(
        n=len(values),
        win=sum(x > 0 for x in values),
        tie=values.count(0),
        loss=sum(x < 0 for x in values),
        delta_pp=round(100 * mean(values), 2),
        lo_pp=round(100 * spread[75], 2),
        hi_pp=round(100 * spread[2924], 2),
    )


def compare_groups(rows, primary, secondary, key, cluster="case"):
    by = defaultdict(lambda: defaultdict(list))
    for r in rows:
        by[r[cluster].split("-")[0]][r["method"]].append(int(r[key]))
    diff = [mean(d[primary]) - mean(d[secondary]) for d in by.values() if d[primary] and d[secondary]]
    return dict(first=primary, second=secondary, metric=key, **pairs(diff))


def method(rows):
    positives = [r for r in rows if r["initial_status"] != "blocked"]
    return dict(
        n=len(positives),
        blocked=len(rows) - len(positives),
        first=sum(r["passed"] for r in positives),
        final=sum(r["final_pass"] for r in positives),
        compiled=sum(r.get("compiled", False) for r in positives),
        assembled=sum(r.get("assembled", False) for r in positives),
        failed_output=sum(r["initial_status"] == "invalid_output" for r in positives),
        robust=sum(r["robust"] for r in positives),
        stressed=sum(r["has_stress"] and r["final_pass"] for r in positives),
        stressed_ok=sum(r["has_stress"] and r["robust"] for r in positives),
        coverage=len({r["case"] for r in positives if r["final_pass"]}),
        requests=sum(r.get("calls", 0) for r in positives),
        tokens=sum(r.get("tokens", 0) for r in positives),
        rounds=sum(r["rounds"] for r in positives),
        median_gen_s=(
            round(median([r.get("generation_seconds", 0) for r in positives]), 3) if positives else None
        ),
    )


def repairs(root):
    rows = []
    for kind in ("controlled", "natural"):
        for item in load_rows(root, kind):
            group = root / "paired" / item["id"]
            initial = read(group / "first/assessment.json")
            diag = read(group / "first/diagnosis.json")
            signals = [e["code"] for e in diag["issues"]]
            label = item.get("label", {}).get("category")
            for m in REPAIR_GROUPS:
                r = read(group / m / "repair.json")
                require(r["input"] == item["input"] and not initial["complete"], "Unpaired repair")
                target = group / m / ("r" + str(r["rounds"]))
                last = read(target / "assessment.json")
                before = initial.get("checks", {})
                after = last.get("checks", {})
                lost = [k for k, v in before.items() if v and after.get(k) is False]
                lost_units = [
                    k
                    for k, v in initial.get("units", {}).items()
                    if v["ok"] and not last.get("units", {}).get(k, {}).get("ok")
                ]
                rows.append(
                    dict(
                        case=r["case"],
                        kind=kind,
                        id=item["id"],
                        method=m,
                        source=r["input"],
                        label=label,
                        diagnostic=signals,
                        localized=label in signals if label else None,
                        passed=r["passed"],
                        rounds=r["rounds"],
                        final=r["final"],
                        terminal=last["status"],
                        calls=sum(
                            len(list((p / "model").glob("attempt-*.json")))
                            for p in (group / m).glob("r[12]")
                        ),
                        tokens=sum(
                            step["action"].get("request", {}).get("usage", {}).get("total_tokens", 0)
                            for step in r["history"]
                        ),
                        seconds=round(r["seconds"], 3),
                        edits=[
                            step["action"].get("edit", step["action"]["type"]) for step in r["history"]
                        ],
                        changed_lines=sum(step["lines"] for step in r["history"]),
                        lost_checks=lost,
                        lost_units=lost_units,
                        regression=bool(lost or lost_units) if before and after else None,
                    )
                )
    return rows


def summarize_repairs(rows, kind, m):
    v = [r for r in rows if r["kind"] == kind and r["method"] == m]
    return dict(
        kind=kind,
        method=m,
        n=len(v),
        passed=sum(r["passed"] for r in v),
        one_round=sum(r["passed"] and r["rounds"] == 1 for r in v),
        mean_rounds=round(mean(r["rounds"] for r in v), 2),
        calls=sum(r["calls"] for r in v),
        tokens=sum(r["tokens"] for r in v),
        regressions=sum(r["regression"] is True for r in v),
        comparable=sum(r["regression"] is not None for r in v),
        median_lines=median(r["changed_lines"] for r in v),
        local=sum(
            r["passed"] and all(a not in ("regenerate", "resample") for a in r["edits"]) for r in v
        ),
    )


def read_stress(root):
    rows = []
    for f in sorted(root.glob("frozen/*/*/freeze.json")):
        rec = read(f)
        for cond in intended(source(rec["case"]).inputs):
            result = read(f.parent / (cond["id"] + ".score.json"))
            require(result["program"] == rec["hashes"]["process"], "Stress submission mismatch")
            result["origin"] = rec["first_origin"].replace("\\", "/")
            rows.append(result)
    return rows


def aggregates(root, tables):
    rows = list(cases(root))
    conditions = read_stress(root)
    by = defaultdict(list)
    for r in conditions:
        by[(r["case"], r["program"])].append(r)
    for r in rows:
        tests = by.get((r["case"], r["final"]), [])
        if r["final_pass"]:
            require(tests, "A validated submission is missing its frozen tests")
        r["has_stress"] = any(t["condition"] != "nominal" and t["eligible"] for t in tests)
        r["tested"] = len(tests)
        r["robust"] = bool(tests) and all(q["passed"] for q in tests if q["eligible"])
        r["failed_conditions"] = [q["condition"] for q in tests if q["passed"] is False]
        if r["final_pass"]:
            parent = root / r["final_dir"]
            require(sha(parent / "process.py") == r["final"], "Changed final program")
        if r["series"] == "supplement":
            p = root / r["initial_dir"] / "assessment.json"
            if p.exists():
                audit = read(p)
                r["compiled"] = audit["compiled"]
                r["assembled"] = audit["assembled"]
        if r["initial_status"] != "blocked":
            r["frozen_nominal_ticks"] = next(
                (t["ticks"] for t in tests if t["condition"] == "nominal"), None
            )
    table(tables / "generation.csv", rows)
    table(tables / "conditions.csv", conditions)

    def group(series, method_):
        return [r for r in rows if r["series"] == series and r["method"] == method_]

    summary = []
    for series, names in [("primary", GROUPS), ("transfer", ["B0", "M"]), ("supplement", ["B1e", "H"])]:
        for m in names:
            items = group(series, m)
            result = method(items)
            if series == "supplement":
                for key in ("tokens", "requests", "median_gen_s"):
                    result[key] = None
            summary.append(dict(series=series, method=m, **result))
    table(tables / "methods.csv", summary)
    primary = [r for r in rows if r["series"] == "primary" and r["initial_status"] != "blocked"]
    scenes = []
    for s in POSITIVES:
        sol = [r for r in primary if r["case"] == s and r["method"] == "M"]
        scenes.append(
            dict(
                case=s,
                **method(sol),
                stages=Counter(r["stage"] for r in sol),
                decisions=[str(r["terminal"]) for r in sol],
            )
        )
    table(tables / "scenes.csv", scenes)
    repair = repairs(root)
    table(tables / "repairs.csv", repair)
    rsum = [summarize_repairs(repair, k, m) for k in ("controlled", "natural") for m in REPAIR_GROUPS]
    table(tables / "repair-methods.csv", rsum)
    paired = [
        dict(group="generation", **compare_groups(primary, "M", m, key))
        for key in ("passed", "final_pass", "robust")
        for m in GROUPS
        if m != "M"
    ]
    for kind in ("controlled", "natural"):
        paired.extend(
            dict(
                group=kind,
                **compare_groups([r for r in repair if r["kind"] == kind], "R3", m, "passed"),
            )
            for m in REPAIR_GROUPS
            if m != "R3"
        )
    table(tables / "paired.csv", paired)
    probes = []
    for expected in sorted({t["expected"] for t in conditions}):
        matched = [t for t in conditions if t["expected"] == expected]
        probes.append(
            dict(
                expected=expected,
                n=len(matched),
                triggered=sum(t["triggered"] for t in matched),
                passed=sum(t["passed"] is True for t in matched) if expected != "probe" else None,
                delivered=sum(t["delivered"] for t in matched),
            )
        )
    table(tables / "stress-summary.csv", probes)
    calibration = jsonl(root / "calibration.jsonl")
    table(tables / "calibration.csv", calibration)
    controls = jsonl(root / "controls.jsonl")
    table(tables / "controls.csv", controls)
    deterministic = jsonl(root / "determinism.jsonl")
    table(tables / "determinism.csv", deterministic)
    return (
        dict(
            methods=summary,
            scenes=scenes,
            repairs=rsum,
            probes=probes,
            paired=paired,
            calibration=dict(n=len(calibration), correct=sum(t["correct"] for t in calibration)),
            controls=dict(
                valid=sum(t["valid"] for t in controls),
                invalid=sum(not t["valid"] for t in controls),
                rejected={
                    k: sum(not t["valid"] and not t[k] for t in controls)
                    for k in ("terminal", "count", "ledger")
                },
                false_reject=sum(t["valid"] and not t["ledger"] for t in controls),
            ),
            determinism=dict(
                records=len(deterministic),
                same=sum(t["same"] for t in deterministic),
                compiled=sum(t["compiled"] for t in deterministic),
            ),
            programs=len(by),
            conditions=len(conditions),
            attempts=len(rows),
            natural_inputs=len(jsonl(root / "natural.jsonl")),
            h_same_as_rule=sum(r.get("same_as_rule") is True for r in group("supplement", "H")),
            h_with_model=sum(r["used_model"] for r in group("supplement", "H")),
        ),
        rows,
        conditions,
        repair,
    )
