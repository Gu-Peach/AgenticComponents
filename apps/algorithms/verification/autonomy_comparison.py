"""Preserve the first complete matrix, including failures, and compare two independent batches.

Set AC_ASSISTANT_SUITE to the batch being exported. Use --baseline to
capture the first run. For the second run export the strict final report
first, then pass --compare-with <baseline suite>. No provider calls.
"""

from __future__ import annotations

import argparse
import json
import re
from html import escape
from pathlib import Path
from zipfile import ZipFile

from algorithms.contracts import APPS, digest, read
from .autonomy import FIXTURE, JOBS, SUITE, check, current_build
from .autonomy_archive import Bundle, files_ok, rows, validate_name, verify
from .autonomy_report import (
    ATTEMPT_FIELDS,
    MODEL,
    NAMES,
    OUT,
    RUNS,
    collect,
    supplemental,
    tally,
    write_csv,
    write_file,
)


def dump(out, obj):
    write_file(out, json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False).encode())


def baseline():
    summary, trials, ledger = collect(current_build(), True)
    notes = OUT / "runner-issues.json"
    if notes.exists():
        observed = read(notes)
        for t in trials:
            if t["trialId"] in observed:
                note = observed[t["trialId"]]
                check(note["caseId"] == t["caseId"] and not t["browserPassed"], "浏览器异常记录关联错误")
                t["issue"] = note["description"]
    entries = {s["caseId"]: s for s in summary["cases"]}
    matrix = read(FIXTURE)["cases"]
    current = [x for x in trials if x["phase"] != "development"]
    latest = {x["caseId"]: x for x in current if x["phase"] == "final"}
    check(len(latest) == len(matrix) == 121 and all(x["end"] for x in current), "对照批次仍有未完成试次")
    check(all((k in entries) == x["browserPassed"] for k, x in latest.items()), "浏览器通过项还需要独立复验")
    check(not any(x["outcome"] == "pending" for x in ledger), "尚有未结请求")
    check([r["number"] for r in ledger] == list(range(1, len(ledger) + 1)), "对照账本有缺号")
    detail, extra = supplemental(OUT)
    additional = [{**row, "number": i + 1} for i, row in enumerate(extra)]
    check(len(ledger) + len(extra) == len({a["attemptId"] for a in ledger + extra}), "补充请求重复")
    OUT.mkdir(parents=True, exist_ok=True)
    results = []
    for case in matrix:
        key = case["caseId"]
        last = latest[key]
        group = [x for x in current if x["caseId"] == key]
        selected = entries.get(key, {})
        results.append(
            {
                "caseId": key,
                "sceneId": case["sceneId"],
                "mode": case["mode"],
                "firstPassed": group[0]["browserPassed"],
                "outcome": selected.get("outcome", "failed"),
                "attempts": len(group),
                "allCalls": sum(t["calls"] for t in group),
                "calls": last["calls"],
                "firstIssue": group[0]["issue"],
                "issue": last["issue"],
                "trialId": last["trialId"],
                "actor": selected.get("actor"),
                "delivered": selected.get("delivered"),
                "unit": selected.get("unit"),
                "tick": selected.get("tick"),
                "jobId": selected.get("jobId"),
                "runId": selected.get("runId"),
                "replayId": selected.get("replayId"),
                "sourceHash": selected.get("sourceHash"),
            }
        )
    first = sum(x["firstPassed"] for x in results)
    info = {
        "schema": "ac-autonomy-baseline/1",
        "suite": SUITE,
        "model": MODEL,
        "release": summary["release"],
        "from": summary["from"],
        "to": summary["to"],
        "cases": results,
        "first": first,
        "completed": len(entries),
        "positive": summary["positive"],
        "negative": summary["negative"],
        "failed": [x["caseId"] for x in results if x["outcome"] == "failed"],
        "trialCount": len(trials),
        "releaseTrials": len(current),
        "fixtureSHA256": summary["fixtureSHA256"],
        "releaseUsage": summary["releaseUsage"],
        "phases": summary["phases"],
        "all": summary["all"],
        "additional": detail,
        "overall": tally(ledger + extra),
    }
    check(info["releaseUsage"]["calls"] == sum(r["allCalls"] for r in results), "对照总次数不符")
    dump(OUT / "baseline.json", info)
    write_file(OUT / "cases.json", FIXTURE.read_bytes())
    write_file(OUT / "revisions.json", FIXTURE.with_name("revisions.json").read_bytes())
    write_csv(OUT / "results.csv", results, list(results[0]))
    write_csv(OUT / "attempts.csv", ledger, ATTEMPT_FIELDS)
    write_csv(OUT / "additional-attempts.csv", additional, ATTEMPT_FIELDS)
    write_csv(OUT / "trials.csv", trials, list(trials[0]))
    archive = Bundle(OUT / "baseline-evidence.zip")
    for t in trials:
        key, tid = validate_name(t["caseId"]), validate_name(t["trialId"])
        folder = RUNS / key / tid
        prefix = key + "/" + tid + "/"
        for f in ("web.json", "events.json", "verified.json"):
            archive.add(folder / f, prefix + f, optional=f != "web.json")
        if not t["browserPassed"]:
            archive.add(folder / "failed.png", prefix + "failed.png", optional=True)
        if t["phase"] == "development":
            continue
        for job in read(folder / "web.json").get("jobs", []):
            jid = validate_name(job["jobId"])
            for f in (
                "input.json",
                "snapshot.json",
                "result.json",
                "points.json",
                "stage1/steps.json",
                "process.py",
                "task-spec.json",
                "runtime.jsonl",
                "execution-bound.json",
                "call-map.json",
            ):
                archive.add(JOBS / jid / f, prefix + jid + "/" + f, optional=True)
            for f in ("acceptance.json", "audit.json", "runtime.jsonl"):
                archive.add(folder / "independent" / jid / f, prefix + jid + "/independent/" + f, optional=True)
    archive.close()
    with ZipFile(OUT / "baseline-evidence.zip") as checked:
        files_ok(checked)
    dump(
        OUT / "baseline-manifest.json",
        {
            f.relative_to(OUT).as_posix(): digest(f.read_bytes())
            for f in sorted(OUT.rglob("*"))
            if f.is_file() and f.name != "baseline-manifest.json"
        },
    )
    print("baseline", len(entries), "/", len(matrix), info["failed"], info["releaseUsage"], info["overall"])


