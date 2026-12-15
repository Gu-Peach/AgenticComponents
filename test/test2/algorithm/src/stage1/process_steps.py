"""阶段一工步规划。两份作者技能分别作系统消息，确定性检索、校验及有界修复在调用之间执行。"""

from collections import defaultdict
from copy import deepcopy

from artifact_io import fingerprint
from .agents.goal_parser import goal_input, request, validate_goals
from .agents.composer import compose_request
from .search import Search
from .symbolic import auto_compose, validate_plan

METHOD = "process-steps"
PILOT_SCENES = ("S01", "S07", "S09", "S12", "S17", "S18")
GROUPS = ("B", "C", "D", "E", "E-no-images")
SKILLS = {
    "goals": "docs/skills/parse-order-goals/SKILL.md",
    "compose": "docs/skills/compose-process-steps/SKILL.md",
}
PROPOSAL_FORMAT = """本组消融不提供空间筛选或候选路径。依据订单、完整接口目录和图片编排工步。
另给 proposals 数组，每项 {id, op, actor, subject, from_loc, to_loc}。id 自编 t 编号，subject 采用物料/载具 ID，
有类别时为“物料ID#类别”。可用动作由 operators 按执行设备列出。工步的 transition_ids 引用 proposals 编号。
source 和 deliver_exit 用同一个起止位置。停盘用 dock；source_feed 表示供料口到输送带入口。
装卸的 from_loc/to_loc 写实际交接的停靠位与供/接料位。输出 steps、order_constraints、parallel_groups、unresolved。"""


def skill_body(path):
    raw = path.read_text(encoding="utf-8-sig")
    return raw.split("\n---\n", 1)[1].strip() if raw.startswith("---\n") else raw.strip()


def neutral_sag(base):
    """模糊组按空间位置给工艺编写点分配中性编号；坐标、边和类型均复用同一次构图。"""
    graph = deepcopy(base)
    aliases = {}
    for owner in graph["devices"]:
        points = sorted(
            (p for p, v in graph["locations"].items() if v["owner"] == owner and v["origin"] == "authored"),
            key=lambda p: (graph["locations"][p]["position"], p),
        )
        for i, p in enumerate(points, 1):
            aliases[p] = f"{owner}.site{i}"

    def replace(obj):
        if isinstance(obj, list):
            return [replace(x) for x in obj]
        if isinstance(obj, dict):
            return {aliases.get(k, k): replace(v) for k, v in obj.items()}
        return aliases.get(obj, obj) if isinstance(obj, str) else obj

    graph.pop("sha256")
    graph.pop("location_aliases")
    graph = replace(graph)
    graph["point_policy"] = "neutral"
    graph["sha256"] = fingerprint(graph)
    return graph


def candidate_menu(candidates, revision):
    fields = (
        "op",
        "actor",
        "partner",
        "behavior_id",
        "subject",
        "units",
        "from_loc",
        "to_loc",
        "reach_rank",
        "evidence",
        "carrier",
    )
    if revision >= 3:
        fields += ("requires", "effects")
    return {
        "transitions": {k: {f: v[f] for f in fields if f in v} for k, v in candidates["transitions"].items()},
        **{k: candidates[k] for k in ("goal_paths", "decision_points", "implicit_subgoals")},
    }


def unfiltered_input(sag, instruction, revision):
    data = goal_input(sag, instruction, revision=revision)
    ops = {}
    for key, d in sag["devices"].items():
        choices = list(d["ops"])
        if "convey" in choices:
            choices.append("dock")
        if "source" in choices:
            choices.append("source_feed")
        if any(x in choices for x in ("transfer", "human_transfer")):
            choices.extend(("assemble", "load_slot", "unload_slot"))
        if choices:
            ops[key] = sorted(set(choices))
    return {**data, "operators": ops}


def ground_proposals(sag, goals, answer):
    """B/C 在模型返回之后才用 SAG 核验其自报转移；未登记的编号保留为错误。"""
    if not isinstance(answer, dict) or not isinstance(answer.get("proposals"), list):
        raise ValueError("无筛选对照需要 proposals 数组")
    proposals = {}
    for p in answer["proposals"]:
        if not isinstance(p, dict) or not all(
            isinstance(p.get(k), str) and p[k] for k in ("id", "op", "actor", "subject", "from_loc", "to_loc")
        ):
            raise ValueError("proposals 缺少转移身份、执行者、载荷或端点")
        if p["id"] in proposals:
            raise ValueError("重复的自报转移编号")
        proposals[p["id"]] = p

    def opkeys(op):
        return {"load_slot", "unload_slot", "assemble", op} if op in ("transfer", "human_transfer") else {op}

    proposed = {(p["op"], p["actor"], p["from_loc"], p["to_loc"]) for p in proposals.values()}
    edges = [
        e
        for e in sag["edges"]
        if any((op, e["actor"], e["from_loc"], e["to_loc"]) in proposed for op in opkeys(e["op"]))
    ]
    catalog = Search({**sag, "edges": edges}, goals, k=max(3, len(proposals))).build()
    lookup = defaultdict(list)
    fields = ("op", "actor", "subject", "from_loc", "to_loc")
    for tid, t in catalog["transitions"].items():
        lookup[tuple(t[f] for f in fields)].append(tid)
    rename = {}
    errors = []
    for pid, p in proposals.items():
        ids = lookup.get(tuple(p[f] for f in fields), [])
        if len(ids) == 1:
            rename[pid] = ids[0]
        else:
            errors.append(
                {"code": "unbound_proposal", "step": pid, "detail": "缺少唯一且有契约与几何支持的转移"}
            )
    draft = {k: v for k, v in answer.items() if k not in ("proposals", "goals_document")}
    for step in draft.get("steps", []) if isinstance(draft.get("steps"), list) else []:
        if isinstance(step, dict) and isinstance(step.get("transition_ids"), list):
            step["transition_ids"] = [
                rename.get(t, "unbound:" + str(t)) for t in step["transition_ids"] if isinstance(t, str)
            ]
    return catalog, draft, errors


