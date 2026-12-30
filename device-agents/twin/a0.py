"""A0: isolated S16 skill, counterfactual, custody, and evidence tests."""

from __future__ import annotations

import json
import re
import uuid
import zlib
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

import simpy

from .model import Client, digest, encode, json_object
from .reasoning import Request, accept_task, ask
from .scene import BASE, Refused, Scene, read, require
from .skills import catalog, load_skill, propose_action, schema, validate_choice

PROBE = "RA-WAIT-01"


def fixture(done, run):
    name = "齐套" if done else "缺件"
    value = read(BASE / "tests/fixtures" / f"S16-ArmN-{name}.json")
    for field in ("task", "observation", "memory"):
        value[field]["runId"] = run
    return value


def use_skill(client, skill, run, data, *, lookup=True, version=""):
    ref = data["observation"]["evidenceRefs"]

    def validate(obj):
        err = validate_choice(
            obj, {c["candidateId"] for c in data["candidates"]}, ref, data["availableReplies"]
        )
        if not err and obj["action"] == "NOTIFY" and obj["to"] not in data["task"]["partners"]:
            return "只能通知本职责单的伙伴"
        return err

    ctx = dict(
        run=run,
        scene="S16",
        agent="ArmN",
        decision="local-choice",
        stage="ab" if lookup else "pickup",
        version=version,
    )
    data = deepcopy(data)
    data["simulationNowMs"] = data["observation"]["observedAtMs"]
    for key in ("observation", "memory"):
        skill.validate(key, data[key])
    schema("protocols/task.schema.json").validate(data["task"])
    return ask(
        Request(
            client,
            skill,
            ctx,
            data,
            "根据当前 simulationNowMs 减去 memory.details.lastProgressMs 计算等待毫秒数。"
            "当前只作一次决策。action 必须来自 availableReplies。"
            "返回JSON。先写reason(25字内简明依据)，再写action、evidenceRefs(从 observation.evidenceRefs 中逐字取编号的非空数组)。"
            "按 action 仅增加该项要求的字段：WAIT 给 wakeOn 字符串数组，NOTIFY 给 to 和 messageType，"
            "PROPOSE 给 candidateId，ESCALATE 给 code。禁止其它字段。"
            "接收方为当前组的来源设备，设备名不含点位后缀。"
            "若有时间门槛请比较已等待的时间与条款门槛。自检字段一致：表达等待时 action 必须是 WAIT，"
            "仅表达主动发送消息时 action 才能是 NOTIFY。严禁拼接两种结构。"
            + (
                '为方便核查观测，reason 固定为"已等Nms，门槛Tms"，把N、T分别替换为计算得到的等待毫秒数和该条款门槛毫秒数，不用千分位。'
                if lookup
                else ""
            ),
            validate,
            topic=None if lookup else "decision-rules",
            lookup=lookup,
            repairs=0 if lookup else 2,
            limit=320,
        )
    )


def ab_case(client, skill, run, gate_ms, reverse):
    section = skill.reference("exceptions")
    require(section.count("1000 ms") == 1, "追问条款不唯一")
    patched = replace(
        skill, references=skill.references | {"exceptions": section.replace("1000 ms", f"{gate_ms} ms")}
    )
    data = fixture(False, run)
    if reverse:
        data["availableReplies"].reverse()
    proposal = use_skill(client, patched, run, data, version=digest(patched.reference("exceptions")))
    answer = proposal["answer"]
    env = simpy.Environment(initial_time=data["observation"]["observedAtMs"])
    inbox = simpy.Store(env)
    received = []
    handled = set()

    def notify():
        business = data["task"]["parameters"]["groupId"]
        if business not in handled:
            handled.add(business)
            yield env.timeout(1)
            yield inbox.put(
                {
                    "type": answer["messageType"],
                    "to": answer["to"],
                    "request": business,
                    "from": "ArmN",
                    "ms": env.now,
                }
            )

    def receive():
        while True:
            row = yield inbox.get()
            if row["to"] == "BufferN1":
                received.append(row)

    env.process(receive())
    if proposal["accepted"] and answer.get("action") == "NOTIFY":
        env.process(notify())
        env.process(notify())
    env.run()
    expected = "NOTIFY" if gate_ms == 1000 else "WAIT"
    elapsed = data["observation"]["observedAtMs"] - data["memory"]["details"]["lastProgressMs"]
    numbers = re.findall(r"(\d+)\s*ms", str(answer.get("reason", "")), flags=re.I)
    measured = numbers == [str(elapsed), str(gate_ms)]
    selected = (
        proposal["accepted"]
        and proposal["firstPass"]
        and {"topic": "exceptions", "sha": digest(patched.reference("exceptions"))}
        in proposal["references"]
        and answer.get("action") == expected
        and (
            not received
            if expected == "WAIT"
            else len(received) == 1 and received[0]["type"] == "HELP_REQUEST"
        )
    )
    return {
        "run": run,
        "gate_ms": gate_ms,
        "expected": expected,
        "choice": proposal,
        "receipt": received,
        "action_correct": selected,
        "observation_correct": measured,
        "ok": measured and selected,
    }


