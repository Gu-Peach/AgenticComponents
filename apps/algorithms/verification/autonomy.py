"""Independent audit of ordinary conversation, job provenance and Jolt evidence.

Set AC_ASSISTANT_SUITE, optionally AC_CASES (CSV). AC_READY_ONLY=1
allows incremental verification while the browser is still working.
No model calls, scripted success, or cached acceptance from other trials.
"""

from __future__ import annotations
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from algorithms.contracts import APPS, read, save, digest
from algorithms.verification.assess import audit

SUITE = os.environ.get("AC_ASSISTANT_SUITE", "")
ROOT = APPS / ".agentic"
FIXTURE = APPS / "docs/development-plans/fixtures/019/cases.json"
JOBS = ROOT / "jobs"


def current_build():
    directory = (
        ".next-acceptance-secondary" if os.getenv("AC_VALIDATION_SLOT") == "secondary" else ".next-acceptance"
    )
    return os.getenv("AC_ASSISTANT_BUILD") or (APPS / directory / "BUILD_ID").read_text().strip()


def check(ok, what):
    if not ok:
        raise ValueError(what)


def lines(path):
    return [json.loads(line) for line in path.read_bytes().splitlines() if line]


def physical(trial, job_id, failed=False):
    folder = JOBS / job_id
    out = trial / "independent" / job_id
    out.mkdir(parents=True, exist_ok=True)
    if not (out / "acceptance.json").exists():
        env = dict(os.environ, AC_CASE_DIR=str(JOBS), AC_CASES=job_id, AC_OUTPUT_DIR=str(out.parent))
        env.pop("AC_EXPECT_STOP", None)
        env.pop("AC_OVERLAY_DIR", None)
        proc = subprocess.run(
            [
                "node",
                "node_modules/vite-node/vite-node.mjs",
                "--config",
                "vitest.config.ts",
                "scripts/replay-platform.ts",
            ],
            cwd=APPS,
            env=env,
            capture_output=True,
        )
        (out / "replay.log").write_bytes(proc.stdout + proc.stderr)
        check(proc.returncode == int(failed), "Jolt exit code · " + job_id)
    for name in (
        "result.json",
        "task-spec.json",
        "process.py",
        "points.json",
        "trajectory.json",
        "stage1/steps.json",
        "program.st",
        "node-map.json",
        "scene.bundle.json",
        "call-map.json",
    ):
        if (folder / name).is_file():
            (out / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(folder / name, out / name)
    if failed:
        negative = read(out / "acceptance.json")
        check(
            not negative["verified"]
            and negative["status"] == "failed"
            and not negative["resources"]
            and negative["telemetry"]["delivered"] == 0,
            "fault did not stop before delivery",
        )
        return negative
    return audit(out)


def verify(c, trial, ledger, release):
    w = read(trial / "web.json")
    events = read(trial / "events.json")
    mode = c["mode"]
    facts = []

    def ok(cond, title):
        check(cond, c["caseId"] + " · " + title)
        facts.append(title)

    ok(
        w["passed"]
        and not w["errors"]
        and w["buildId"] == release
        and w["suiteId"] == SUITE
        and w["caseId"] == c["caseId"]
        and w["trialId"] == trial.name,
        "同版独立浏览器会话",
    )
    ok(
        all(e["threadId"] == w["threadId"] and e["seq"] == i + 1 for i, e in enumerate(events)),
        "事件连续且无串话",
    )
    ok(not any(e["type"] in ("problem", "thinking.delta") for e in events), "无会话错误或临时推理字段")
    sent = w["sent"]
    ok(
        all(
            s["scope"] == "auto" and not any(s[k] for k in ("reuse", "deep", "web", "specialists"))
            for s in sent
        ),
        "普通发送，无预设任务模式或复用标志",
    )
    ok(
        [s["text"] for s in sent if not s.get("failureRun")]
        == c["messages"]
        == [e["text"] for e in events if e["type"] == "user"],
        "逐条用户原文一致",
    )
    starts = [e for e in events if e["type"] in ("user", "runtime.failure")]
    ok(
        [s["turnId"] for s in sent] == [e["turnId"] for e in starts]
        and len(set(s["turnId"] for s in sent)) == len(sent),
        "各轮请求与用户或故障来源对应",
    )
    ok(
        w["buttons"]
        == ["发送"] * len(c["messages"]) + ["确认运行"] * (0 if mode == "N" else 2 if mode == "E" else 1),
        "只点击普通发送和实际启动确认",
    )
    attempts = [x for x in ledger if x.get("trialId") == trial.name]
    ids = [e["usage"]["attemptId"] for e in events if "usage" in e]
    ok(
        len(attempts) == len(ids) == len(set(ids)) == w["modelCalls"]
        and set(ids) == {x["attemptId"] for x in attempts},
        "逐笔模型请求可对账",
    )
    ok(
        all(
            a["caseId"] == c["caseId"]
            and a["threadId"] == w["threadId"]
            and a["model"] == "qwen4-35b-a3b"
            and a["provider"] == "llm"
            and (not a.get("returnedModel") or a["returnedModel"] == a["model"])
            for a in attempts
        )
        and all(any(x["turnId"] == s["turnId"] and x["outcome"] == "ok" for x in attempts) for s in sent),
        "各轮均由指定模型实际响应",
    )

    def turn(i):
        return [e for e in events if e["turnId"] == sent[i]["turnId"]]

    def calls(frames):
        return [e["tool"] for e in frames if e["type"] == "tool.completed"]

    completed = {e["callId"] for e in events if e["type"] == "tool.completed"}
    invocations = [e for e in events if e["type"] == "tool.started" and e["callId"] in completed]
    reviewed = [e for e in invocations if e.get("origin") == "job-review"]
    for operation in reviewed:
        before = [e for e in events if e["turnId"] == operation["turnId"] and e["seq"] < operation["seq"]]
        call = next(x["usage"]["attemptId"] for x in reversed(before) if x.get("usage"))
        receipt = next(x["job"] for x in reversed(before) if x.get("job"))
        ok(
            any(
                a["attemptId"] == call and a["stage"] == "job-review" and a["outcome"] == "ok" for a in attempts
            )
            and (receipt["status"], operation["tool"])
            in {("planned", "program_build"), ("ready", "request_confirmation")}
            and bool(operation.get("text", "").strip()),
            "复核工具对应独立的模型请求与本轮作业状态 " + operation["tool"],
        )
    ok(
        len(invocations) == len(completed) == len(calls(events))
        and all(
            any(
                y.get("callId") == x["callId"]
                and y.get("tool") == x["tool"]
                and y["seq"] > x["seq"]
                and y["turnId"] == x["turnId"]
                and y["type"] == "tool.completed"
                for y in events
            )
            for x in invocations
        ),
        "工具调用逐项配对，失败的尝试不作为成功决策",
    )

    def intent(i):
        return next(e["intent"] for e in turn(i) if e["type"] == "intent")

    ok(
        all(
            any(
                a["stage"] == "intake" and a["outcome"] == "ok" and a["turnId"] == s["turnId"] for a in attempts
            )
            for s in sent
            if not s.get("failureRun")
        ),
        "识别阶段由外部模型完成",
    )
    ok(
        all(len([e for e in turn(i) if e["type"] == "turn.ended"]) == 1 for i in range(len(sent))),
        "每轮只有一个终态",
    )
    ok("plan_create" in calls(events), "实际创建工艺计划")
    first_order = 1 if mode == "C" else 0
    ok(
        intent(first_order)["intent"] == "order" and "plan_create" in calls(turn(first_order)),
        "模型在收到完整委托的回合识别订单并调用规划",
    )
    jobs = [e["job"] for e in events if "job" in e]
    ok(
        [x["jobId"] for x in jobs] == [r["jobId"] for r in w["jobs"]]
        and len(set(j["jobId"] for j in jobs)) == len(jobs),
        "作业关联且各版本独立",
    )
    outcomes = (
        ["blocked"]
        if mode == "N"
        else ["planned"] * (2 if mode == "D" else 1) + ["ready"] * (2 if mode == "E" else 1)
    )
    ok([j["status"] for j in jobs] == outcomes, "计划与程序版本数符合交互要求")
    for j in jobs:
        check(re.fullmatch(r"[0-9a-f-]{36}", j["jobId"]), "job ID")
        meta = read(JOBS / j["jobId"] / "input.json")
        rr = read(JOBS / j["jobId"] / "result.json")
        check(
            meta["provider"] == "local" and not rr["modelCalls"] and rr["status"] == j["status"],
            "领域计算不重复请求外部模型",
        )
    goal = c["expected"]
    selected = next(e["args"] for e in invocations if e["tool"] == "plan_create")
    raw = json.loads(read(JOBS / jobs[0]["jobId"] / "input.json")["order"])
    split = mode == "B" and c["sceneId"] in ("S01", "W05")
    expected_keys = {"required_actor", "delivery_targets"} if split else {"required_actor"}
    ok(
        set(raw) == {"instruction", "requirements"}
        and set(raw["requirements"]) == expected_keys
        and raw["requirements"]["required_actor"] == selected["actor"]
        and (mode == "C" or raw["instruction"] == c["messages"][0]),
        "首次提交只有会话原文及本轮选定设备或出口，未导入样例暗含参数",
    )
    bounds = [read(JOBS / j["jobId"] / "input.json").get("trialLimitMs") for j in jobs]
    ok(bounds == ([None, 1, None] if mode == "E" else [None] * len(jobs)), "只有故障组首次生成使用临时时限")
    if mode == "N":
        folder = JOBS / jobs[0]["jobId"]
        error = read(folder / "result.json")["error"]
        ok(
            all(error[k] == goal[k] for k in ("material", "reference", "device", "stage", "code"))
            and error["required_m"] > error["available_m"],
            "回执明确第四件、升降台及不可达货位",
        )
        ok(
            not any(e.get("report") or e.get("approval") for e in events)
            and not (folder / "process.py").exists()
            and not (folder / "runtime.jsonl").exists()
            and not {"program_build", "program_revise", "request_confirmation"}.intersection(calls(events)),
            "物理阻断无生成和启动",
        )
        return {"checks": facts, "outcome": "blocked", "error": error}
    plan = next(j for j in reversed(jobs) if j["status"] == "planned")
    plan_id = plan["jobId"]
    final_id = jobs[-1]["jobId"]
    folder = JOBS / final_id
    task = read(folder / "input.json")
    result = read(folder / "result.json")
    requirements = result["order"]["requirements"]
    ok(
        task["resume"] == plan_id == result["parentJobId"]
        and task["order"] == read(JOBS / plan_id / "input.json")["order"]
        and result["points"] == read(JOBS / plan_id / "points.json"),
        "提交同一版订单与冻结点表",
    )
    ok(
        result["snapshotHash"] == task["snapshotHash"] == read(JOBS / plan_id / "result.json")["snapshotHash"]
        and result["program"]["hash"] == w["sourceHash"] == digest((folder / "process.py").read_bytes()),
        "现场快照与生成源码同版",
    )
    ok(intent(len(c["messages"]) - 1)["target"] == "deliver", "自主识别为生产交付")
    if mode in ("A", "B", "E"):
        ok(result["order"]["instruction"] == c["messages"][0], "完整订单原话保留")
    if mode == "C":
        ok(
            intent(0)["intent"] == "clarify"
            and "clarify" in calls(turn(0))
            and not any("job" in e or "approval" in e for e in turn(0)),
            "补量前主动追问且无作业",
        )
        ok(
            c["messages"][0].replace("总量待确认。", "") in result["order"]["instruction"]
            and c["messages"][1] in result["order"]["instruction"],
            "仅补数量，保留原任务与交付要求",
        )
    if mode == "D":
        ok(
            intent(1)["intent"] == intent(2)["intent"] == "amend"
            and "order_amend" in calls(turn(1))
            and "order_amend" in calls(turn(2)),
            "两次修改均由模型识别并调用改单工具",
        )
        for i, kind in [(1, "reuse"), (2, "replan")]:
            decision = next(e["decision"] for e in turn(i) if e.get("decision", {}).get("kind") == kind)
            edit = next(
                e for e in invocations if e["tool"] == "order_amend" and e["turnId"] == sent[i]["turnId"]
            )
            ok(
                intent(i)["decision"] == edit["args"]["decision"] == kind
                and decision["prior"] == jobs[0]["jobId"]
                and decision["reason"].strip(),
                kind + " 与模型决策一致，有依据且引用原版",
            )
        ok(not any(e.get("job") or e.get("approval") for e in turn(1)), "改备注没有重排或启动")
        old = read(JOBS / jobs[0]["jobId"] / "result.json")
        ok(
            old["snapshotHash"] == result["snapshotHash"]
            and old["orderHash"] != result["orderHash"]
            and old["points"]["candidate_sha256"] != result["points"]["candidate_sha256"],
            "同一现场更改单据，旧点表未沿用",
        )
        if goal["change"] == "quantity":
            ok(
                result["order"]["quantity"] == goal["value"] != old["order"]["quantity"],
                "目标件数或盘数实际改变",
            )
        else:
            ok(
                requirements["first_action_ms"] == goal["value"]
                and f"execution_limit_ms={goal['value']}" in result["program"]["source"],
                "新增时限写入编译源",
            )
    journal = lines(folder / "runtime.jsonl")
    if mode == "B":
        actor = w["actor"]
        obs = next(e for e in events if e.get("block", {}).get("kind") == "devices")
        bind = next(
            e for e in invocations if e["tool"] == "plan_create" and e.get("args", {}).get("actor") == actor
        )
        ok(
            obs["seq"] < bind["seq"]
            and "scene_inspect" in calls(events)
            and any(v.get("actor") == actor for v in obs["block"]["rows"]),
            "先读现场再选择观测内设备",
        )
        ok(
            requirements["required_actor"] == actor
            and any(t["actor"] == actor for s in result["steps"] for t in s["transitions"]),
            "模型选择成为实际工步设备约束",
        )
        mapping = read(folder / "call-map.json")
        ok(
            any(
                e["type"] == "submit"
                and (e.get("actor") == actor or mapping.get(e.get("node"), {}).get("actor") == actor)
                for e in journal
            ),
            "实际运行向所选设备发出动作请求",
        )
        if requirements.get("delivery_targets"):
            a, b = (requirements["delivery_targets"][name] for name in ("A", "B"))
            ok(
                a != b and [a, b] == [bind["args"][k].split(".")[0] + ".exit" for k in ("outletA", "outletB")],
                "不同分支采用模型选择的实际出口",
            )
    if c["sceneId"] in ("S01", "W05"):
        items = next(
            v["items"] for v in read(folder / "task-spec.json")["all"] if v["kind"] == "category_deliveries"
        )
        targets = requirements["delivery_targets"] if split else {"A": "C4.exit", "B": "C3.exit"}
        ok(
            len(items) == goal["total"]
            and {x["category"] for x in items} == {"A", "B"}
            and all(x["target"] == targets[x["category"]] for x in items),
            "分类物料逐件对应实际指定或选定的出口",
        )
    if "slots" in goal or c["sceneId"] == "W03":
        criteria = {x["kind"]: x for x in read(folder / "task-spec.json")["all"]}
        slots = goal.get("slots", ["STORE.slot1", "STORE.slot6", "STORE.slot11"])
        ok(
            [x["slot"] for x in criteria["stored_before_retrieved"]["items"]] == slots,
            "按原单列层顺序核对全部货位",
        )
    grants = [e["approval"] for e in events if e.get("approval")]
    pair_count = 2 if mode == "E" else 1
    ok(
        [g["state"] for g in grants] == ["pending", "claimed"] * pair_count
        and len({g["id"] for g in grants}) == pair_count
        and all(grants[n]["id"] == grants[n + 1]["id"] for n in range(0, len(grants), 2)),
        "启动许可逐版单次消费",
    )
    ok(
        [g["jobId"] for g in grants[::2]] == [j["jobId"] for j in jobs if j["status"] == "ready"],
        "只确认本次已编译版本",
    )
    trace = [e["report"] for e in events if "report" in e]
    recovery = None
    if mode == "E":
        failure = w["failure"]
        old = JOBS / jobs[-2]["jobId"]
        original = read(old / "result.json")
        before = lines(old / "runtime.jsonl")
        ok(
            len(sent) == 2
            and starts[1]["type"] == "runtime.failure"
            and sent[1]["failureRun"] == failure["runId"]
            and any(
                e["seq"] < starts[1]["seq"] and e.get("report", {}).get("status") == "failed" for e in events
            ),
            "故障回执自动触发后续回合，无用户修复指令",
        )
        ok(
            failure["resourcesReleased"]
            and not failure["delivered"]
            and not failure["verified"]
            and before[-1]["type"] == "stop"
            and any(r["type"] == "fault" for r in before)
            and all(
                r["runId"] == failure["runId"] and r["programHash"] == original["program"]["hash"]
                for r in before
            ),
            "旧程序确实报错、受控停下且零交付",
        )
        auto = calls(turn(1))
        ok(
            auto.index("runtime_diagnose") < auto.index("program_revise") < auto.index("request_confirmation"),
            "模型按诊断证据修订并重新申请许可",
        )
        patch = next(
            e["args"] for e in invocations if e["tool"] == "program_revise" and e["turnId"] == sent[1]["turnId"]
        )
        bound = read(old / "execution-bound.json")
        ok(
            patch["strategy"] == "restore_contract"
            and patch["node"] == bound["node"]
            and patch["node"] in failure["fault"]
            and bound["effectiveMs"] == 1
            and patch["reason"].strip(),
            "动作编号与时限证据一致",
        )
        ok(
            original["program"]["hash"] != result["program"]["hash"]
            and original["program"]["source"].replace(", execution_limit_ms=1)", ")", 1)
            == result["program"]["source"]
            and original["compiled"]["goalHash"] == result["compiled"]["goalHash"]
            and original["points"] == result["points"]
            and original["orderHash"] == result["orderHash"]
            and original["snapshotHash"] == result["snapshotHash"],
            "只移除故障节点的临时覆盖，原约束和验收不变",
        )
        ok(
            failure["runId"] != w["runId"] and grants[2]["replaces"]["runId"] == failure["runId"],
            "修订后另建运行编号",
        )
        fault = physical(trial, old.name, True)
        ok(
            fault["sourceHash"] == failure["programHash"]
            and fault["ticks"] == failure["tick"]
            and patch["node"] in fault["error"],
            "独立重放复现同一故障位置与停止步",
        )
        recovery = {"failure": failure, "reproducedRun": fault["runId"], "patch": patch, "oldJobId": old.name}
    ok(
        len({e["runId"] for e in trace}) == pair_count
        and trace[-1].get("verified") is True
        and trace[-1]["jobId"] == final_id
        and trace[-1]["programHash"] == w["sourceHash"],
        "助手收到本次独立的终态回执",
    )
    ok(
        len(journal) == w["events"] == len({x["eventId"] for x in journal})
        and [x["seq"] for x in journal] == list(range(1, len(journal) + 1))
        and journal[-1]["type"] == "accept"
        and journal[-1]["level"] == "info"
        and all(x["runId"] == w["runId"] and x["programHash"] == w["sourceHash"] for x in journal),
        "浏览器终端无重号、串版或缺失",
    )
    subjects = [x["material"] for x in journal if x["type"] == "delivery"]
    ok(
        len(set(subjects)) == len(subjects) == goal["total"] == trace[-1]["delivered"] == trace[-1]["total"]
        and trace[-1]["unit"] == goal["unit"],
        "交付身份、单位和数量满足独立预期",
    )
    replay = physical(trial, final_id)
    ok(
        replay["runId"] != w["runId"]
        and replay["sourceHash"] == w["sourceHash"]
        and replay["ticks"] == w["tick"]
        and replay["delivered"] == goal["total"]
        and replay["unit"] == goal["unit"],
        "新物理世界复验同版、同仿真步与交付",
    )
    return {
        "checks": facts,
        "outcome": "verified",
        "replay": replay,
        "recovery": recovery,
        "journal": digest((folder / "runtime.jsonl").read_bytes()),
    }


def main():
    check(re.fullmatch("autonomy-019-[a-zA-Z0-9_-]+", SUITE), "请指定 019 批次")
    release = current_build()
    keys = set(filter(None, os.getenv("AC_CASES", "").split(",")))
    inputs = read(FIXTURE)["cases"]
    check(not keys.difference(c["caseId"] for c in inputs), "清单外任务")
    root = ROOT / "assistant/runs" / SUITE
    ready = os.getenv("AC_READY_ONLY") == "1"
    bad = []
    ledger = [read(f) for f in (ROOT / "assistant/usage" / SUITE).glob("*.json")]
    for c in inputs:
        key = c["caseId"]
        if keys and key not in keys:
            continue
        trials = [(read(f), f.parent) for f in (root / key).glob("*/web.json")]
        candidates = [(w["start"], folder, w) for w, folder in trials if w.get("buildId") == release]
        if not candidates or not max(candidates)[2]["passed"]:
            if not ready:
                bad.append(key)
            continue
        _, trial, w = max(candidates)
        if ready and (trial / "verified.json").exists():
            continue
        try:
            if ready and not w.get("end"):
                continue
            if ready and w["modelCalls"] != sum(x.get("trialId") == trial.name for x in ledger):
                ledger = [read(f) for f in (ROOT / "assistant/usage" / SUITE).glob("*.json")]
            outcome = verify(c, trial, ledger, release)
            save(trial / "verified.json", outcome)
            print(key, outcome["outcome"], len(outcome["checks"]), flush=True)
        except Exception as e:
            print(key, "FAILED", type(e).__name__, str(e)[:230], flush=True)
            bad.append(key)
    if bad:
        raise SystemExit("未核验 " + ",".join(bad))


if __name__ == "__main__":
    main()
