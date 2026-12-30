"""Per-run supervisor and device brains. Model responses are proposals, never writes."""

from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from functools import lru_cache

from .reasoning import Request, accept_task, checked
from .roles import VOCAB, candidates_for_role, roles, validate_roles
from .scene import BASE, read, require
from .skills import catalog, check_candidates, get_capabilities, schema, validate_choice


def make_tasks(sim, skills):
    scene = sim.world.scene
    tasks = {}
    for name, agent in sim.agents.items():
        kind = scene.types[name].replace("_", "-")
        abilities = get_capabilities(scene, name, skills[kind])
        steps = [sim.plan[key] for key in agent.pending]
        allowed = sorted({s.op for s in steps})
        require(set(allowed) <= set(abilities), f"{name} 超出已发布能力")
        neighbors = {
            sim.plan[other].device for s in steps for other in (*sorted(s.after), *sim.links[s.key])
        }
        for step in steps:
            for k in ("source", "target", "receiver", "station"):
                device = str(step.args.get(k, "")).split(".")[0]
                if device in sim.agents:
                    neighbors.add(device)
        for group in scene.spec.get("drive_groups", {}).values():
            if name in group["members"]:
                neighbors.update(group["members"])
        if not steps:
            neighbors.add("Supervisor")
        tasks[name] = {
            "sceneInstanceId": scene.id,
            "runId": sim.opt.run_id,
            "instanceId": name,
            "planVersion": 1,
            "taskId": "T-" + name,
            "skill": kind,
            "role": "待分工",
            "subjects": list(dict.fromkeys(s.subject for s in steps if s.subject)),
            "partners": sorted(neighbors - {name}),
            "allowedActions": allowed,
            "escalateTo": "Supervisor",
            "preconditions": ["身份一致", "上游回执齐全", "当前角色获准", "资源互斥"],
            "completion": ["本工序结果已核验", "交接已结清"],
            "parameters": {
                "scope": "参与执行" if steps else "协作观察，不单独发令",
                "workCount": len(steps),
                "capabilities": abilities,
            },
        }
    return tasks


@lru_cache(maxsize=32)
def fields(kind, what, sub):
    names = read(BASE / "skills" / kind / "schemas" / (what + ".json"))["properties"][sub]["properties"]
    return dict.fromkeys(names)