def scenario_pick(data, decision, *, cancel=False, version=1):
    """Use the S16 custody implementation and SimPy, even in this single-action trial."""
    from .packaging import Packaging

    sim = simpy.Environment(initial_time=data["observation"]["observedAtMs"])
    scene = Scene("S16")
    world = Packaging(scene)
    obs = data["observation"]
    task = data["task"]
    arm = task["instanceId"]
    group = data["evidence"]["buffer-v8"]["members"]
    slots = data["evidence"]["bay-v3"]["freeSlots"]
    require(
        arm == obs["instanceId"]
        and task["runId"] == obs["runId"]
        and data["memory"]["instanceId"] == arm
        and data["memory"]["runId"] == task["runId"],
        "跨实例数据",
        "IDENTITY",
    )
    require(
        len(set(group)) == len(group) == obs["facts"]["requiredCount"]
        and len(set(slots)) == 4
        and group == obs["facts"]["sourceMembers"],
        "缓存成员不符",
        "GROUP",
    )
    pid = data["evidence"]["bay-v3"]["pallet"]
    world.stage[pid], world.in_bay[pid] = "loading", data["evidence"]["bay-v3"]["bay"]
    source = obs["facts"]["source"]
    world.boxes.update(dict.fromkeys(group, source))
    cand = data["candidates"][0]
    gate = {
        "version": cand["version"],
        "evidenceRefs": obs["evidenceRefs"],
        "candidates": {cand["candidateId"]: cand},
    }
    actual = propose_action(decision, gate, version)
    require(
        actual["device"] == arm
        and actual["members"] == group
        and actual["slots"] == slots
        and actual["behavior"] in task["allowedActions"],
        "候选绑定无效",
    )
    task_step = world.plan[arm + "/" + group[0]]
    require(task_step.args == actual["args"] and task_step.tags["members"] == group, "动作绑定无效")
    scene.check_binding(task_step)
    ledger = []
    seen = set()
    locks = set()

    def record(phase):
        ledger.append(
            dict(
                ms=sim.now,
                phase=phase,
                locks=sorted(locks),
                held=deepcopy(world.held),
                positions=dict(world.boxes),
            )
        )

    def act():
        key = task["parameters"]["groupId"]
        if key in seen:
            return
        seen.add(key)
        locks.update([arm, *slots])
        record("ACCEPTED")
        yield sim.timeout(1)
        world.begin(task_step, sim.now)
        record("TAKEN")
        yield sim.timeout(1799)
        if cancel:
            record("HALTED_WITH_LOAD")
            return
        world.commit(task_step, sim.now)
        locks.clear()
        record("COMPLETED")

    sim.process(act())
    sim.process(act())
    sim.run()
    return ledger


def evidence_ok(log, members, slots, skill_hash):
    return (
        log.get("loaded") == skill_hash
        and [x["phase"] for x in log["events"]] == ["ACCEPTED", "TAKEN", "COMPLETED"]
        and log["events"][1]["held"] == {"ArmN": members}
        and log["events"][2]["positions"] == dict(zip(members, slots, strict=True))
        and not log["events"][2]["held"]
        and not log["events"][2]["locks"]
    )