def joined_ledger(path):
    main, extra = rows(path / "attempts.csv"), rows(path / "additional-attempts.csv")
    for x in main + extra:
        x["suite"] = path.name
        for k in ("number", "startedAt", "tokens", "input", "output", "elapsedMs", "http", "ttft"):
            x[k] = int(x[k]) if x[k] else None
    return main + extra


def compare(previous):
    check(re.fullmatch("autonomy-019-[a-zA-Z0-9_-]+", previous) and previous != SUITE, "批次名称不符")
    parent = OUT.parent
    before = parent / previous
    a, b = read(before / "baseline.json"), read(OUT / "summary.json")
    check(not b["preview"] and a["release"] != b["release"] and a["model"] == b["model"] == MODEL, "构建不独立")
    check(a["fixtureSHA256"] == b["fixtureSHA256"] == digest(FIXTURE.read_bytes()), "两批输入不同")
    attempts = sorted(joined_ledger(before) + joined_ledger(OUT), key=lambda x: x["startedAt"])
    check(
        len({x["attemptId"] for x in attempts})
        == len(attempts)
        == a["overall"]["calls"] + b["overall"]["calls"],
        "调用有重号或缺失",
    )
    check(all(x["model"] == MODEL and x["provider"] == "llm" for x in attempts), "模型不一致")
    for f, sha in read(before / "baseline-manifest.json").items():
        check(digest((before / f).read_bytes()) == sha, "对照证据发生变化 " + f)
    for f, entry in read(OUT / "manifest.json").items():
        check(digest((OUT / f).read_bytes()) == entry["sha256"], "复验证据发生变化 " + f)
    pairs = []
    for x in a["cases"]:
        y = next(r for r in b["cases"] if r["caseId"] == x["caseId"])
        check(y["trialId"] != x["trialId"] and (not y["runId"] or y["runId"] != x["runId"]), "复用了旧试次")
        pairs.append(
            {
                "caseId": x["caseId"],
                "mode": x["mode"],
                "previous": x["outcome"],
                "revised": y["outcome"],
                "previousFirst": x["firstPassed"],
                "revisedFirst": y["firstPassed"],
                "previousCalls": x["allCalls"],
                "revisedCalls": y["allCalls"],
                "previousIssue": x["issue"],
                "revisedFirstIssue": y["firstIssue"],
                "reviews": [r["tool"] for r in y["reviews"]],
                "oldTrialId": x["trialId"],
                "newTrialId": y["trialId"],
            }
        )
    check(len(pairs) == len({r["caseId"] for r in pairs}) == 121, "未逐例对比")
    data = {
        "schema": "ac-autonomy-comparison/1",
        "baseline": previous,
        "final": SUITE,
        "model": MODEL,
        "overall": tally(attempts),
        "previous": a["releaseUsage"],
        "revised": b["releaseUsage"],
        "pairs": pairs,
        "development": {"baseline": a["phases"]["development"], "revision": b["phases"]["development"]},
        "controls": a["additional"],
        "revisedControls": b["additional"],
        "reviewCount": sum(len(x["reviews"]) for x in pairs),
        "summaryDifferences": b["summaryDifferences"],
        "revisedFlows": b["flows"],
        "reviewCases": sum(bool(x["reviews"]) for x in pairs),
    }
    check(
        sum(x["calls"] for x in data["development"].values())
        + data["previous"]["calls"]
        + data["revised"]["calls"]
        + data["controls"]["production"]["usage"]["calls"]
        + data["controls"]["diagnostic"]["calls"]
        + data["revisedControls"].get("diagnostic", {}).get("calls", 0)
        + data["revisedControls"].get("production", {}).get("usage", {}).get("calls", 0)
        == data["overall"]["calls"],
        "各项模型请求数之和与总账不一致",
    )
    previous_ids = {x["threadId"] for x in attempts if x["suite"] == previous}
    final_ids = {x["threadId"] for x in attempts if x["suite"] == SUITE}
    check(not previous_ids.intersection(final_ids), "跨批次会话重复")
    dump(parent / "comparison.json", data)
    write_csv(parent / "all-requests.csv", attempts, ("suite", *ATTEMPT_FIELDS))
    write_csv(parent / "comparison.csv", pairs, list(pairs[0]))
    mode_rows = []
    for mode, label in NAMES.items():
        records = [r for r in pairs if r["mode"] == mode]

        def score(name):
            return str(sum(x[name] not in (False, "failed") for x in records)) + "/" + str(len(records))

        cells = [
            mode + "　" + label,
            score("previousFirst"),
            score("previous"),
            score("revisedFirst"),
            score("revised"),
            sum(x["previousCalls"] for x in records),
            sum(x["revisedCalls"] for x in records),
        ]
        mode_rows.append("<tr>" + "".join("<td>" + escape(str(x)) + "</td>" for x in cells) + "</tr>")
    notes = []
    for r in pairs:
        if not r["previousFirst"] or not r["revisedFirst"]:
            previous_issue = next(c["firstIssue"] for c in a["cases"] if c["caseId"] == r["caseId"])
            label = r["previousIssue"] or (
                previous_issue + "，对照版复测通过" if previous_issue else "对照版首试通过"
            )
            if label.endswith(("？", "?")):
                label = "对照版发起追问“" + label + "”"
            if r["previousIssue"] and not label.startswith("对照版"):
                label = "对照版" + label
            notes.append(
                "<li><b>"
                + escape(r["caseId"])
                + "</b>　"
                + escape(label)
                + "。修正版"
                + (
                    "首试通过"
                    if r["revisedFirst"]
                    else "经复测通过。首试记录为“" + escape(r["revisedFirstIssue"]) + "”"
                )
                + "。</li>"
            )
    path = APPS / "scripts/autonomy-comparison.html"
    html = path.read_text(encoding="utf-8")
    repl = {
        "before": previous,
        "after": SUITE,
        "before_build": a["release"],
        "after_build": b["release"],
        "first": b["first"],
        "previous_first": a["first"],
        "verified": b["completed"],
        "previous_passed": a["completed"],
        "previous_count": a["releaseUsage"]["calls"],
        "new_count": b["releaseUsage"]["calls"],
        "pilot_count": a["phases"]["development"]["calls"],
        "revision_pilot_count": b["phases"]["development"]["calls"],
        "prod_count": a["additional"]["production"]["usage"]["calls"],
        "diag_count": a["additional"]["diagnostic"]["calls"]
        + b["additional"].get("diagnostic", {}).get("calls", 0),
        "total": data["overall"]["calls"],
        "failed": data["overall"]["calls"] - data["overall"]["outcomes"].get("ok", 0),
        "review_cases": data["reviewCases"],
        "sends": b["flows"]["ordinarySends"],
        "fault_turns": b["flows"]["faultTurns"],
        "confirmed_runs": b["flows"]["confirmedRuns"],
        "replay_runs": b["flows"]["replayRuns"],
        "reviews": data["reviewCount"],
        "rows": "".join(mode_rows),
        "notes": "".join(notes) or "<li>两批首试均通过。</li>",
        "differences": "".join(
            "<li>" + escape(r["caseId"] + " · " + r["text"]) + "</li>" for r in b["summaryDifferences"]
        ),
        "model": MODEL,
        "retry": b["releaseTrials"] - 121,
        "tokens": format(data["overall"]["tokens"], ","),
        "missing": data["overall"]["missingTokens"],
    }
    for key, value in repl.items():
        html = html.replace("{{" + key + "}}", str(value))
    check("{{" not in html, "对照模板未填充")
    write_file(parent / "index.html", html.encode())
    dump(
        parent / "manifest.json",
        {
            k: digest((parent / k).read_bytes())
            for k in (
                "comparison.json",
                "comparison.csv",
                "all-requests.csv",
                "index.html",
                previous + "/baseline-manifest.json",
                SUITE + "/manifest.json",
            )
        },
    )
    print(
        "paired", len(pairs), "first", a["first"], b["first"], "failures", a["failed"], "total", data["overall"]
    )


