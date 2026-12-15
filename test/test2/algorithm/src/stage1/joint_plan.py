"""把订单语义、联合路径候选和双图编排串联；用相同的状态机核验每条周期分支。"""

from collections import Counter
from graphlib import TopologicalSorter
from artifact_io import fingerprint
from .agents.composer import compose_request
from .agents.order_intent import parse_intent
from .carrier_planning import carrier_templates
from .inventory_planning import warehouse, cut_and_store, row_loading
from .obligations import WorkOrder
from .order_audit import audit_order
from .routing import MissingPath
from .batch_execution import replay_batches
from .route_schema import validate_device_route
from .symbolic import validate_plan
from .workcells import assembly, rotary_work, machining, handoff


def templates_for(sag, intent):
    """动作选择来自订单解析。领域算子只按物料状态、机构能力和业务约束适用。"""
    ops = set(intent["operations"])
    if "cut" in ops:
        orders = cut_and_store(sag, intent)
    elif "push" in ops:
        orders = row_loading(sag, intent)
    elif "store" in ops:
        orders = warehouse(sag, intent)
    elif intent["product"] in sag["carriers"]:
        if "wrap" in ops or intent["rules"].get("two_sides"):
            from .packaging import packing_templates

            orders = packing_templates(sag, intent)
        else:
            orders = carrier_templates(sag, intent)
    elif "machine" in ops:
        orders = machining(sag, intent)
    else:
        work = WorkOrder(sag, intent)
        if "assemble" in ops:
            assembly(work)
        elif "index" in ops or "return_source" in ops:
            rotary_work(work)
        elif "handoff" in ops or "invert" in ops:
            handoff(work)
        else:
            raise MissingPath("订单没有适用的生产动作，需核对交付物和工艺能力")
        orders = [work]
    return [w.finish() for w in orders]


def prefix(i, n):
    return f"b{i+1}_" if n > 1 else ""


def choice_menu(intent, templates, *, share_intakes=False):
    roles = []
    shared = {}
    copies = {}
    for i, t in enumerate(templates):
        tag = prefix(i, len(templates))
        for task in t["candidates"]["obligations"].values():
            if (
                share_intakes
                and task["repeat"] == "once_per_order"
                and not task["after"]
                and len(task["choices"]) == 1
            ):
                key = fingerprint(
                    [t["candidates"]["transitions"][k] for k in task["choices"][0]["transition_ids"]]
                )
                sid = tag + task["id"]
                prev = shared.setdefault(key, sid)
                if prev != sid:
                    copies[sid] = tag + task["choices"][0]["id"]
                    continue
            options = []
            for choice in task["choices"]:
                actions = [t["candidates"]["transitions"][x] for x in choice["transition_ids"]]
                options.append(
                    {
                        "id": tag + choice["id"],
                        "variant": choice["variant"],
                        "devices": choice["devices"],
                        "from": choice["from"],
                        "to": choice["to"],
                        "actions": choice["actions"],
                        "cost": choice["cost"],
                        "evidence": list(dict.fromkeys(a["evidence"] for a in actions)),
                    }
                )
            roles.append(
                {
                    "id": tag + task["id"],
                    "role": task["name"],
                    "lot": task["subject"],
                    "quantity": task["quantity"],
                    "scope": task["repeat"],
                    "choice_group": tag + task["choice_group"] if task["choice_group"] else None,
                    "choices": options,
                }
            )
    # 按载荷陈列，不把依赖排序当作提示词答案。模型选择分配和优先顺序，程序补足因果。
    return {
        **({"shared_copies": copies} if copies else {}),
        "protocol": "step-choices/2",
        "instruction": intent["instruction"],
        "batches": intent["batches"],
        "operations": intent["operations"],
        "lots": intent["lots"],
        "constraints": intent["rules"],
        "destinations": intent["destinations"],
        "candidates": sorted(roles, key=lambda r: r["lot"]),
    }


def decision_menu(menu):
    """同一个资源分配只选一次。展示所有分支的起止点，避免跨组拼接不可兼容的工步。"""
    steps = {}
    decisions = {}
    for row in menu["candidates"]:
        sid = row["id"]
        steps[sid] = {k: row[k] for k in ("role", "lot", "quantity", "scope")}
        if len(row["choices"]) == 1:
            steps[sid]["devices"] = row["choices"][0]["devices"]
            continue
        group = row["choice_group"] or "select_" + sid
        steps[sid]["decision"] = group
        table = decisions.setdefault(group, {})
        for path in row["choices"]:
            option = table.setdefault("v" + str(path["variant"]), {"cost": 0, "routes": []})
            option["cost"] = round(option["cost"] + path["cost"], 3)
            option["routes"].append([sid, path["devices"], path["from"], path["to"]])
    return {
        **{k: v for k, v in menu.items() if k not in ("candidates", "shared_copies")},
        "steps": steps,
        "decisions": decisions,
    }


