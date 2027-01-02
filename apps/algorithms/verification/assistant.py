"""Check assistant browser runs with their own immutable programs and a second Jolt world.

Run in apps/ via python -B -m algorithms.verification.assistant, after
AC_ASSISTANT_SUITE and (optionally) AC_CASES have been set. No model calls.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from algorithms.contracts import APPS, read, digest, require, save
from algorithms.verification.assess import audit

SUITE = os.environ.get("AC_ASSISTANT_SUITE", "")
ROOT = APPS / ".agentic"
CASES = APPS / "docs/development-plans/fixtures/018/cases.json"


def require_match(test, msg):
    require(test, "ASSISTANT_EVIDENCE", msg)


def verify_one(case, trial, requests, build):
    web = read(trial / "web.json")
    ensure = require_match
    ensure(web["passed"] and not web["errors"] and web["buildId"] == build, "浏览器回执不完整或版本不同")
    ensure(web["caseId"] == case["caseId"] and web["suiteId"] == SUITE, "批次不符")
    frames = read(trial / "events.json")
    ensure([x["seq"] for x in frames] == list(range(1, len(frames) + 1)), "会话序号不连续")
    ensure(all(x["threadId"] == web["threadId"] and x["turnId"] == web["turnId"] for x in frames), "回合串用")
    ensure(not any(x["type"] in {"problem", "thinking.delta", "tool.failed"} for x in frames), "失败或临时帧进入验收日志")
    order = case["order"]
    text = order if isinstance(order, str) else order["instruction"]
    ensure(frames[0]["type"] == "user" and frames[0]["text"] == text, "原始订单有变")
    attempts = [x for x in requests if x["turnId"] == web["turnId"]]
    billed = [x["usage"]["attemptId"] for x in frames if x["type"] == "usage.updated"]
    ensure(len(attempts) == len(set(billed)) == web["modelCalls"] > 0, "请求数量不符")
    ensure(set(billed) == {x["attemptId"] for x in attempts}, "请求标识不符")
    for req in attempts:
        ensure(req["caseId"] == case["caseId"] and req["trialId"] == web["trialId"], "请求串用")
        ensure(req["model"] == req["returnedModel"] == "qwen4-35b-a3b" and req["provider"] == "llm", "模型偏离")
        ensure(req["http"] == 200 and req["outcome"] == "ok", "模型请求失败")
    tools = [x["tool"] for x in frames if x["type"] == "tool.completed"]
    ensure("plan_create" in tools and tools == web["tools"], "没有真实规划调用")
    jobs = [x["job"] for x in frames if x["type"] == "job.result"]
    ensure([x["jobId"] for x in jobs] == [x["jobId"] for x in web["jobs"]], "作业标识不符")
    folder = ROOT / "jobs" / web["jobId"]
    plan = ROOT / "jobs" / jobs[0]["jobId"]
    goal = case["expected"]
    task = read(plan / "input.json")
    original = task["order"]
    if original.strip().startswith("{"):
        original = json.loads(original)
    ensure(original == order or (isinstance(original, dict) and original.get("instruction") == text), "提交给规划器的订单有变")
    ensure(task["provider"] == "local" and task["mode"] == "plan", "作业来源不符")
    result = read(folder / "result.json")
    ensure(not result["modelCalls"] and not read(plan / "result.json")["modelCalls"], "Python 端发生额外模型调用")
    if goal["outcome"] == "blocked":
        err = result["error"]
        ensure(len(jobs) == 1 and result["status"] == "blocked", "阻断任务被继续")
        ensure(not {"program_build", "request_confirmation"}.intersection(tools), "错误提交")
        ensure(not any(x.get("approval") or x.get("report") for x in frames), "阻断后仍有执行")
        ensure(all(err[k] == goal[k] for k in ("code", "stage", "reference", "device", "material")), "阻断位置不符")
        ensure(not (folder / "process.py").exists() and not (folder / "runtime.jsonl").exists(), "阻断后生成或运行")
        return {"outcome": "blocked", "error": err}
    ensure(len(jobs) == 2 and tools.index("plan_create") < tools.index("program_build") < tools.index("request_confirmation"), "工具顺序有误")
    program_task = read(folder / "input.json")
    ensure(program_task["resume"] == plan.name and program_task["order"] == task["order"], "计划复用不一致")
    ensure(result["parentJobId"] == plan.name and result["snapshotHash"] == task["snapshotHash"], "现场快照不一致")
    ensure(result["points"] == read(plan / "points.json"), "编译未复用同版点表")
    ensure(result["program"]["hash"] == web["sourceHash"] and result["compiled"]["goalHash"] == web["goalHash"], "程序或任务书变更")
    approvals = [x["approval"] for x in frames if x.get("approval")]
    ensure([x["state"] for x in approvals] == ["pending", "claimed"] and approvals[0]["id"] == approvals[1]["id"], "启动确认异常")
    reports = [x["report"] for x in frames if x.get("report")]
    ensure(reports and reports[-1]["verified"] is True, "助手未收到验收回执")
    ensure(all(x["runId"] == web["runId"] and x["programHash"] == web["sourceHash"] for x in reports), "会话混用")
    rows = [json.loads(line) for line in (folder / "runtime.jsonl").read_bytes().splitlines()]
    ensure(len(rows) == web["events"] == len(set(x["eventId"] for x in rows)), "浏览器日志有重复或遗漏")
    ensure([x["seq"] for x in rows] == list(range(1, len(rows) + 1)), "浏览器日志序号不连续")
    ensure(all(x["jobId"] == folder.name and x["runId"] == web["runId"] and x["programHash"] == web["sourceHash"] for x in rows), "运行证据串版")
    ensure(rows[-1]["type"] == "accept" and rows[-1]["level"] == "info", "缺少验收事件")
    deliveries = [x["material"] for x in rows if x["type"] == "delivery"]
    ensure(len(set(deliveries)) == len(deliveries) == goal["total"] == web["deliveries"], "交付数量不符")
    if "slots" in goal:
        criteria = {x["kind"]: x for x in read(folder / "task-spec.json")["all"]}
        ensure([x["slot"] for x in criteria["stored_before_retrieved"]["items"]] == goal["slots"], "库位任务书变更")
        ensure(all(x["target"] == goal["destination"] for x in criteria["all_delivered_once"]["items"]), "出库目的地变更")
    # Keep the browser's runtime.jsonl untouched. Put all replay output in a different directory.
    out = trial / "recheck" / folder.name
    out.mkdir(parents=True, exist_ok=True)
    if not (out / "acceptance.json").is_file():
        env = dict(os.environ, AC_CASE_DIR=str(ROOT / "jobs"), AC_CASES=folder.name, AC_OUTPUT_DIR=str(out.parent))
        env.pop("AC_OVERLAY_DIR", None)
        env.pop("AC_EXPECT_STOP", None)
        subprocess.run(["node", "node_modules/vite-node/vite-node.mjs", "--config", "vitest.config.ts", "scripts/replay-platform.ts"], env=env, cwd=APPS, check=True)
    for name in ("result.json","task-spec.json","process.py","points.json","trajectory.json","stage1/steps.json","program.st","node-map.json","scene.bundle.json","call-map.json"):
        if (folder / name).is_file():
            (out / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(folder / name, out / name)
    check = audit(out)
    ensure(check["delivered"] == goal["total"] and check["unit"] == goal["unit"], "复验交付不符")
    ensure(check["sourceHash"] == web["sourceHash"] and check["runId"] != web["runId"], "独立重放未另建运行")
    ensure(check["ticks"] == web["tick"], "同版仿真步数有差异，请单独复核")
    return {"outcome": "verified", "browserJournal": digest((folder / "runtime.jsonl").read_bytes()), "replay": check}


def main():
    require_match(re.fullmatch(r"[\w-]{1,72}", SUITE), "请指定 AC_ASSISTANT_SUITE")
    dist = ".next-acceptance" if os.environ.get("AC_VALIDATION_BUILD") == "1" else ".next"
    build = os.environ.get("AC_ASSISTANT_BUILD") or (APPS / dist / "BUILD_ID").read_text().strip()
    specialists = os.environ.get("AC_COMPARE_SPECIALISTS") == "1"
    target = set(filter(None, os.environ.get("AC_CASES", "").split(",")))
    cases = read(CASES)["cases"]
    require_match(not target - {c["caseId"] for c in cases}, "未登记的验收用例")
    calls = [read(f) for f in (ROOT / "assistant/usage" / SUITE).glob("*.json")]
    for c in cases:
        key = c["caseId"]
        if target and key not in target:
            continue
        logs = (ROOT / "assistant/runs" / SUITE / key).glob("*/web.json")
        runs = [(read(f), f.parent) for f in logs]
        candidates = [(d["start"], folder) for d,folder in runs if d.get("buildId") == build and bool(d.get("specialists")) == specialists]
        require_match(candidates, key + " 缺少当前构建的浏览器证据")
        trial = max(candidates)[1]
        outcome = verify_one(c, trial, calls, build)
        save(trial / "verified.json", outcome)
        print(key, outcome["outcome"], flush=True)


if __name__ == "__main__":
    main()
