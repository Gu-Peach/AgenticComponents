"""Reconstruct every first-round message and measure planning, program and runtime separately."""

from collections import Counter
from statistics import median
import math
import re

from algorithms.contracts import APPS, digest, read, require
from .planning import grade
from .author import source_text
from .transport import ROOT, USAGE, IDS, PROVIDERS, CAP, messages
from .replay import verify


def validate_call(folder, provider, scene, phase, attempt):
    c = read(folder / "call.json")
    request = read(folder / "request.json")
    n = c["number"]
    booking = read(USAGE / provider / f"{n:03}.json")
    require(
        0 < n <= CAP
        and booking["scene"] == scene == c["key"]
        and booking["stage"] == phase == c["stage"]
        and c["provider"] == provider
        and booking["attempt"] == attempt == c["attempt"],
        "BUDGET",
        "请求与账本不符",
    )
    pictures = []
    for image in request["images"]:
        require(image["name"] in ("top.png", "oblique.png"), "IMAGE", "未知视角")
        file = ROOT / "shared" / scene / "observation" / image["name"]
        require(digest(file.read_bytes()) == image["sha256"], "IMAGE", "双图内容已变更")
        pictures.append(file)
    require(len(pictures) == (2 if phase == "plan" else 0), "INPUT", "视图数量不符")
    rebuilt = messages(request["system"], request["query"], pictures)
    require(
        digest(rebuilt) == c["inputHash"] and digest(request["settings"]) == c["settingsHash"],
        "INPUT",
        "不能复现模型请求",
    )
    if c["ok"]:
        require(
            digest((folder / "response.txt").read_bytes()) == c["outputHash"], "RESPONSE", "模型输出已变化"
        )
    return c


def reason(row):
    message = str(row.get("message") or "")
    if row.get("delivered"):
        return "已交付"
    if row.get("compiled"):
        if row["stage"] == "error":
            return "运行绑定"
        if row["stage"] == "audit_failed":
            return "验收核查"
        return "运行互锁或超时"
    if row["stage"] == "api":
        return "服务请求"
    if row["stage"] == "syntax":
        return "源码语法"
    if any(s in message for s in ("Production accepts", "Scene process requires", "production 字面")):
        return "工单声明"
    if row["stage"] == "dsl":
        return "控制树语法"
    if re.search("arguments|Payload|unit|numeric|range|behavior", message, re.I):
        return "行为参数或载荷"
    if re.search("identity|symbol|field|location|bound|material", message, re.I):
        return "物料、端点或循环引用"
    return "静态校验"


def program_attempt(provider, key, attempt, call):
    f = ROOT / provider / key / "dsl" / str(attempt)
    work = ROOT / f"dsl-{attempt}" / provider / key
    row = {**read(f / "score.json"), "request": call["number"], "delivered": False}
    if call["ok"]:
        actual = source_text((f / "response.txt").read_text("utf8"))
        require(
            digest(actual.encode()) == row["sourceHash"] == digest((work / "process.py").read_bytes()),
            "SOURCE",
            "必须使用原稿源码",
        )
    if row["compiled"]:
        receipt = verify(work)
        require(receipt["sourceHash"] == row["sourceHash"], "SOURCE", "回执与模型源码不一致")
        require(
            digest(read(work / "task-spec.json"))
            == read(ROOT / "shared" / key / "ready.json")["documents"]["task-spec"],
            "GOAL",
            "验收目标变化",
        )
        row.update(
            stage=receipt["status"],
            delivered=receipt["delivered"],
            ticks=receipt.get("tick"),
            runId=receipt.get("runId"),
            amount=receipt.get("amount"),
            unit=receipt.get("unit"),
            message=receipt.get("error"),
        )
    else:
        require(not (work / "acceptance.json").exists(), "EXECUTION", "未编译不能执行")
    row["reason"] = reason(row)
    return row


def measure_case(key, provider):
    shared = ROOT / "shared" / key
    operations = read(shared / "stage1/steps.json")
    truth = read(shared / "score-key.json")
    plans = []
    programs = []
    calls = []
    for stage in ("plan", "dsl"):
        for attempt in (0, 1):
            folder = ROOT / provider / key / stage / str(attempt)
            if stage == "dsl" and key == "S06":
                require(not folder.exists(), "STOP", "净空阻断不应调用代码模型")
                continue
            if attempt == 1 and (plans[0]["valid"] if stage == "plan" else programs[0]["delivered"]):
                require(not folder.exists(), "RETRY", "已成功不应再次调用")
                continue
            call = validate_call(folder, provider, key, stage, attempt)
            calls.append(call)
            if stage == "plan":
                answer = read(folder / "answer.json")
                score = grade(answer, operations, truth)
                stored = read(folder / "score.json")
                require(
                    digest(score) == digest({k: v for k, v in stored.items() if k != "error"}),
                    "PLANNER",
                    "重审结果不一致",
                )
                score.update(
                    submitted=answer.get("quantity"),
                    requested=truth["batches"],
                    unit=read(shared / "planning.json")["unit"],
                )
                plans.append(score)
            else:
                programs.append(program_attempt(provider, key, attempt, call))
    platform = ROOT / "assisted" / provider / key
    product = read(platform / "result.json")
    require(product["usedPlannerFallback"] == (not plans[0]["valid"]), "PLAN", "平台纠错记录不符")
    if key == "S06":
        e = product["error"]
        require(
            e["code"] == "TARGET_UNREACHABLE"
            and e["material"] == "M04"
            and e["available_m"] < e["required_m"]
            and not (platform / "process.py").exists()
            and not (platform / "acceptance.json").exists(),
            "S06",
            "净空反例异常",
        )
        outcome = {"status": "blocked", "error": e}
    else:
        outcome = verify(platform)
        require(
            digest(read(platform / "task-spec.json")) == digest(read(shared / "task-spec.json")),
            "GOAL",
            "任务书不一致",
        )
        outcome["tree"] = product["compiled"]["treeHash"]
    return dict(plans=plans, programs=programs, calls=calls, assisted=outcome)