def expand_decisions(menu, answer):
    """固定步骤也必须出现在模型编排中；丢步、重复和越界请求均退回同一轮修复。"""
    if not isinstance(answer, dict) or not isinstance(answer.get("choices"), dict):
        raise ValueError("choices 应为决策到候选的对象")
    rows = {row["id"]: row for row in menu["candidates"]}
    order = answer.get("sequence")
    if (
        not isinstance(order, list)
        or not all(isinstance(k, str) for k in order)
        or Counter(order) != Counter(rows.keys())
    ):
        raise ValueError("sequence 须恰好含这些工步各一次：" + ", ".join(rows))
    picks = answer["choices"]
    if set(picks) != set(decision_menu(menu)["decisions"]):
        raise ValueError("choices 的键应与 decisions 一致")
    steps = []
    for sid in order:
        row = rows[sid]
        group = row["choice_group"] or "select_" + sid
        variant = picks.get(group, "v1")
        choice = next((p for p in row["choices"] if variant == "v" + str(p["variant"])), None)
        if not choice:
            raise ValueError(f"{group} 未提供 {variant}")
        rationale = answer.get("rationale", {})
        steps.append(
            {
                "id": sid,
                "choice": choice["id"],
                "rationale": rationale.get(group, "") if isinstance(rationale, dict) else "",
            }
        )
    for sid, choice in menu.get("shared_copies", {}).items():
        steps.append({"id": sid, "choice": choice, "rationale": "复用同一整单前置"})
    return {"steps": steps, "unresolved": answer.get("unresolved", [])}


def compile_choices(answer, templates):
    if not isinstance(answer, dict) or not isinstance(answer.get("steps"), list):
        raise ValueError("编排需要 steps 数组")
    selection = {}
    for step in answer["steps"]:
        if (
            not isinstance(step, dict)
            or not isinstance(step.get("id"), str)
            or not isinstance(step.get("choice"), str)
        ):
            raise ValueError("每个工步须引用 id 和 choice")
        if step["id"] in selection:
            raise ValueError(f"工步 {step['id']} 重复")
        selection[step["id"]] = step
    gaps = answer.get("unresolved", [])
    if not isinstance(gaps, list) or not all(isinstance(v, str) for v in gaps):
        raise ValueError("unresolved 只允许文字数组")
    known = set()
    drafts = []
    for i, t in enumerate(templates):
        tag = prefix(i, len(templates))
        tasks = t["candidates"]["obligations"]
        variants = {}
        rows = {}
        for sid, task in tasks.items():
            key = tag + sid
            known.add(key)
            if key not in selection:
                raise ValueError(f"缺少必需工步 {key} {task['name']}")
            chosen = selection[key]
            choice = next((o for o in task["choices"] if tag + o["id"] == chosen["choice"]), None)
            if not choice:
                raise ValueError(f"{key} 选了未登记路径 {chosen['choice']}")
            group = task["choice_group"]
            if group and variants.setdefault(group, choice["variant"]) != choice["variant"]:
                raise ValueError(f"{key} 必须和 {group} 其他工步选择同一 variant")
            rows[sid] = {
                "id": sid,
                "goal_ids": [task["goal"]],
                "subject": task["subject"],
                "name": task["name"],
                "transition_ids": choice["transition_ids"],
                "repeat": task["repeat"],
                "rationale": chosen.get("rationale", ""),
            }
        ordering = [{"before": a, "after": s} for s, row in tasks.items() for a in row["after"]]
        graph = TopologicalSorter({s: task["after"] for s, task in tasks.items()})
        graph.prepare()
        steps = []
        priority = {s: i for i, s in enumerate(selection)}
        while graph.is_active():
            ready = graph.get_ready()
            steps.extend(rows[s] for s in sorted(ready, key=lambda v: priority[tag + v]))
            graph.done(*ready)
        drafts.append(
            {
                "steps": steps,
                "order_constraints": ordering,
                "parallel_groups": t["candidates"]["parallel_groups"],
                "unresolved": gaps,
            }
        )
    if set(selection) - known:
        raise ValueError("未知工步 " + str(sorted(set(selection) - known)))
    return drafts