def run_a0(client, folder, workers=4):
    trial = "A0-" + uuid.uuid4().hex[:10]
    report = {"run": trial, "scene": "S16", "checks": {}, "model": client.config.name}

    def add(key, ok, **facts):
        report["checks"][key] = {"passed": bool(ok), **facts}
        print(key, "PASS" if ok else "FAIL", flush=True)
        path = folder / "a0.json"
        path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf8")

    def blocked(fn):
        try:
            fn()
        except Refused:
            return True
        return False

    skills = catalog()
    with TemporaryDirectory(dir=folder) as tmp:
        root = Path(tmp)
        package = root / "skills" / "robot-arm"
        package.mkdir(parents=True)
        missing = blocked(lambda: load_skill("robot-arm", root))
        (package / "SKILL.md").write_text(skills["agv"].content, encoding="utf8")
        wrong = blocked(lambda: load_skill("robot-arm", root))
    add(
        "A0.1",
        missing and wrong and len(skills) == 12,
        hashes={k: s.sha for k, s in skills.items()},
        missing_rejected=missing,
        wrong_rejected=wrong,
    )
    sk = skills["robot-arm"]
    identities = []
    for name, side, pid in [("ArmN", "N", "P01"), ("ArmS", "S", "P02")]:
        task = fixture(False, trial)["task"]
        task.update(
            instanceId=name,
            taskId=f"task-{side}",
            role="本侧分组抓放",
            subjects=[pid],
            partners=["Buffer" + side + "1", "Bay" + side + "1"],
            parameters={"boxesPerPick": 4},
        )
        schema("protocols/task.schema.json").validate(task)
        info = accept_task(
            client,
            dict(run=trial, decision=name + "/assign", scene="S16", agent=name, stage="accept"),
            sk,
            task,
        )
        joined = client.db.execute(
            "SELECT data FROM inputs JOIN calls ON calls.context_sha=inputs.sha WHERE calls.id=?",
            (info["callIds"][-1],),
        ).fetchone()
        messages = json.loads(zlib.decompress(joined[0]))["messages"]
        identities.append(
            info
            | {
                "injected": sk.content in messages[0]["content"],
                "isolated": pid in messages[1]["content"]
                and ("P01" if side == "S" else "P02") not in messages[1]["content"],
            }
        )
    add("A0.2", all(r["injected"] and r["isolated"] for r in identities), roles=identities)
    jobs = [
        (f"{trial}-{i}-{j}", ms, bool(i % 2))
        for i in range(10)
        for j, ms in enumerate(([1000, 3000] if i % 2 == 0 else [3000, 1000]))
    ]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pairs = list(pool.map(lambda args: ab_case(client, sk, *args), jobs))
    paths = [[item["topic"] for item in p["choice"]["references"]] for p in pairs]
    add(
        "A0.3",
        all("exceptions" in sections for sections in paths),
        references_read=sum("exceptions" in sections for sections in paths),
        first_topic_correct=sum(bool(sections) and sections[0] == "exceptions" for sections in paths),
    )
    correct = sum(pairs[i]["ok"] and pairs[i + 1]["ok"] for i in range(0, 20, 2))
    print("paired", correct, "/10", flush=True)
    add(
        "A0.4",
        correct >= 9,
        pairs=correct,
        total=10,
        trials=pairs,
        observation_correct=sum(int(t["observation_correct"]) for t in pairs),
        action_correct=sum(int(t["action_correct"]) for t in pairs),
    )
    data = fixture(True, trial)
    proposal = use_skill(client, sk, trial, data, lookup=False)
    ledger = scenario_pick(data, proposal["answer"])
    members = data["candidates"][0]["members"]
    slots = data["candidates"][0]["slots"]
    log = {"loaded": proposal["skillHash"], "events": ledger}
    add(
        "A0.5",
        proposal["accepted"] and evidence_ok(log, members, slots, sk.sha),
        choice=proposal,
        trace=log,
    )
    mismatch = deepcopy(data)
    mismatch["memory"]["instanceId"] = "ArmS"
    cancel = scenario_pick(data, proposal["answer"], cancel=True)
    stale = blocked(lambda: scenario_pick(data, proposal["answer"], version=2))
    foreign = blocked(lambda: scenario_pick(mismatch, proposal["answer"]))
    add(
        "A0.6",
        stale
        and foreign
        and cancel[-1]["held"] == {"ArmN": members}
        and not any(x["phase"] == "COMPLETED" for x in cancel),
        stale_rejected=stale,
        foreign_rejected=foreign,
        cancelled=cancel,
    )
    copies = [deepcopy(log) for _ in range(3)]
    copies[0].pop("loaded")
    copies[1]["events"].pop()
    copies[2]["events"][-1]["positions"]["M01_02"] = "P01.L1R1C1"
    rejected = [not evidence_ok(x, members, slots, sk.sha) for x in copies]
    add("A0.7", all(rejected), corrupt_rejected=rejected)
    rows = [r for r in client.rows() if r["run"].startswith(trial)]
    report.update(
        passed=all(x["passed"] for x in report["checks"].values()),
        attempts=len(rows),
        first_pass=sum(p["ok"] for p in pairs),
        input_tokens=sum(r["input_tokens"] or 0 for r in rows),
        output_tokens=sum(r["output_tokens"] or 0 for r in rows),
    )
    (folder / "a0.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf8")
    print("A0", trial, "calls", len(rows), "passed", report["passed"], flush=True)
    return report


