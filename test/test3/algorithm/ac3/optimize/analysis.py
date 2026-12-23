"""Paired metrics. All rates use the registered denominator including unrepairable inputs."""

from collections import Counter
from statistics import mean
from ac3.core import read, write, sha, require
from ac3.datasets.inputs import POSITIVES
from ac3.datasets.transfer import TRANSFER
from ac3.reporting.metrics import table, pairs
from .common import previous, prior_json, case_file, PREVIOUS


def generation_data(root):
    results = []
    summary = []
    with previous() as z:
        for s in POSITIVES:
            rows = []
            reference = read(case_file(root, s, "rules", 1) / "result.json")
            for i in range(1, 4):
                orig = prior_json(z, f"generation/{s}/M/{i:02d}/initial.json")
                a = prior_json(z, f"generation/{s}/M/{i:02d}/assessment.json")
                after = (
                    a["complete"]
                    or prior_json(z, f"generation/{s}/M/{i:02d}/repairs/R3/repair.json")["passed"]
                )
                m = read(case_file(root, s, "constrained", i) / "result.json")
                isolated = read(case_file(root, s, "raw", i) / "result.json")
                require(
                    m["input"] == isolated["input"] == orig["input"] == reference["input"],
                    "Input identity mismatch",
                )
                require(m["call"] == isolated["call"], "Ablation used a different response")
                r = dict(
                    case=s,
                    trial=i,
                    input=orig["input"],
                    old_first=a["complete"],
                    old_final=after,
                    old_tokens=orig["tokens"],
                    raw_pass=isolated["passed"],
                    raw_status=isolated["status"],
                    raw_error=isolated.get("error"),
                    raw_key=isolated.get("key"),
                    rule_pass=reference["passed"],
                    rule_ticks=reference.get("ticks"),
                    same_tree=m.get("normalized") == reference.get("normalized"),
                    same_bytes_v1=m.get("source")
                    == prior_json(z, f"generation/{s}/B0/01/initial.json")["source"],
                    **{
                        k: m.get(k)
                        for k in (
                            "compiled",
                            "assembled",
                            "passed",
                            "blocks",
                            "actions",
                            "tokens",
                            "ticks",
                            "observed",
                            "projected",
                            "adjustments",
                            "key",
                            "source",
                            "error",
                            "status",
                            "call",
                            "model_s",
                        )
                    },
                )
                rows.append(r)
            times = [r["ticks"] for r in rows if r["passed"]]
            ticks = mean(times) if times else None
            rule = reference["ticks"]
            summary.append(
                dict(
                    case=s,
                    n=len(rows),
                    old_first=sum(r["old_first"] for r in rows),
                    old_final=sum(r["old_final"] for r in rows),
                    raw=sum(r["raw_pass"] for r in rows),
                    first=sum(r["passed"] for r in rows),
                    same=sum(r["same_tree"] for r in rows),
                    adjusted=sum(bool(r["projected"]) for r in rows),
                    unique=len({r["source"] for r in rows if r["source"]}),
                    rule=reference["passed"],
                    rule_ticks=rule,
                    mean_ticks=round(ticks, 2) if ticks else None,
                    saving=round((1 - ticks / rule) * 100, 3) if rule and ticks else None,
                )
            )
            results.extend(rows)
    return results, summary


