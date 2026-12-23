"""由任务书与订单投影在线放行义务。输入中不包含候选树、用例编号或离线评分。"""
from __future__ import annotations

from collections import Counter


def require(ok, message):
    if not ok:
        raise ValueError(message)


def project(goal, order):
    rules = {item["kind"]: item for item in goal["all"]}
    require(len(rules) == len(goal["all"]), "同类规约重复，需先消除歧义")
    expected = goal["expected"]
    materials = expected["material_ids"]
    require(len(set(materials)) == len(materials) == expected["material_count"], "预期工件不唯一")
    common = {"tools_empty", "drives_stopped", "no_active_requests", "no_pending_jobs", "operations_released"}
    kinds = set(rules) - common
    doc = {"schema": "ac-release-ir/1", "scene_id": goal["scene_id"], "phase": "before_submit",
           "unknown": "block", "duplicate_transport": "deduplicate_by_event_id"}
    if kinds == {"all_delivered_once", "required_operations"}:
        operations = rules["required_operations"]
        require(operations["rule"] == "each_job_declared_recipe_or_all_route_recipes", "不支持的配方选择规则")
        recipes = operations["recipes"]
        require(set(recipes) == {"welding"}, "当前后端只支持单一焊接配方")
        require([j["material"] for j in order["jobs"]] == materials, "工件身份与订单不符")
        require(all(j.get("recipe", "welding") in recipes for j in order["jobs"]), "未知工件配方")
        recipe = recipes["welding"]
        require(recipe["evidence"] == "matching_tool_workpiece_interfaces_and_operation_receipt",
                "不支持的加工凭证类型")
        doc.update({
            "template": "unload_after_operation/1",
            "trigger": {"behavior": "carry_material", "source": recipe["point"]},
            "subjects": materials,
            "state": {"table": recipe["table"], "held_material": "$request.material"},
            "event": "operation_completed",
            "count_filter": {"run": "$run", "material": "$request.material", "recipe": "welding"},
            "count_exact": 1,
            "verify_after_count": {"robot": recipe["station"], "station": recipe["point"],
                                   "tool": recipe["tool"], "process": recipe["interface"],
                                   "positive_dwell": True, "correlated_success": True},
        })
    elif kinds == {"category_deliveries", "all_pallets_empty_and_exited"}:
        exit_rule = rules["all_pallets_empty_and_exited"]
        pallets = order["pallets"]
        require(exit_rule["ids"] == expected["pallet_ids"] == [p["id"] for p in pallets], "托盘集合不符")
        require(len(set(exit_rule["ids"])) == len(pallets) == expected["pallet_count"], "托盘身份不唯一")
        require(Counter(i["material"] for p in pallets for i in p["items"]) == Counter(materials),
                "逐盘成员遗漏或重复")
        targets = rules["category_deliveries"]["items"]
        require(Counter(t["material"] for t in targets) == Counter(materials), "交付要求遗漏或重复")
        by_id = {t["material"]: dict(sorted(t.items())) for t in targets}
        require(all(i["category"] == by_id[i["material"]]["category"] for p in pallets for i in p["items"]),
                "类别与订单不符")
        line = exit_rule["line"]
        doc.update({
            "template": "exit_after_deliveries/1",
            "trigger": {"behavior": "transport_to_position", "device": line, "target": line + ".exit"},
            "scope": "each_member_of_requested_pallet",
            "event": "material_delivered",
            "count_filter": {"run": "$run", "subjectId": "$member.material"},
            "count_exact": 1,
            "verify_after_count": {"handler": "$member.handler", "target": "$member.target"},
            "pallets": {p["id"]: [by_id[i["material"]] for i in p["items"]] for p in pallets},
        })
    else:
        raise ValueError(f"不在两种在线规约的支持范围内 {sorted(kinds)}")
    return doc