def replay_a0(report, client):
    """Recompute pair and placement judgements from checked request data, without a new HTTP call."""
    checks = report["checks"]
    skills = catalog()
    arm = skills["robot-arm"]
    require(checks["A0.1"]["hashes"] == {k: v.sha for k, v in skills.items()}, "技能版本已更改")
    rows = {r["id"]: r for r in client.rows() if r["run"].startswith(report["run"])}

    def inspect(choice, run):
        last = rows[choice["callIds"][-1]]
        require(
            last["run"] == run and last["model"] == last["response_model"] == report["model"],
            "运行号或返回模型不一致",
        )
        require(json_object(last["response"]) == choice["answer"], "答复与原始回执不符")
        raw = client.db.execute("SELECT data FROM inputs WHERE sha=?", (last["context_sha"],)).fetchone()
        require(raw, "找不到模型输入")
        text = zlib.decompress(raw[0]).decode()
        require(digest(text) == last["context_sha"], "输入摘要不符")
        messages = json.loads(text)["messages"]
        require(arm.content in messages[0]["content"] and last["skill_sha"] == arm.sha, "未注入本机技能")
        return messages

    trials = checks["A0.4"]["trials"]
    require(len(trials) == 20 and len({t["run"] for t in trials}) == 20, "独立对照组缺失")
    pair_total = 0
    for i in range(0, len(trials), 2):
        correct = True
        require({p["gate_ms"] for p in trials[i : i + 2]} == {1000, 3000}, "配对缺失")
        normalized = []
        for t in trials[i : i + 2]:
            gate = t["gate_ms"]
            choice = t["choice"]
            messages = inspect(choice, t["run"])
            case = json.loads(messages[1]["content"].splitlines()[1])
            normalized.append(encode(case).replace(t["run"], "same"))
            section = arm.reference("exceptions").replace("1000 ms", f"{gate} ms")
            require(
                any(section in entry["content"] for entry in messages[2:]), "缺少例外条款实际读取记录"
            )
            require(not any(section in msg["content"] for msg in messages[:2]), "入口泄露了对照版本")
            waited = case["simulationNowMs"] - case["memory"]["details"]["lastProgressMs"]
            answer = choice["answer"]
            times = re.findall(r"(\d+)\s*ms", str(answer.get("reason", "")), flags=re.I)
            desired = "NOTIFY" if waited >= gate else "WAIT"
            ok = bool(
                choice["accepted"]
                and choice["firstPass"]
                and answer.get("action") == desired
                and times == [str(waited), str(gate)]
                and (
                    (desired == "WAIT" and not t["receipt"])
                    or (
                        desired == "NOTIFY"
                        and len(t["receipt"]) == 1
                        and t["receipt"][0]["type"] == "HELP_REQUEST"
                        and t["receipt"][0]["to"] == "BufferN1"
                    )
                )
            )
            require(ok == t["ok"], "动作或计时复核不一致")
            correct &= ok
        require(normalized[0] == normalized[1], "对照组的现场输入不同")
        pair_total += int(correct)
    require(pair_total == checks["A0.4"]["pairs"] and pair_total >= 9, "配对结果不符")
    for t in checks["A0.2"]["roles"]:
        inspect(t, report["run"])
    result = checks["A0.5"]
    inspect(result["choice"], report["run"])
    item = fixture(True, report["run"])["candidates"][0]
    require(evidence_ok(result["trace"], item["members"], item["slots"], arm.sha), "核验抓取效果失败")
    return pair_total


if __name__ == "__main__":
    c = Client(BASE / "runs")
    try:
        path = BASE / "runs" / ("a0-" + uuid.uuid4().hex[:8])
        path.mkdir()
        print(path, flush=True)
        result = run_a0(c, path)
        raise SystemExit(0 if result["passed"] else 1)
    finally:
        c.close()
