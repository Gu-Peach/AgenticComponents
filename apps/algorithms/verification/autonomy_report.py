"""Build the offline 019 comparison from browser trials, physical audits and the request ledger.

Run from apps with AC_ASSISTANT_SUITE set. --preview writes only to .agentic.
No network or model. The release report requires every case from one build.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from zipfile import ZipFile

from algorithms.contracts import APPS, digest, read, save
from .autonomy import FIXTURE, JOBS, ROOT, SUITE, check, current_build

NAMES = {
    "A": "直接订单",
    "B": "只给目标",
    "C": "追问补量",
    "D": "复用与重排",
    "E": "失败后修订",
    "N": "不可达阻断",
}
MODEL = "qwen4-35b-a3b"
RUNS = ROOT / "assistant/runs" / SUITE
OUT = APPS / "docs/development-plans/evidence/019" / SUITE
SENSITIVE = re.compile(
    rb'(?:sk-[A-Za-z0-9_-]{18,}|tvly-[\w-]{14,}|Bearer\s+[A-Za-z0-9._-]{14,}|"(?:reasoning_content|api_key|thinking\.delta)")',
    re.I,
)
ATTEMPT_FIELDS = (
    "number",
    "phase",
    "caseId",
    "trialId",
    "buildId",
    "threadId",
    "turnId",
    "stage",
    "attemptId",
    "model",
    "returnedModel",
    "provider",
    "startedAt",
    "elapsedMs",
    "ttft",
    "outcome",
    "http",
    "errorCode",
    "finish",
    "input",
    "output",
    "tokens",
)


def iso(ts):
    return datetime.fromtimestamp(ts / 1000, tz=timezone.utc).isoformat(timespec="seconds")


def write_file(file: Path, data: bytes):
    check(not SENSITIVE.search(data), f"可能含有非公开字段 {file.name}")
    save(file, data)


def write_csv(file: Path, rows, columns):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(columns)
    for row in rows:
        vals = [row.get(k) for k in columns]
        # A spreadsheet must not interpret text from tools as a formula.
        writer.writerow(
            ["'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v for v in vals]
        )
    write_file(file, buf.getvalue().encode("utf-8-sig"))


def scene_name(scene):
    if scene == "casting-demo":
        return "手工搭建缸体取放工位"
    src = APPS / (
        "workcells/" + scene + ".json" if scene.startswith("W") else "public/scene/" + scene + "/scene.json"
    )
    return read(src)["name"].split("：", 1)[-1]


def first_pool(frames):
    """Reconstruct the first returned device list under tools.ts capability filters.

    This counts visible candidates. It does not claim they are interchangeable
    or that the planner would accept every possible assignment.
    """
    seen = next((x["block"]["rows"] for x in frames if x.get("block", {}).get("kind") == "devices"), [])
    devices = {r["id"]: r["cells"][2] for r in seen if r.get("actor") == r["id"]}
    priority = {"robot_arm", "human_operator", "lift_table", "machine_tool", "agv", "rotary_table"}
    passive = {"workpiece", "workpiece_carrier", "storage_rack", "material_source_station"}
    pool = [i for i, k in devices.items() if k in priority] or [
        i for i, k in devices.items() if k not in passive
    ]
    return [{"id": i, "type": devices[i]} for i in pool]


def tally(rows):
    return {
        "calls": len(rows),
        "outcomes": dict(Counter(x["outcome"] for x in rows)),
        "input": sum(x.get("input") or 0 for x in rows),
        "output": sum(x.get("output") or 0 for x in rows),
        "tokens": sum(x.get("tokens") or 0 for x in rows),
        "missingTokens": sum(x.get("tokens") is None for x in rows),
        "intake": sum(x["stage"] == "intake" for x in rows),
    }


def supplemental(out):
    """The normal-browser controls and targeted model probes are separate from the matrix."""
    extra, detail = [], {}
    proofs = out / "production"
    if (proofs / "bounds.json").is_file():
        control = read(proofs / "bounds.json")
        with ZipFile(proofs / "bounds.zip") as bundle:
            for t in control["trials"]:
                key = t["case"] + "/" + t["trialId"] + "/attempts.json"
                for row in json.loads(bundle.read(key)):
                    extra.append(
                        {
                            **row,
                            "phase": "production",
                            "caseId": t["case"],
                            "trialId": t["trialId"],
                            "buildId": control["controls"][0]["buildId"],
                        }
                    )
        check(control["usage"] == tally(extra), "生产构建用量不一致")
        detail["production"] = control
    items = []
    for name in ("intake.json", "repair-review.json"):
        if not (proofs / name).is_file():
            continue
        diagnostic = read(proofs / name)
        if name == "repair-review.json":
            detail["repairReview"] = len(diagnostic["runs"])
        for run in diagnostic["runs"]:
            for row in run["usage"]:
                items.append(
                    {
                        **row,
                        "phase": "diagnostic",
                        "caseId": diagnostic["caseId"],
                        "trialId": run["turnId"],
                        "buildId": diagnostic["buildId"],
                    }
                )
    if items:
        detail["diagnostic"] = tally(items)
        extra.extend(items)
    check(all(a["model"] == MODEL and a["provider"] == "llm" for a in extra), "附加核查使用模型不一致")
    return detail, extra


def summary_differences(intents, delivered, unit):
    """Flag unambiguous explicit totals. This is not a general language grader."""
    if not intents or delivered is None:
        return []
    words = intents[-1]["summary"]
    totals = re.finditer(r"(?:总计|合计|共计?|总量(?:为)?)\s*(\d+)\s*(件|盘|套)(?=交付|[。；]|$)", words)
    return [
        f"模型摘要写为 {m[1]} {unit}，最终任务书和物理回执为 {delivered} {unit}"
        for m in totals
        if m[2] == unit and int(m[1]) != delivered
    ]


def trial_problem(w, frames):
    if w.get("passed"):
        return ""
    if not w.get("end"):
        return "没有完整终态记录"
    if w.get("stage") == "recover":
        trigger = next((e for e in frames if e["type"] == "runtime.failure"), None)
        if not trigger:
            return "首版执行后没有收到自动故障回合"
        followup = [e for e in frames if e["turnId"] == trigger["turnId"]]
        problem = next((e for e in reversed(followup) if e["type"] == "problem"), None)
        if problem:
            return str(problem.get("text", "故障回合异常"))[:180]
        done = {e["tool"] for e in followup if e["type"] == "tool.completed"}
        if "runtime_diagnose" not in done:
            return "收到故障回执，但模型未实际调用故障诊断工具"
        if "program_revise" not in done:
            return "已查明故障，未完成程序修订"
        if "request_confirmation" not in done:
            return "已编译修订版，未重新申请运行许可"
        return "故障回合的程序版本或运行证据未通过核查"
    for e in reversed(frames):
        if e.get("type") in ("problem", "clarification.required", "tool.failed") and e.get("text"):
            return e["text"][:180]
        if e.get("job", {}).get("error"):
            return str(e["job"]["error"].get("message", "作业未通过"))[:180]
        if e.get("report", {}).get("fault"):
            return str(e["report"]["fault"])[:180]
    interpretation = next((e["intent"] for e in reversed(frames) if "intent" in e), {})
    if interpretation.get("intent") == "read":
        return "将生产委托识别为查询，未创建计划"
    if w.get("stage") == "prepare" and interpretation.get("target") == "deliver":
        latest = next((x["job"]["status"] for x in reversed(frames) if x.get("job")), None)
        tools = {x["tool"] for x in frames if x["type"] == "tool.completed"}
        if latest == "planned" and "program_build" not in tools:
            return "计划已生成，模型没有调用程序生成与编译工具，未启动仿真"
        if latest == "ready" and "request_confirmation" not in tools:
            return "程序已编译，模型没有申请运行确认，未启动仿真"
    return next(iter(w.get("errors", [])), "浏览器断言未通过 · " + str(w.get("stage", "未知")))


def collect(release, preview):
    cases = read(FIXTURE)["cases"]
    revisions = {x["trialId"]: x for x in read(FIXTURE.with_name("revisions.json"))}
    ids = [x["caseId"] for x in cases]
    sites = list(dict.fromkeys(x["sceneId"] for x in cases))
    check(
        len(sites) == 24
        and len(ids) == 121
        and set(ids) == {m + "-" + s for m in "ABCDE" for s in sites} | {"N-S06"},
        "用例矩阵不完整",
    )
    by_trial, by_case, trials = {}, defaultdict(list), []
    for f in sorted(RUNS.glob("*/*/web.json")):
        try:
            w = read(f)
        except (OSError, ValueError):
            if preview:
                continue
            raise
        trial, case = w["trialId"], w["caseId"]
        check(
            w["suiteId"] == SUITE
            and trial == f.parent.name
            and case == f.parent.parent.name
            and case in ids
            and trial not in by_trial,
            "会话来源异常",
        )
        by_trial[trial] = w
        if w["buildId"] == release:
            by_case[case].append(w)
    for group in by_case.values():
        group.sort(key=lambda x: x["start"])
    final = {v[-1]["trialId"] for v in by_case.values()}
    ledger, bills, nums = [], defaultdict(list), []
    for f in sorted((ROOT / "assistant/usage" / SUITE).glob("*.json")):
        raw = read(f)
        trial = raw.get("trialId")
        if preview and trial not in by_trial:
            continue
        check(trial in by_trial, "存在未归属模型请求")
        w = by_trial[trial]
        check(
            raw.get("suiteId") == SUITE
            and raw["caseId"] == w["caseId"]
            and raw["provider"] == "llm"
            and raw["model"] == MODEL
            and raw.get("returnedModel", MODEL) == MODEL,
            "账本的模型或用例不一致",
        )
        phase = "final" if trial in final else "superseded" if w["buildId"] == release else "development"
        row = {k: raw.get(k) for k in ATTEMPT_FIELDS}
        row.update(number=int(f.stem), phase=phase, buildId=w["buildId"])
        ledger.append(row)
        nums.append(row["number"])
        bills[trial].append(row)
    check(len({x["attemptId"] for x in ledger}) == len(ledger), "重复模型请求号")
    if not preview:
        check(nums == list(range(1, len(nums) + 1)), "请求账本序号缺失")
        check(not any(x["outcome"] == "pending" for x in ledger), "仍有在途模型请求")
    seen, events = set(), {}
    for trial, w in sorted(by_trial.items(), key=lambda t: t[1]["start"]):
        path = RUNS / w["caseId"] / trial
        e = read(path / "events.json") if (path / "events.json").is_file() else []
        if trial in final:
            events[trial] = e
        current = w["buildId"] == release
        if current:
            check(not w.get("threadId") or w["threadId"] not in seen, "用例复用了其他试次的会话")
            if w.get("threadId"):
                seen.add(w["threadId"])
        trials.append(
            {
                "caseId": w["caseId"],
                "trialId": trial,
                "buildId": w["buildId"],
                "phase": "final" if trial in final else "superseded" if current else "development",
                "start": iso(w["start"]),
                "end": iso(w["end"]) if w.get("end") else "",
                "stage": w.get("stage", "interrupted"),
                "browserPassed": w["passed"],
                "calls": len(bills[trial]),
                "issue": revisions[trial]["reason"] if trial in revisions else trial_problem(w, e),
            }
        )
    rows = []
    for case in cases:
        key = case["caseId"]
        group = by_case[key]
        if not group:
            continue
        w, first = group[-1], group[0]
        trial = w["trialId"]
        folder = RUNS / key / trial
        if not w["passed"] or not (folder / "verified.json").is_file():
            continue
        proof = read(folder / "verified.json")
        e = events[trial]
        att = bills[trial]
        check(
            len(att) == w["modelCalls"]
            and {x["attemptId"] for x in att} == {x["usage"]["attemptId"] for x in e if x.get("usage")},
            key + " 请求对账失败",
        )
        goal, mode = case["expected"], case["mode"]
        check(proof["outcome"] == goal["outcome"], key + " 结果与预期不符")
        replay = proof.get("replay", {})
        if mode != "N":
            check(
                w["tick"] == replay["ticks"]
                and w["sourceHash"] == replay["sourceHash"]
                and w["delivered"] == replay["delivered"] == goal["total"]
                and w["runId"] != replay["runId"]
                and replay["status"] == "passed",
                key + " 独立回放不一致",
            )
            check(
                digest((JOBS / w["jobId"] / "runtime.jsonl").read_bytes()) == proof["journal"],
                key + " 终态日志改变",
            )
        decisions = [x["decision"] for x in e if x.get("decision")]
        binding = next((x for x in decisions if x["kind"] == "assignment"), {})
        edits = [x for x in decisions if x["kind"] in ("reuse", "replan")]
        recover = proof.get("recovery") or {}
        failed = recover.get("failure", {})
        failed_turn = next((s["turnId"] for s in w["sent"] if s.get("failureRun")), None)
        completion_ids = {x["callId"] for x in e if x["type"] == "tool.completed"}
        actions = [x for x in e if x["type"] == "tool.started" and x["callId"] in completion_ids]
        select = next(x.get("args", {}) for x in actions if x["tool"] == "plan_create")
        requirements = json.loads(read(JOBS / w["jobs"][0]["jobId"] / "input.json")["order"])["requirements"]
        check(
            select.get("actor") == requirements.get("required_actor") == binding.get("actor"),
            key + " 现场设备不一致",
        )
        final_job = read(JOBS / w["jobId"] / "result.json")
        total_calls = sum(len(bills[run["trialId"]]) for run in group)
        row = {
            "caseId": key,
            "mode": mode,
            "sceneId": case["sceneId"],
            "name": scene_name(case["sceneId"]),
            "messages": case["messages"],
            "expected": goal,
            "trialId": trial,
            "threadId": w["threadId"],
            "started": iso(w["start"]),
            "seconds": round((w["end"] - w["start"]) / 1000, 2),
            "outcome": proof["outcome"],
            "trials": len(group),
            "firstPassed": first["passed"],
            "firstIssue": next(t["issue"] for t in trials if t["trialId"] == first["trialId"]),
            "allCalls": total_calls,
            "calls": len(att),
            "usage": tally(att),
            "perTurn": [sum(a["turnId"] == s["turnId"] for a in att) for s in w["sent"]],
            "recoveryCalls": sum(a["turnId"] == failed_turn for a in att),
            "apiFailures": sum(a["outcome"] != "ok" for a in att),
            "tools": [x["tool"] for x in actions],
            "reviews": [
                {"tool": x["tool"], "reason": x.get("text")} for x in actions if x.get("origin") == "job-review"
            ],
            "toolIssues": [
                x.get("tool", "") + " · " + x.get("text", "") for x in e if x["type"] == "tool.failed"
            ],
            "intents": [x["intent"] for x in e if "intent" in x],
            "question": next((x.get("text", "") for x in e if x["type"] == "clarification.required"), ""),
            "actor": select.get("actor"),
            "reason": select.get("reason"),
            "outlets": requirements.get("delivery_targets"),
            "initialPool": first_pool(e),
            "edits": edits,
            "jobs": w["jobs"],
            "jobId": w["jobId"],
            "runId": w.get("runId"),
            "replayId": replay.get("runId"),
            "sourceHash": w.get("sourceHash"),
            "oldHash": failed.get("programHash"),
            "oldRun": failed.get("runId"),
            "fault": failed.get("fault"),
            "faultTick": failed.get("tick"),
            "reproducedRun": recover.get("reproducedRun"),
            "repair": recover.get("patch"),
            "pointsHash": w.get("pointsHash"),
            "goalHash": w.get("goalHash"),
            "snapshotHash": final_job["snapshotHash"],
            "orderHash": final_job["orderHash"],
            "delivered": w.get("delivered"),
            "tick": w.get("tick"),
            "unit": goal.get("unit"),
            "steps": len(final_job.get("steps") or []),
            "points": len((final_job.get("points") or {}).get("points", [])),
            "blocked": proof.get("error"),
            "checks": proof["checks"],
            "physicalChecks": replay.get("checks", []),
            "confirmations": w["buttons"].count("确认运行"),
            "journal": proof.get("journal"),
        }
        row["differences"] = summary_differences(row["intents"], row["delivered"], row["unit"])
        rows.append(row)
    if not preview:
        check(
            len(rows) == len(cases),
            "仍有未完成的用例 " + ", ".join(k for k in ids if k not in {r["caseId"] for r in rows}),
        )
        check(len({r["runId"] for r in rows if r["runId"]}) == 120, "运行编号重复")
        check(len({r["oldRun"] for r in rows if r["oldRun"]}) == 24, "缺少真实故障运行编号")
        check(
            len({j["jobId"] for r in rows for j in r["jobs"]}) == sum(len(r["jobs"]) for r in rows),
            "作业跨用例复用",
        )
    phases = {
        phase: tally([a for a in ledger if a["phase"] == phase])
        for phase in ("development", "superseded", "final")
    }
    release_bills = [a for a in ledger if a["phase"] != "development"]
    groups = []
    for mode, name in NAMES.items():
        sub = [r for r in rows if r["mode"] == mode]
        count = len(sub)
        groups.append(
            {
                "mode": mode,
                "title": name,
                "passed": count,
                "target": 1 if mode == "N" else 24,
                "first": sum(x["firstPassed"] for x in sub),
                "calls": sum(x["calls"] for x in sub),
                "allCalls": sum(x["allCalls"] for x in sub),
                "median": median(x["calls"] for x in sub) if sub else 0,
                "recoveryCalls": sum(x["recoveryCalls"] for x in sub),
                "retries": sum(x["trials"] - 1 for x in sub),
                "apiFailures": sum(x["apiFailures"] for x in sub),
            }
        )
    if not preview:
        check(sum(r["allCalls"] for r in rows) == len(release_bills), "正式批次请求总数不一致")
    summary = {
        "schema": "ac-autonomy-evidence/1",
        "suite": SUITE,
        "release": release,
        "model": MODEL,
        "preview": preview,
        "scenes": sites,
        "groups": groups,
        "cases": rows,
        "completed": len(rows),
        "flows": {
            "ordinarySends": sum(len(r["messages"]) for r in rows),
            "faultTurns": sum(len(r["perTurn"]) - len(r["messages"]) for r in rows),
            "confirmedRuns": sum(r["confirmations"] for r in rows),
            "replayRuns": sum(bool(r["replayId"]) + bool(r["reproducedRun"]) for r in rows),
            "jobStates": dict(Counter(j["status"] for r in rows for j in r["jobs"])),
            "tools": dict(Counter(label for r in rows for label in r["tools"])),
        },
        "summaryDifferences": [
            {"caseId": item["caseId"], "text": text} for item in rows for text in item["differences"]
        ],
        "positive": sum(r["outcome"] == "verified" for r in rows),
        "negative": sum(r["outcome"] == "blocked" for r in rows),
        "first": sum(r["firstPassed"] for r in rows),
        "phases": phases,
        "all": tally(ledger),
        "releaseUsage": tally(release_bills),
        "trialCount": len(trials),
        "releaseTrials": sum(len(g) for g in by_case.values()),
        "from": min((t["start"] for t in trials if t["buildId"] == release), default=None),
        "to": max((t["end"] for t in trials if t["buildId"] == release), default=None),
        "maxPerTurn": max(Counter(x["turnId"] for x in ledger).values(), default=0),
        "maxPerCase": max(Counter(x["caseId"] for x in ledger).values(), default=0),
        "fixtureSHA256": digest(FIXTURE.read_bytes()),
        "fixtureRevisions": [item for tid, item in revisions.items() if tid in by_trial],
        "selection": {
            "multi": sum(r["mode"] == "B" and len(r["initialPool"]) > 1 for r in rows),
            "single": sum(r["mode"] == "B" and len(r["initialPool"]) == 1 for r in rows),
            "split": sum(r["mode"] == "B" and bool(r["outlets"]) for r in rows),
        },
    }
    return summary, trials, ledger


def export(summary, trials, ledger, out):
    def dump(x):
        return json.dumps(x, ensure_ascii=False, allow_nan=False, indent=2).encode()

    out.mkdir(parents=True, exist_ok=True)
    detail, extra = supplemental(OUT)
    additional = [{**a, "number": i + 1} for i, a in enumerate(extra)]
    entire = ledger + additional
    check(len(entire) == len({x["attemptId"] for x in entire}), "附加调用与场景账本重复")
    summary["additional"] = detail
    summary["overall"] = tally(entire)
    write_file(out / "summary.json", dump(summary))
    write_file(out / "cases.json", FIXTURE.read_bytes())
    write_file(out / "revisions.json", dump(summary["fixtureRevisions"]))
    write_csv(out / "attempts.csv", ledger, ATTEMPT_FIELDS)
    write_csv(out / "additional-attempts.csv", additional, ATTEMPT_FIELDS)
    if trials:
        write_csv(out / "trials.csv", trials, list(trials[0]))
    columns = (
        "caseId",
        "sceneId",
        "name",
        "mode",
        "firstPassed",
        "trials",
        "outcome",
        "allCalls",
        "calls",
        "recoveryCalls",
        "apiFailures",
        "actor",
        "question",
        "steps",
        "points",
        "fault",
        "delivered",
        "unit",
        "tick",
        "seconds",
        "confirmations",
        "trialId",
        "jobId",
        "runId",
        "replayId",
        "oldRun",
        "reproducedRun",
        "sourceHash",
        "oldHash",
        "goalHash",
        "pointsHash",
    )
    write_csv(out / "results.csv", summary["cases"], columns)
    template = (APPS / "scripts/autonomy-report.html").read_text(encoding="utf-8")
    check(template.count("__AC_REPORT__") == 1, "报告模板占位符不正确")
    payload = dump(summary).decode().replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    write_file(out / "index.html", template.replace("__AC_REPORT__", payload).encode())


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--preview", action="store_true")
    args = cli.parse_args()
    check(re.fullmatch("autonomy-019-[a-zA-Z0-9_-]+", SUITE), "请指定 019 批次")
    release = current_build()
    summary, trials, ledger = collect(release, args.preview)
    out = ROOT / ("019-preview-" + SUITE) if args.preview else OUT
    export(summary, trials, ledger, out)
    print(out, summary["completed"], "cases", summary["releaseUsage"], "all", len(ledger))
    for g in summary["groups"]:
        print(g["mode"], g["passed"], "first", g["first"], "calls", g["allCalls"])


if __name__ == "__main__":
    main()