def merge_shared_intakes(result, routes):
    """双侧模板使用同一垛来料，整单前置在输出图和计数中只出现一次。"""
    registered = {}
    aliases = {}
    for step in result["steps"]:
        if step["repeat"] != "once_per_order" or step["after"]:
            continue
        signature = fingerprint([{k: v for k, v in t.items() if k != "id"} for t in step["transitions"]])
        sid = step["id"]
        previous = registered.setdefault(signature, sid)
        for gid in step["goal_ids"]:
            if previous != sid:
                result["goal_counts"].pop(gid)
                result["goal_coverage"].pop(gid)
            else:
                amount = result["goal_counts"][gid]["per_batch"]
                result["goal_counts"][gid] = {"per_batch": None, "total": amount, "scope": "once_per_order"}
        if previous != sid:
            aliases[sid] = previous
    if not aliases:
        return
    for rows in (routes, result["steps"]):
        rows[:] = [s for s in rows if s["id"] not in aliases]
        for s in rows:
            s["after"] = list(dict.fromkeys(aliases.get(a, a) for a in s["after"]))
    for key in ("pending_geometry", "flow_edges", "simulation"):
        result[key] = [e for e in result[key] if e["step"] not in aliases]
    for edge in result["dependencies"]:
        edge["before"] = aliases.get(edge["before"], edge["before"])
    result["shared_intakes"] = aliases


def assess_choices(sag, intent, templates, drafts):
    plans = []
    routes = []
    combined = {
        "schema_version": "process-step-dag/2",
        "scene_id": sag["scene_id"],
        "sag_sha256": sag["sha256"],
        "batches": intent["batches"],
        "steps": [],
        "errors": [],
        "dependencies": [],
        "flow_edges": [],
        "goal_counts": {},
        "goal_coverage": {},
        "pending_geometry": [],
        "simulation": [],
        "parallel_groups": [],
        "warnings": [],
        "cycles": [],
        "normalizations": intent["normalizations"],
    }
    references = illegal = 0
    for i, (template, draft) in enumerate(zip(templates, drafts)):
        plan, proposal = validate_plan(draft, template["goals"], template["candidates"], sag)
        plans.append(plan)
        tag = prefix(i, len(templates))
        scope = template["candidates"]["execution"]
        combined["cycles"].append(scope)
        ids = plan["id_hallucinations"]
        references += ids["references"]
        illegal += ids["invalid"]
        for s in plan["steps"]:
            combined["steps"].append(
                {
                    **s,
                    "id": tag + s["id"],
                    "after": [tag + x for x in s["after"]],
                    "goal_ids": [tag + x for x in s["goal_ids"]],
                    "transition_ids": [tag + x for x in s["transition_ids"]],
                    "transitions": [{**x, "id": tag + x["id"]} for x in s["transitions"]],
                }
            )
        routes.extend(
            {**r, "id": tag + r["id"], "after": [tag + x for x in r["after"]]} for r in proposal["routes"]
        )
        for field in ("errors", "simulation", "flow_edges", "pending_geometry"):
            for entry in plan[field]:
                item = dict(entry)
                for name in ("step", "transition"):
                    if item.get(name):
                        item[name] = tag + item[name]
                combined[field].append(item)
        combined["parallel_groups"].extend(
            {**e, "steps": [tag + x for x in e["steps"]]} for e in plan["parallel_groups"]
        )
        combined["dependencies"].extend(
            {**e, "before": tag + e["before"], "after": tag + e["after"]} for e in plan["dependencies"]
        )
        combined["goal_coverage"].update({tag + g: v for g, v in plan["goal_coverage"].items()})
        for g, v in plan["goal_counts"].items():
            total = v["total"]
            if scope.get("accumulation"):
                v = {"per_batch": 1, "total": total, "group_size": scope["accumulation"]["group_size"]}
            combined["goal_counts"][tag + g] = v
    checks, errors, ledger = audit_order(intent, sag, templates, plans)
    combined["requirements"] = checks
    combined["inventory_ledger"] = ledger
    combined["errors"].extend(errors)
    if intent.get("schema_version") and not combined["errors"]:
        try:
            combined["execution"] = replay_batches(intent, sag, templates, plans)
            checks.append(
                {"requirement": "batch_ledger", "passed": True, "detail": "逐批执行、实物身份与交付数量守恒"}
            )
        except MissingPath as exc:
            combined["errors"].append({"code": "batch_ledger", "step": None, "detail": str(exc)})
            checks.append({"requirement": "batch_ledger", "passed": False, "detail": str(exc)})
    combined["id_hallucinations"] = {
        "references": references,
        "invalid": illegal,
        "rate": illegal / references if references else None,
    }
    combined["batch_complete"] = intent["batches"]["count"] is not None
    if not combined["batch_complete"]:
        combined["warnings"].append("原文没有给出总批数，仅验证完整重复周期，未验证整单数量。")
    for template in templates:
        combined["warnings"].extend(item["note"] for item in template["candidates"]["intake"])
    combined["step_valid"] = all(p["valid"] for p in plans) and not any(
        e["code"] == "batch_ledger" for e in combined["errors"]
    )
    combined["path_valid"] = bool(routes) and not any(
        e["code"] in ("no_candidate", "projection", "incomplete_path", "required_device")
        for e in combined["errors"]
    )
    combined["valid"] = combined["path_valid"] and combined["step_valid"] and not combined["errors"]
    combined["order_complete"] = combined["valid"] and combined["batch_complete"]
    if intent.get("schema_version") and combined["valid"]:
        merge_shared_intakes(combined, routes)
    return combined, {"routes": routes, "unresolved": [e["detail"] for e in combined["errors"]]}