def repair_data(root):
    rows = []
    with previous() as z:
        for folder in sorted((root / "repair").glob("*")):
            first = read(folder / "joint/result.json")
            uid = folder.name
            m = read(folder / "verdict.json")
            key = first["kind"]
            main = key in ("controlled", "natural")
            code_hash = sha(folder / "initial.py")
            require(code_hash == first["initial"] == m["initial"], "Unpaired draft")
            if key == "double":
                history = read(folder / "single_edit_control.json")
                require(not read(folder / "negative/assessment.json")["complete"], "No defect")
                previous_method = "single-edit"
                old1 = bool(history and history[0]["passed"])
                old2 = bool(history and history[-1]["passed"])
            else:
                if main:
                    original = prior_json(z, f"paired/{uid}/R3/repair.json")
                    require(
                        sha(z.read(f"study/paired/{uid}/first/process.py")) == code_hash,
                        "Original changed",
                    )
                else:
                    original = read(root / "legacy-local" / uid / "verdict.json")
                require(original["input" if main else "initial"] == code_hash, "Baseline mismatch")
                previous_method = "R3" if main else "v1-offline"
                old1 = bool(original["history"] and original["history"][0]["passed"])
                old2 = original["passed"]
            r = dict(
                case=m["case"],
                kind=key,
                uid=uid,
                initial=code_hash,
                baseline=previous_method,
                old_first=old1,
                old_final=old2,
                joint_first=m["round1"],
                joint_final=m["passed"],
            )
            if main:
                r["local_prototype"] = read(folder / "local/result.json")["passed"]
            if key == "double":
                r.update(
                    passed=m["passed"],
                    rounds=m["rounds"],
                    repair_type=m["repair_type"],
                    first=m["round1"],
                    source=m.get("source"),
                    status=m["status"],
                )
            else:
                v = read(root / "refinement" / uid / "verdict.json")
                typed = read(root / "typed" / uid / "result.json")
                aligned = read(root / "alignment" / uid / "result.json")
                require(
                    v["initial"] == typed["initial"] == aligned["initial"] == code_hash,
                    "Unpaired candidate",
                )
                require(aligned["first"] == typed["attempts"][0]["passed"], "Different first candidate")
                r.update(
                    first=v["first"],
                    passed=v["passed"],
                    rounds=v["rounds"],
                    repair_type=v["repair_type"],
                    source=v.get("source"),
                    status=v["attempts"][-1]["status"],
                    extra_pass=typed["passed"],
                    extra_initial=typed["attempts"][0]["passed"],
                    extra_key=typed["attempts"][-1].get("key"),
                    extra_error=typed["attempts"][-1].get("error"),
                    reflow=bool(typed.get("reflow")),
                    aligned_pass=aligned["passed"],
                    alignment=aligned["mode"],
                    aligned_type=aligned.get("repair_type"),
                    aligned_fraction=aligned.get("unchanged"),
                    aligned_source=aligned.get("source"),
                    aligned_key=aligned.get("key"),
                    aligned_status=aligned["status"],
                    aligned_error=aligned.get("error"),
                )
                if typed.get("retention"):
                    rt = typed["retention"]
                    r["extra_unchanged"] = rt["untouched_calls"] / max(rt["before"], rt["after"])
                if v["passed"]:
                    r.update(
                        {
                            k: v["retention"][k]
                            for k in ("before", "after", "kept_roles", "untouched_calls")
                        }
                    )
                    r["unchanged_fraction"] = round(v["unchanged_fraction"], 4)
                    r["restructured"] = any(
                        any(
                            q["op"] == "region_reflow"
                            for q in read(root / "refinement" / uid / item["stage"] / "result.json").get(
                                "edits", []
                            )
                        )
                        for item in v["attempts"]
                    )
            rows.append(r)
    return rows


def summaries(rows):
    totals = []
    for kind, expected in [("controlled", 24), ("natural", 18), ("double", 24), ("extension", 145)]:
        r = [v for v in rows if v["kind"] == kind]
        require(len({v["initial"] for v in r}) == len(r) == expected, "Incomplete " + kind)
        agg = dict(group=kind, n=len(r), before=r[0]["baseline"])
        for k in (
            "old_first",
            "old_final",
            "local_prototype",
            "joint_first",
            "joint_final",
            "first",
            "passed",
            "extra_initial",
            "extra_pass",
            "aligned_pass",
        ):
            agg[k] = sum(v[k] for v in r) if all(k in v for v in r) else None
        counts = Counter(v["repair_type"] for v in r if v["passed"])
        agg.update(
            local=counts["local"],
            reflow=counts["reflow"],
            large=counts["large_change"],
            wins=sum(v["passed"] and not v["old_final"] for v in r),
            regressions=sum(v["old_final"] and not v["passed"] for v in r),
            cases=len({a["case"] for a in r}),
        )
        if kind != "double":
            agg.update(
                typed_local=sum(
                    bool(v["extra_pass"] and not v.get("reflow") and v.get("extra_unchanged", 0) >= 0.7)
                    for v in r
                ),
                typed_regressions=sum(v["passed"] and not v["extra_pass"] for v in r),
                aligned_local=sum(v["aligned_type"] == "local" for v in r),
                aligned_reflow=sum(v["aligned_type"] == "reflow" for v in r),
                aligned_large=sum(v["aligned_type"] == "large_change" for v in r),
                aligned_gains=sum(v["aligned_pass"] and not v["extra_pass"] for v in r),
                aligned_losses=sum(v["extra_pass"] and not v["aligned_pass"] for v in r),
                aligned_motion=sum(v["aligned_pass"] and v["alignment"] == "motion_only" for v in r),
            )
        totals.append(agg)
    return totals


def recovery_data(root):
    rows = []
    for p in sorted(root.glob("challenge/alignment/*/result.json")):
        aligned = read(p)
        uid = aligned["uid"]
        t = read(root / "challenge/typed" / uid / "result.json")
        s, num = uid.split("-")
        raw = read(case_file(root, s, "raw", int(num)) / "result.json")
        require(
            not raw["passed"] and t["initial"] == aligned["initial"] == raw["source"],
            "Invalid raw repair",
        )
        rows.append(
            dict(
                case=s,
                trial=int(num),
                uid=uid,
                initial=t["initial"],
                raw_key=raw["key"],
                first=aligned["first"],
                typed=t["passed"],
                passed=aligned["passed"],
                mode=aligned["mode"],
                repair_type=aligned.get("repair_type"),
                unchanged=aligned.get("unchanged"),
                source=aligned.get("source"),
                key=aligned["key"],
                status=aligned["status"],
            )
        )
    return rows