def check_pair(parent):
    """Offline consistency check using only the exported folder, including failed trials."""

    def matches(base, filename):
        for name, sha in read(base / filename).items():
            source = (base / name).resolve()
            check(
                source.is_relative_to(base.resolve()) and digest(source.read_bytes()) == sha, "文件不符 " + name
            )

    matches(parent, "manifest.json")
    joined = read(parent / "comparison.json")
    prior = parent / validate_name(joined["baseline"])
    current = parent / validate_name(joined["final"])
    matches(prior, "baseline-manifest.json")
    verify(current)
    inputs = read(prior / "cases.json")
    check(inputs == read(current / "cases.json"), "两轮订单输入不同")
    a = read(prior / "baseline.json")
    b = read(current / "summary.json")
    first = {item["caseId"]: item for item in a["cases"]}
    last = {item["caseId"]: item for item in b["cases"]}
    pairs = {item["caseId"]: item for item in joined["pairs"]}
    check(set(first) == set(last) == set(pairs) and len(pairs) == 121, "逐例对照不完整")
    with ZipFile(prior / "baseline-evidence.zip") as old:
        files_ok(old)
        for key, x in first.items():
            y = last[key]
            pair = pairs[key]
            prefix = key + "/" + x["trialId"] + "/"
            outcome = json.loads(old.read(prefix + "web.json"))
            check(
                outcome["buildId"] == a["release"]
                and x["trialId"] == pair["oldTrialId"]
                and y["trialId"] == pair["newTrialId"]
                and x["trialId"] != y["trialId"]
                and pair["previous"] == x["outcome"]
                and pair["revised"] == y["outcome"],
                "版本或试次不符 " + key,
            )
            check(outcome["passed"] == (x["outcome"] != "failed"), "旧版状态不符 " + key)
            if outcome["passed"]:
                verified = json.loads(old.read(prefix + "verified.json"))
                check(verified["outcome"] == x["outcome"], "旧版独立核验不符 " + key)
    charges = joined_ledger(prior) + joined_ledger(current)
    statements = rows(parent / "all-requests.csv")
    check(
        tally(charges) == joined["overall"]
        and len(charges) == len(statements)
        and {x["attemptId"] for x in charges} == {x["attemptId"] for x in statements}
        and len(charges) == len({x["attemptId"] for x in charges}),
        "调用明细不符",
    )
    print("Verified", len(pairs), "pairs and", len(charges), "unique requests across two batches")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--baseline", action="store_true")
    group.add_argument("--compare-with")
    group.add_argument("--check", type=Path, metavar="FOLDER", help="verify a two-batch export offline")
    args = parser.parse_args()
    if args.check:
        check_pair(args.check)
        return
    check(re.fullmatch("autonomy-019-[a-zA-Z0-9_-]+", SUITE), "请指定批次")
    if args.baseline:
        baseline()
    else:
        compare(args.compare_with)


if __name__ == "__main__":
    main()