def joint_plan(sag, scene, dataset, instruction, model, prompts, group, ask, persist, *, revision):
    maximum = 2 if group in ("E", "E-no-images") else 0
    intent, used = parse_intent(
        sag, instruction, model, prompts["goals"], ask, persist, repairs=min(1, maximum), revision=revision
    )
    persist("intent.json", intent)
    templates = templates_for(sag, intent)
    goals = {"intent": intent, "cycles": [t["goals"] for t in templates]}
    candidates = {"cycles": [t["candidates"] for t in templates]}
    if len(templates) == 1:
        goals.update(templates[0]["goals"])
        candidates = templates[0]["candidates"]
    persist("goals.json", goals)
    persist("candidates.json", candidates)
    menu = choice_menu(intent, templates, share_intakes=revision >= 10)
    query = decision_menu(menu) if revision >= 6 else menu
    if revision >= 9:
        query["cycle_semantics"] = (
            "工步表是复用模板。b 编号表示周期分支，同一分支覆盖列出的所有批号，只需编排一次。整垛来料为所有分支共享的同一个前置。"
        )
        query["cycles"] = []
        for i, t in enumerate(templates):
            info = t["candidates"]["execution"]
            n = intent["batches"]["count"]
            query["cycles"].append(
                {
                    "step_prefix": prefix(i, len(templates)),
                    "batch_numbers": list(range(i + 1, n + 1, len(templates))) if n else None,
                    "scope": (
                        "整单展开，先逐批生产，再统一出库" if info.get("aggregate") else "按批次轮换复用"
                    ),
                    "batch_rules": {
                        k: v
                        for k, v in info.items()
                        if k in ("machine", "pickup_order", "parking_positions", "accumulation")
                    },
                }
            )
        query["tool_bindings"] = [
            {"operator": d, "interfaces": list(sorted(set(v["interfaces"]) - {"mount_base"}))}
            for d, v in sag["devices"].items()
            if v["device_type"] == "robot_arm"
        ]
        query["sequence_note"] = "只列一次全部模板工步。按前序安排，工步数量与订单批次数可以不同。"
    data = query
    choices = menu["candidates"]
    # 单一无歧义动作直接展开，多步交给模型做双图核对、路径选择与调度。
    unique = len(choices) == 1 and len(choices[0]["choices"]) == 1
    for round_id in range(maximum - used + 1):
        if unique:
            answer = {
                "steps": [
                    {"id": r["id"], "choice": r["choices"][0]["id"], "rationale": "唯一候选"} for r in choices
                ]
            }
        else:
            answer = ask(
                "composer" if round_id == 0 else f"repair-{round_id}",
                compose_request(
                    model, prompts["compose"], data, dataset, scene, images=group != "E-no-images"
                ),
            )
        persist(f"draft-{round_id}.json", answer)
        try:
            normalized = expand_decisions(menu, answer) if revision >= 6 and not unique else answer
            drafts = compile_choices(normalized, templates)
        except ValueError as exc:
            check = {
                "valid": False,
                "errors": [{"code": "choice_reference", "detail": str(exc), "step": None}],
            }
            persist(f"check-{round_id}.json", check)
            if round_id == maximum - used or unique:
                raise
        else:
            result, route = assess_choices(sag, intent, templates, drafts)
            check = {"valid": result["valid"], "errors": result["errors"]}
            persist(f"check-{round_id}.json", check)
            if result["valid"] or round_id == maximum - used or unique:
                persist("selection.json", drafts)
                if "execution" in result:
                    persist("execution.json", result.pop("execution"))
                if revision >= 8 and result["valid"]:
                    validate_device_route(route, scene)
                result["repair_rounds"] = used + round_id
                result["composition"] = "unique" if unique else "model"
                return result, route
        data = {**query, "previous_steps": answer, "repair_feedback": check["errors"]}