def summarize(root, out):
    gen, by_case = generation_data(root)
    rep = repair_data(root)
    stats = summaries(rep)
    folder = out / "tables"
    natural = [v for v in rep if v["kind"] == "natural"]
    sensitivity = []
    for threshold in (0.7, 0.8, 0.9, 1.0):
        eligible = [
            r
            for r in natural
            if r["passed"]
            and not r["restructured"]
            and r["untouched_calls"] >= threshold * max(r["before"], r["after"])
        ]
        sensitivity.append(
            dict(
                fraction=threshold,
                passed=len(eligible),
                n=len(natural),
                cases=sorted(r["case"] for r in eligible),
            )
        )
    table(folder / "sensitivity.csv", sensitivity)
    require(sensitivity[0]["passed"] == stats[1]["local"], "Local edit classification changed")
    table(folder / "generation.csv", gen)
    table(folder / "scenes.csv", by_case)
    table(folder / "repairs.csv", rep)
    raw = recovery_data(root)
    require(len(raw) == sum(not r["raw_pass"] for r in gen), "Incomplete cross-study recovery")
    table(folder / "raw-recovery.csv", raw)
    by_family = []
    for sid in POSITIVES:
        population = [r for r in rep if r["kind"] == "extension" and r["case"] == sid]
        by_family.append(
            dict(
                case=sid,
                n=len(population),
                **{
                    k: sum(v[k] for v in population)
                    for k in ["old_final", "passed", "extra_pass", "aligned_pass"]
                },
                aligned_local=sum(v["aligned_type"] == "local" for v in population),
                aligned_reflow=sum(v["aligned_type"] == "reflow" for v in population),
                aligned_large=sum(v["aligned_type"] == "large_change" for v in population),
            )
        )
    table(folder / "extension-by-case.csv", by_family)
    for k in ("passed", "extra_pass", "aligned_pass"):
        stats[-1][k + "_macro_pct"] = round(100 * mean(r[k] / r["n"] for r in by_family if r["n"]), 2)
    table(folder / "repair-summary.csv", stats)
    transfer = [read(p) for p in sorted(root.glob("transfer/*/*/result.json"))]
    require(len(transfer) == 42 and {v["case"] for v in transfer} == set(TRANSFER), "Transfer set")
    table(folder / "transfer.csv", transfer)
    ref = read(PREVIOUS / "summary.json")
    proposals = [read(p) for p in sorted(root.glob("generation/*/agent/*/answer.json"))]
    pilot = [read(p) for p in root.glob("design/*/answer.json")]
    calls = [read(p) for p in sorted(root.rglob("attempt-*.json"))]
    call_numbers = {a["n"] for a in calls}
    require(
        len(call_numbers) == len(calls) and len(proposals) == len(gen) == 54, "Model request accounting"
    )
    table(
        folder / "model-calls.csv",
        [
            {
                k: a.get(k)
                for k in ("n", "tag", "model", "digest", "status", "finish", "seconds", "usage")
            }
            for a in sorted(calls, key=lambda v: v["n"])
        ],
    )
    metrics = {
        k: sum(bool(r.get(k)) for r in gen)
        for k in (
            "old_first",
            "old_final",
            "raw_pass",
            "projected",
            "compiled",
            "assembled",
            "passed",
            "same_tree",
            "same_bytes_v1",
        )
    }
    metrics.update(
        n=len(gen),
        rules=sum(r["rule"] for r in by_case),
        unique=len({r["source"] for r in gen if r["source"]}),
        covered=sum(r["first"] > 0 for r in by_case),
        projected_gain=sum(r["passed"] and not r["raw_pass"] for r in gen),
        projected_loss=sum(not r["passed"] and r["raw_pass"] for r in gen),
        new_tokens=sum(r["tokens"] for r in gen),
        old_tokens=sum(r["old_tokens"] for r in gen),
        per_scene_delta=pairs([(r["first"] - r["old_first"]) / r["n"] for r in by_case]),
    )
    sums = dict(
        generation=metrics,
        scenes=by_case,
        repair=stats,
        sensitivity=sensitivity,
        transfer=dict(
            n=sum(r["status"] != "blocked" for r in transfer),
            passed=sum(bool(r.get("passed")) for r in transfer),
            blocked=sum(r["status"] == "blocked" for r in transfer),
            old=next(
                v["first"] for v in ref["methods"] if v["series"] == "transfer" and v["method"] == "M"
            ),
        ),
        calls=dict(
            before=ref["models"]["calls"],
            pilot=len(pilot),
            formal=len(proposals),
            total=len(calls),
            last=max(call_numbers),
            limit=1200,
        ),
        recovery=dict(
            n=len(raw),
            first=sum(t["first"] for t in raw),
            typed=sum(t["typed"] for t in raw),
            passed=sum(t["passed"] for t in raw),
            local=sum(t["repair_type"] == "local" for t in raw),
            reflow=sum(t["repair_type"] == "reflow" for t in raw),
            large=sum(t["repair_type"] == "large_change" for t in raw),
        ),
        baseline_hash=read(root / "baseline.json")["directory"],
    )
    write(out / "summary.json", sums)
    return sums, gen, rep, transfer