def perf(calls):
    times = [c["seconds"] for c in calls]
    return dict(
        n=len(times),
        apiOk=sum(c["ok"] for c in calls),
        totalSeconds=round(sum(times), 3),
        medianSeconds=round(median(times), 3) if times else None,
        p95Seconds=sorted(times)[math.ceil(len(times) * 0.95) - 1] if times else None,
        tokens=sum((c.get("usage") or {}).get("total_tokens") or 0 for c in calls),
        prompt=sum((c.get("usage") or {}).get("prompt_tokens") or 0 for c in calls),
        completion=sum((c.get("usage") or {}).get("completion_tokens") or 0 for c in calls),
    )


def summary(rows, provider, attempt):
    tests = [r[provider] for r in rows]
    plans = [r["plans"][min(attempt, len(r["plans"]) - 1)] for r in tests]
    dsl = [r["programs"][min(attempt, len(r["programs"]) - 1)] for r in tests if r["programs"]]
    joint = [
        r["plans"][: attempt + 1][-1]["valid"] and r["programs"][: attempt + 1][-1]["delivered"]
        for r in tests
        if r["programs"]
    ]
    return dict(
        n=len(plans),
        plan=sum(r["valid"] for r in plans),
        quantity=sum(r["quantity"] for r in plans),
        coverage=sum(r["coverage"] for r in plans),
        correctEdges=sum(r["correctEdges"] for r in plans),
        edges=sum(r["edges"] for r in plans),
        eligible=len(dsl),
        syntax=sum(d["syntax"] for d in dsl),
        parsed=sum(d["parsed"] for d in dsl),
        order=sum(d["taskMatched"] for d in dsl),
        compiled=sum(d["compiled"] for d in dsl),
        delivered=sum(d["delivered"] for d in dsl),
        joint=sum(joint),
        reasons=dict(Counter(d["reason"] for d in dsl if not d["delivered"])),
        assisted=sum(bool(r["assisted"].get("delivered")) for r in tests),
    )


def measure():
    names = {r["id"]: r["name"] for r in read(APPS / "public/scene/index.json")["entries"]}
    names.update({r["id"]: r["name"] for r in read(APPS / "public/workcells/index.json")["entries"]})
    names["casting-demo"] = "自搭缸体取放"
    rows = []
    for key in IDS:
        base = ROOT / "shared" / key
        plan = read(base / "stage1/steps.json")
        task = read(base / "tasks.json")[0]
        points = read(base / "points.json")
        row = dict(
            key=key,
            name=names[key].replace(key + "：", ""),
            order=task["instruction"],
            steps={s["id"]: s["name"] for s in plan["steps"]},
            aliases=read(base / "score-key.json")["aliases"],
            points=len(points["points"]),
            segments=len(points["segments"]),
        )
        for p in PROVIDERS:
            row[p] = measure_case(key, p)
        for stage in ("plan", "dsl"):

            def identity(p):
                return [
                    (c["inputHash"], c["settingsHash"])
                    for c in row[p]["calls"]
                    if c["stage"] == stage and not c["attempt"]
                ]

            require(identity("dashscope") == identity("llm"), "PAIR", "首轮输入与参数不同 " + key + stage)
        rows.append(row)
    totals = {}
    for provider in PROVIDERS:
        calls = [c for row in rows for c in row[provider]["calls"]]
        numbers = sorted(c["number"] for c in calls)
        ledger = sorted(int(f.stem) for f in (USAGE / provider).glob("*.json"))
        require(
            numbers == ledger == list(range(1, len(calls) + 1)) and len(calls) <= CAP,
            "COST",
            "账本与实测不一致",
        )
        models = {c.get("returnedModel") or c["model"] for c in calls}
        require(len(models) == 1, "MODEL", "模型版本不一致")
        groups = {"all": rows, "builtins": rows[:18], "custom": rows[18:19], "new": rows[19:]}
        totals[provider] = dict(
            model=models.pop(),
            usage=perf(calls),
            firstRequests=perf([c for c in calls if c["attempt"] == 0]),
            planRequests=perf([c for c in calls if not c["attempt"] and c["stage"] == "plan"]),
            dslRequests=perf([c for c in calls if not c["attempt"] and c["stage"] == "dsl"]),
            repairs=perf([c for c in calls if c["attempt"]]),
            groups={g: [summary(items, provider, n) for n in (0, 1)] for g, items in groups.items()},
        )
    physical = [
        r
        for row in rows
        for p in PROVIDERS
        for r in row[p]["programs"] + [row[p]["assisted"]]
        if r.get("runId")
    ]
    require(len(physical) == len({r["runId"] for r in physical}), "RUN", "运行 ID 不能重复")
    return {"schema": "full-scene-comparison/1", "providers": totals, "cases": rows}