def plan(sag, scene, dataset, instruction, model, prompts, group, ask, persist, *, revision=4):
    """ask 统一存证并支持恢复。每次修复只接收符号反馈，评测 IR 不在本调用接口内。"""
    if revision >= 5:
        from .joint_plan import joint_plan

        return joint_plan(
            sag, scene, dataset, instruction, model, prompts, group, ask, persist, revision=revision
        )
    data = goal_input(sag, instruction, revision=revision)
    persist("goal-input.json", data)
    if group == "B":
        system = (
            prompts["goals"]
            + "\n\n"
            + PROPOSAL_FORMAT
            + "\n返回一个对象，goals_document 中填写上述目标解析，其余字段为工步方案。"
        )
        draft = ask(
            "joint",
            compose_request(model, system, unfiltered_input(sag, instruction, revision), dataset, scene),
        )
        raw = draft.get("goals_document") if isinstance(draft, dict) else None
    else:
        raw = ask("goal-parser", request(model, prompts["goals"], data))
    goal_repairs = 0
    try:
        goals = validate_goals(
            raw, sag, instruction, allow_unknown_count=revision >= 2, require_group_manifest=revision >= 4
        )
    except ValueError as exc:
        if revision < 2 or group not in ("E", "E-no-images"):
            raise
        feedback = {"code": "invalid_goal_document", "detail": str(exc)}
        persist("goal-feedback.json", feedback)
        raw = ask(
            "goal-repair-1",
            request(model, prompts["goals"], {**data, "previous_goals": raw, "repair_feedback": feedback}),
        )
        goal_repairs = 1
        goals = validate_goals(raw, sag, instruction, require_group_manifest=revision >= 4)
    persist("goals.json", goals)
    extra = []
    if group in ("B", "C"):
        if group == "C":
            draft = ask(
                "composer",
                compose_request(
                    model,
                    PROPOSAL_FORMAT,
                    {**unfiltered_input(sag, instruction, revision), "goals": goals},
                    dataset,
                    scene,
                ),
            )
        candidates, draft, extra = ground_proposals(sag, goals, deepcopy(draft))
    else:
        candidates = Search(sag, goals, batch_cost=revision >= 2).build()
    persist("candidates.json", candidates)
    menu = {
        "instruction": instruction,
        "goals": goals,
        "candidates": candidate_menu(candidates, revision),
        "output_notes": "goal_paths 各项是从起始到目标的完整备选路径，选取一条即可。多个目标共用的 t 编号只使用一次。"
        "每步只处理一种载荷，装卸所需的停盘及取工具各自成步。目标缺少候选时写入 unresolved。"
        "repeat 写 per_batch，转移中的 units 给出每批件数。",
    }
    choices = any(len(p) > 1 for p in candidates["goal_paths"].values())
    if group not in ("B", "C"):
        if choices:
            draft = ask(
                "composer",
                compose_request(
                    model, prompts["compose"], menu, dataset, scene, images=group != "E-no-images"
                ),
            )
        else:
            draft = auto_compose(candidates, goals)
    budget = 2 - goal_repairs
    for iteration in range(budget + 1):
        persist(f"draft-{iteration}.json", draft)
        result, route = validate_plan(draft, goals, candidates, sag, require_group_manifest=revision >= 4)
        if extra:
            result["errors"].extend(extra)
            result["valid"] = False
        persist(f"check-{iteration}.json", {"valid": result["valid"], "errors": result["errors"]})
        if result["valid"] or group not in ("E", "E-no-images") or iteration == budget or not choices:
            break
        absent = {gid for gid, p in candidates["goal_paths"].items() if not p}
        if absent and all(err["code"] == "unresolved" or err["step"] in absent for err in result["errors"]):
            # 不能通过重写模型答案创造不存在的转移。
            break
        feedback = {**menu, "previous_steps": draft, "repair_feedback": result["errors"]}
        draft = ask(
            f"repair-{iteration+1}",
            compose_request(
                model, prompts["compose"], feedback, dataset, scene, images=group != "E-no-images"
            ),
        )
    result.update(scene_id=sag["scene_id"], sag_sha256=sag["sha256"], repair_rounds=iteration + goal_repairs)
    return result, route