def get_state(agent, step, ev, available):
    """Project the local simulated custody and material data, keeping unknown fields null."""
    sim = agent.sim
    world = sim.world
    name = agent.name
    kind = world.scene.types[name].replace("_", "-")
    scope = {
        "sceneInstanceId": world.scene.id,
        "runId": sim.opt.run_id,
        "instanceId": name,
        "planVersion": 1,
    }
    mem = agent.memory
    recent = mem.get("last") or {}
    version = len(mem["finished"])
    facts = fields(kind, "observation", "facts").copy()
    details = fields(kind, "memory", "details").copy()
    held = world.held.get(name)
    members = held if isinstance(held, list) else ([held] if held else [])
    subj = step.subject
    a = step.args
    src, tgt = a.get("source"), a.get("target")
    focus = step.tags.get("members", [subj] if subj else [])
    pid = step.tags.get("pallet") or (subj if subj in world.scene.pallets else None)
    at = getattr(world, "at", getattr(world, "boxes", {}))
    facts_data = {
        "heldMembers": members,
        "source": src,
        "target": tgt,
        "stopped": name not in sim.locks,
        "lineOwner": name,
        "subjectIds": focus,
        "controller": name,
        "group": a.get("group"),
        "pickup": src,
        "destination": tgt,
        "targetM": a.get("move_to_level"),
        "heightM": world.positions.get(name),
        "actualAngleDeg": world.angles.get(name, 0),
        "role": agent.duty["role"],
        "retainedLoad": members,
        "stationsDeg": world.scene.devices[name]
        .get("model", {})
        .get("indexing_policy", {})
        .get("stations_deg"),
        "prototype": world.scene.params[name].get("product_spec"),
        "remaining": len(agent.pending),
        "nextMember": subj,
        "branch": tgt,
        "armClear": getattr(world, "home", {}).get(name),
        "handHeld": held,
        "graspFrame": a.get("grasp"),
        "tool": a.get("tool"),
        "graspFrames": [a["grasp"]] if "grasp" in a else None,
        "positionReached": at.get(subj) == tgt if tgt and subj in at and not step.service else None,
        "sourceMembers": [m for m in focus if at.get(m) == src] if src else None,
        "requiredCount": len(focus) if a.get("material") else None,
        "workpoint": next(iter(world.scene.devices[name].get("locations", {})), None),
        "materialState": ("finished" if subj in getattr(world, "done_ops", {}) else "raw")
        if subj
        else None,
        "occupiedBy": getattr(world, "occupied", {}).get(name),
        "available": available,
        "fixtureVersion": version,
    }
    if kind == "linear-rail":
        pos = world.positions.get(name)
        if isinstance(pos, (int, float)):
            facts_data["axisPositionM"] = pos
        elif isinstance(pos, str):
            facts_data["dock"] = pos
        facts_data["limitsM"] = (
            world.scene.devices[name].get("model", {}).get("simulation", {}).get("limits_m")
        )
        facts_data["carried"] = [world.shuttle] if getattr(world, "shuttle", None) else []
    if kind == "conveyor":
        line_items = [item for item, loc in at.items() if loc == name or loc.startswith(name + ".")]
        facts_data["subjectIds"] = line_items
        capacity = world.scene.params[name].get("capacity")
        if capacity:
            facts_data["slotsFree"] = max(0, capacity - len(line_items))
        facts_data["supported"] = True if subj in line_items else None
        if step.op == "release_material" and subj in line_items:
            facts_data["positionReached"] = at[subj] == name + ".exit"
    if kind == "machine-tool":
        facts_data["occupiedBy"] = next(
            (m for m, position in at.items() if position == facts_data["workpoint"]), None
        )
        if facts_data["occupiedBy"] == subj:
            facts_data["secured"] = True
        if hasattr(world, "queue"):
            facts_data["workspaceClear"] = not any(world.held.values())
        elif hasattr(world, "home"):
            facts_data["workspaceClear"] = all(world.home.values())
    if kind == "robot-arm" and step.op == "pick_and_place" and src:
        if hasattr(world, "in_bay") and pid:
            facts_data["receiverReady"] = world.stage[pid] == "loading" and tgt not in at.values()
        if hasattr(world, "queue") and tgt == world.cfg["deposit"]:
            facts_data["receiverReady"] = not world.output
    if kind == "lift-table" and step.op == "lift_to_level":
        facts_data["clearanceOk"] = not world.hazard(step)
    if kind == "agv":
        facts_data["members"] = (
            list(world.scene.pallets)
            if subj == "stack"
            else (
                [i["material"] for i in world.scene.pallets[subj]]
                if pid
                else list(getattr(world, "stock", {}).get(subj, []))
            )
        )
    if kind == "rotary-table":
        if hasattr(world, "stage"):
            facts_data["occupiedBy"] = world.wrapper if name == "Wrap" else world.table
        elif hasattr(world, "part"):
            facts_data["occupiedBy"] = world.part
        facts_data["zoneClear"] = not world.held and all(getattr(world, "home", {}).values())
        if facts_data["occupiedBy"]:
            facts_data["secured"] = True
    facts.update({key: val for key, val in facts_data.items() if key in facts})
    memory_fields = {
        "lastProgressMs": recent.get("ms"),
        "lastGroup": recent.get("subject"),
        "confirmedTravelDeg": getattr(world, "wrapped", {}).get(subj),
        "retainedLoad": members,
        "targetDock": tgt,
        "pendingMaterial": facts_data["occupiedBy"],
    }
    details.update({key: v for key, v in memory_fields.items() if key in details})
    obs = scope | {
        "observedAtMs": sim.env.now,
        "version": version,
        "quality": "valid",
        "evidenceRefs": [ev],
        "facts": facts,
    }
    memory = scope | {
        "historyVersion": version,
        "openRequests": [],
        "lastEvidenceRefs": [recent["key"]] if recent else [],
        "details": details,
    }
    local = dict(
        lastVerified=recent,
        held=held,
        subjectLocations={m: at.get(m) for m in focus},
        pallet=pid,
        phase=getattr(world, "stage", {}).get(pid),
        pendingCount=len(agent.pending),
    )
    if pid and hasattr(world, "loaded") and isinstance(world.loaded, dict):
        local["placedCount"] = len(world.loaded[pid])
        if subj in getattr(world, "wrapped", {}):
            local["confirmedWrapDeg"] = world.wrapped[subj]
    if name.startswith("Buffer") and step.tags.get("members"):
        local["membersAtBuffer"] = [x for x in focus if at.get(x) == name]
        local["previousGroupReleased"] = not any(loc == name + ".pick" for loc in at.values())
    if name == "End" and hasattr(world, "exit"):
        local["exitOccupiedBy"] = world.exit
        local["retainAtExit"] = subj == list(world.stage)[-1]
    if kind == "material-source-station" and hasattr(world, "pads"):
        local["targetReservationConfirmed"] = available
        if name in world.pads:
            local["remainingPads"] = world.pads[name]
    if kind == "rotary-table" and hasattr(world, "slots"):
        local["fixtures"] = dict(world.slots)
        local["stations"] = world.stations
    if kind == "agv":
        local["receivedFrom"] = getattr(world, "stage", {}).get(subj)
    if kind == "machine-tool":
        local["workpoint"] = facts_data["workpoint"]
        local["observedLocation"] = at.get(subj)
    if world.scene.id == "S09" and kind in ("robot-arm", "human-operator"):
        # The same actuator that clears the bench later docks with the tool stand.
        # Keep both facts, so a coupling pose is never confused with a failed retreat.
        local["confirmedLayers"] = list(world.layers)
        local["robotHome"] = world.home[world.cfg["robot"]]
        local["currentPose"] = world.positions.get(name)
        local["toolAt"] = world.at.get(world.cfg["tool"])
        local["coupling"] = world.cfg["coupling"]
    if step.op == "pick_and_place" and pid and hasattr(world, "in_bay"):
        local["bay"] = world.in_bay.get(pid)
        first = len(world.loaded[pid])
        local["slots"] = [x["target"] for x in world.scene.pallets[pid][first : first + len(focus)]]
    return obs, memory, local


class Crew:
    def __init__(self, client, sim, workers=5):
        self.client, self.sim = client, sim
        self.skills = catalog()
        self.tasks = make_tasks(sim, self.skills)
        self.pool = ThreadPoolExecutor(max_workers=workers)
        self.base = dict(run=sim.opt.run_id, scene=sim.world.scene.id)
        self.prompt_count = Counter()
        self.serial = 0

    def context(self, agent, stage, event):
        return self.base | {
            "agent": agent,
            "stage": stage,
            "decision": agent + "/" + stage + "/" + str(event),
        }

    def record(self, agent, stage, out, **details):
        self.prompt_count[stage] += 1
        self.sim.emit("MODEL", agent, stage=stage, **out, **details)

    def onboard(self):
        scene = self.sim.world.scene
        expected = roles(scene, self.sim.plan)
        rolebook = {
            k: {
                "type": v["skill"],
                "operations": v["allowedActions"],
                "work": v["parameters"]["scope"],
                "locations": list(scene.devices[k].get("locations", {})),
            }
            for k, v in self.tasks.items()
        }
        for entry in rolebook.values():
            entry["applicable"] = candidates_for_role(entry, expected.values())
            require(entry["applicable"], "设备没有可用角色")
        req = Request(
            self.client,
            self.skills["supervisor"],
            self.context("Supervisor", "allocate", "order"),
            {
                "order": scene.spec["name"],
                "materialCount": len(scene.materials),
                "palletCount": len(scene.pallets),
                "devices": rolebook,
                "roleDictionary": {k: VOCAB[k] for k in sorted(set(expected.values()))},
            },
            "请为每个设备选取一个角色代码。依据角色字典、设备类型和工位职责。"
            "operations 为空只可为 SUPPLY(托管供料)、STORE(库存) 或 OBSERVE(其它协作)。"
            "有 @ 开头的内部操作请匹配字典中相应的操作代码，优先于其它角色。"
            "仅输出 JSON，字段 materialCount 和 palletCount 是两个整数，roles 为对象，"
            "每个实例名为键，对应值为角色字典中的大写英文代码。同角色可多人，所有实例都要列出。"
            "遵守候选表的类型与权限。operations 为空时角色取决于托管职责。非空时优先看动作、端点功能和类型，不得超出当前实例的候选范围。",
            lambda obj: validate_roles(obj, expected, scene),
            limit=2000,
            repairs=4,
        )
        result = checked(req)
        self.record("Supervisor", "allocate", result)
        jobs = []
        for dev, t in self.tasks.items():
            code = result["answer"]["roles"][dev]
            t["role"] = VOCAB[code]
            t["parameters"]["roleCode"] = code
            schema("protocols/task.schema.json").validate(t)
            self.sim.agents[dev].duty = t
            self.sim.emit(
                "TASK_ASSIGN", "Supervisor", recipient=dev, task=t, count=t["parameters"]["workCount"]
            )
            jobs.append(
                (
                    dev,
                    self.pool.submit(
                        accept_task,
                        self.client,
                        self.context(dev, "accept", t["taskId"]),
                        self.skills[t["skill"]],
                        t,
                    ),
                )
            )
        for dev, fut in jobs:
            self.record(dev, "accept", fut.result())

    def choice(self, agent, rows):
        self.serial += 1
        device = agent.name
        sk = self.skills[agent.duty["skill"]]
        ref = f"O{self.serial}"
        # Candidate handles are opaque. Only visible operations and constraints go to the model.
        pool = {}
        for j, row in enumerate(rows):
            step = agent.ready[row["id"]]
            pool[f"C{j + 1}"] = {
                "candidateId": f"C{j + 1}",
                "behavior": step.op,
                "args": step.args,
                "subject": step.subject,
                "members": step.tags.get("members"),
                "blocked": row["reason"],
                "priority": list(row["rank"]),
                "receiptRefs": sorted(step.after),
            }
        usable = check_candidates(list(pool.values()), agent.duty["allowedActions"])
        visible = {
            candidate["candidateId"]: rows[int(candidate["candidateId"][1:]) - 1]["id"]
            for candidate in usable
        }
        eligible = bool(usable)
        focus = agent.ready[next(iter(visible.values()))] if eligible else agent.ready[rows[0]["id"]]
        obs, memory, local = get_state(agent, focus, ref, eligible)
        sk.validate("observation", obs)
        sk.validate("memory", memory)
        duty = {k: agent.duty[k] for k in ("role", "taskId", "allowedActions")}
        data = {
            "assignment": duty,
            "observation": obs,
            "memory": memory,
            "local": deepcopy(local),
            "candidates": list(pool.values()),
        }
        if hasattr(self.sim.world, "queue") and device == "R1":
            data["unloadQueue"] = [q[-1] for q in sorted(self.sim.world.queue)]
            data["dispatchPolicy"] = sk.reference("s14-priority")
            data["registrationOrder"] = list(self.sim.world.scene.materials)
            data["finishedMs"] = {m: ms for ms, _, m in self.sim.world.queue}
        hazard = next((r["hazard"] for r in rows if r["hazard"]), None) if not eligible else None
        if hazard:
            data["hardLimit"] = hazard
        if sk.name == "conveyor":
            data["trigger"] = (
                "动作前。stopped=true 表示上次运动已停稳，可启动下一段。positionReached 仅在动作结束后判定。@pass 表示受托联动，当前执行段只搬到下游。"
            )
        if focus.op == "stop_conveying":
            data["trigger"] = (
                "stop_conveying 是停带收尾，允许空带停止。subject 是刚完成的交接上下文，不要求物料重新回到带面。"
            )
        if self.sim.world.scene.id in ("S14", "S17") and sk.name == "robot-arm":
            data["local"]["atHome"] = obs["facts"]["armClear"]
            obs["facts"]["armClear"] = None
            data["trigger"] = (
                "共享上下料单元允许空手连续接件。atHome 是回原点状态，作业区避让依赖本次工位，不要求每次搬运前归零。"
            )
        if focus.op in ("grip", "release"):
            data["trigger"] = "在工具架对接位核实夹具与工具归属，此步不要求机械臂处于原点。"
        if self.sim.world.scene.id == "S17" and focus.op == "pick_and_place":
            data["trigger"] = (
                "同一张板的三类切件按当前已授权次序连续分拣。atHome 只代表是否回到原点，本段从已确认的上一放置点接续，全部分拣完成后才退回。"
            )
        if focus.op == "move_to_pose" and focus.args["target"].endswith(".home"):
            data["trigger"] = (
                "本机已完成上一项作业。退臂候选的目标是回到原点，未退位本身不阻止本机撤回。"
            )

        def verify(obj):
            err = validate_choice(obj, visible, [ref], ["PROPOSE", "WAIT", "ESCALATE"])
            if err:
                return (
                    err
                    + "。action 只能是单个枚举，不能与编号拼接。申请时必须另有 candidateId 字段，等待必须另有 wakeOn 数组。"
                )
            if hazard:
                return (
                    ""
                    if obj["action"] == "ESCALATE" and obj["code"] == hazard["code"]
                    else "已知永久限制需升级，使用原始故障码"
                )
            if eligible and obj["action"] != "PROPOSE":
                return (
                    "请重新区分动作启动条件和完成条件。候选中 blocked 为空代表执行层核过本次必要前置。"
                    "已完成旧请求不必重等，上次运动停止可启动下一段。不适用的空字段不构成阻塞。"
                    "若不存在其他阻塞请立即提出合法候选。"
                )
            if not eligible and obj["action"] != "WAIT":
                return "执行层当前有未满足的前置条件，请列出重评事件"
            return ""

        request = Request(
            self.client,
            sk,
            self.context(device, "choose", ref),
            data,
            f'按当前事实选下一步。evidenceRefs 只填 ["{ref}"]。各项 receiptRefs 已核验，blocked 非空表示暂时不可执行。'
            "仿真适配器已对各候选的工位、接口、身份、前序与当前资源进行准入筛查，此轮不要求补造连续物理读数，"
            "null 表示本次未提供的辅助项。候选中的 @ 开头行为是已授权的本机内部协作。"
            "比较各项，合法且符合职责时立即申请一项，优先级数值小的在前。全部受阻时等待条件变化。"
            "永久限制 hardLimit 必须立即上报，只有普通忙碌才等待。"
            "按下面模板选择一个返回严格 JSON。替换尖括号项。action 只填单个枚举单词，不要拼接编号。"
            '{"action":"PROPOSE","candidateId":"<候选编号>","reason":"<依据>","evidenceRefs":["'
            + ref
            + '"]}'
            ' 或 {"action":"WAIT","wakeOn":["<事件>"],"reason":"<依据>","evidenceRefs":["' + ref + '"]}'
            ' 或 {"action":"ESCALATE","code":"<hardLimit.code>","reason":"<依据>","evidenceRefs":["'
            + ref
            + '"]}'
            "。依据简明15字内。",
            verify,
            topic="decision-rules",
            limit=205,
            repairs=3,
        )
        return self.pool.submit(checked, request), {
            "version": len(agent.memory["finished"]),
            "candidates": visible,
            "evidenceRefs": [ref],
            "eligible": eligible,
            "hazard": hazard["code"] if hazard else None,
        }

    def handoff(self, agent, step, record, targets):
        dev = agent.name
        ref = "R" + str(record["request"])
        sk = self.skills[agent.duty["skill"]]

        def verify(answer):
            error = validate_choice(answer, [], [ref], ["NOTIFY"])
            if not error and (answer["to"] != targets[0] or answer["messageType"] != "ACTION_COMPLETED"):
                error = "需确认本步结果，并使用本轮的已登记接收方和工步完成事件类型"
            return error

        detail = {
            "device": dev,
            "role": agent.duty["role"],
            "subject": step.subject,
            "operation": step.op,
            "condition": "执行层已按本次请求核验本工步成功",
            "facts": record["facts"],
            "receiver": targets[0],
            "otherSubscribers": targets[1:],
            "timeMs": record["ms"],
            "evidenceRefs": [ref],
        }
        return self.pool.submit(
            checked,
            Request(
                self.client,
                sk,
                self.context(dev, "notify", ref),
                deepcopy(detail),
                "仅确认本工步的已核验结果，不代表整单完成或其他工步已交接。"
                "请决定本次是否可以通知已登记的 receiver，其他订阅者由消息服务同批分发。"
                "输出单个 JSON。通知时严格按模板"
                '{"action":"NOTIFY","to":"<receiver的实例名>","messageType":"ACTION_COMPLETED",'
                '"reason":"<15字内依据>","evidenceRefs":["'
                + ref
                + '"]}。尚未核实时可 WAIT。不要附额外字段。',
                verify,
                topic="communication",
                limit=218,
                repairs=3,
            ),
        )

    def summarize(self):
        sim = self.sim
        actual = sim.world.snapshot()
        count = len(actual["delivered"])
        info = {
            "scene": sim.world.scene.id,
            "openTasks": sum(len(a.pending) for a in sim.agents.values()),
            "executed": len(sim.receipts),
            "error": sim.error,
            "held": actual["held"],
            "delivered": actual["delivered"],
            "pendingMessages": len(sim.unconfirmed),
            "locks": len(sim.locks),
            "departures": actual.get("departures", []),
        }

        def verify(obj):
            if obj.get("deliveredRecords") != count or obj.get("executed") != len(sim.receipts):
                return "逐项核对提交与交付记录条数，离开托盘另计"
            if obj.get("action") != ("ESCALATE" if sim.error else "AUDIT"):
                return "核对有无中止、错误或未结任务"
            return ""

        req = Request(
            self.client,
            self.skills["supervisor"],
            self.context("Supervisor", "review", "final"),
            info,
            "审核本次执行记录是否可转入独立验收。未结或故障选 ESCALATE，否则选 AUDIT。"
            "仅输出JSON，字段 action、executed(整数)、deliveredRecords(delivered 数组长度，"
            "不含 departures)、reason(简短理由)。不自行宣布通过。",
            verify,
            limit=256,
        )
        self.record("Supervisor", "review", checked(req))

    def close(self):
        self.pool.shutdown(wait=True)
