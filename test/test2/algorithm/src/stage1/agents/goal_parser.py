"""目标解析只投影订单、初态载荷、设备摘要及终端清单，验证后才能驱动检索。"""

import json
import re
from graphlib import TopologicalSorter, CycleError

from stage1.planner import OPTIONS

PREDICATES = {
    "delivered",
    "assembled",
    "processed",
    "stored",
    "loaded",
    "unloaded",
    "returned_to_origin_slot",
    "tool_returned",
    "carrier_exited",
}


def goal_input(sag, instruction, *, revision=4):
    fields = ("id", "display_name", "categories", "bound_counts", "initial_count", "initial_locations")
    data = {
        "instruction": instruction,
        "materials": [{k: m[k] for k in fields} for m in sag["materials"].values()],
        "carriers": list(sag["carriers"].values()),
        "terminal_locations": [
            {
                "id": k,
                "device_id": v["owner"],
                "device_type": sag["devices"][v["owner"]]["device_type"],
                "role": v["role"],
                "origin": v["origin"],
            }
            for k, v in sag["locations"].items()
        ],
        "devices_summary": [
            {"id": k, "device_type": v["device_type"]}
            for k, v in sag["devices"].items()
            if v["device_type"] not in ("workpiece", "workpiece_carrier")
        ],
        "format_notes": "所有示例编号只说明格式。subject.ref 选本场物料或载具编号，category 选该物料已知类别或原文区分的类别，其他填 null。"
        "零件装入槽位时用 loaded(零件)，满盘送出用 delivered(载具)；原位清空料箱可用 unloaded(载具)。工具归还目标选工具本身。"
        "distinct_targets 写成目标 ID 数组的数组。并发、顺序均只引用本次目标 ID。"
        "终点、执行者和设备若没有在订单原文点名，分别填 null、[]、[]。"
        "自由批次用一份代表性工作流描述，count_per_batch 写每批数量。",
    }
    if revision >= 2:
        actors = [d["id"] for d in data["devices_summary"] if named(instruction, d["id"])]
        sites = [k for k in sag["locations"] if named(instruction, k)]
        carrier_ids = list(sag["carriers"]) + [
            i["id"] for c in sag["carriers"].values() for i in c["instances"]
        ]
        data["allowed_hard_refs"] = {
            "target": [None, *sites, *actors, *(c for c in carrier_ids if named(instruction, c))],
            "required_actors": actors,
            "required_devices": actors,
            "subject_ref": [*sag["materials"], *carrier_ids],
        }
        data["format_notes"] += (
            " 硬约束字段只能从 allowed_hard_refs 对应枚举中取值，即使现场只存在一个可能支架或托盘。"
            "加工的 subject 是受加工的工件，总成交付用参与装配的基体物料；工具本身仅在归还目标作 subject。"
            "毛坯、余料、满盘、空盘等状态可写在 notes；category 只填目录中已登记的类别或订单逐字出现的类别，"
            "载具 category 填 null。订单未交代总批数时 batches.count 填 null 并写明待核，仍提取单批目标。"
        )
    if revision >= 3:
        data["format_notes"] += (
            " 每次做出完整交付的范围才是一个规划批。若若干工件必须集齐后整组交付，可取这一整组为一批，"
            "明确要求成组运输时另给 constraints.group_sizes 数组，每项写 goal、count 和逐字引文 evidence。"
            "总批数按需要交付的对象及数量词判断，订单仅指定每批配额时保留未知总量。"
            "ordering、concurrency 只登记订单明确要求的关系。可自行并行的项留给编排器，"
            "无约束返回空数组；同一目标内部的动作顺序写入目标说明。"
        )
    if revision >= 4 and any(e.get("rack_pickup") for e in sag["edges"]):
        data["group_transport_actors"] = sorted({e["actor"] for e in sag["edges"] if e.get("rack_pickup")})
        data["format_notes"] += (
            " group_transport_actors 从货架整组接货。凡交付目标指定这些设备，逐项登记 constraints.group_sizes，"
            "示例结构为 {goal, count, evidence, separate_storage}。count 是同一次接货的数量，evidence 引用订单中"
            "包含该数量的原句。若要求分箱存放则 separate_storage 为 true。不能把多次单件交付相加当作成组。"
            "可取整单为一个规划批，以表达先积累再集体出库；来源及数量不足应列入 unresolved。"
        )
    return data


def request(model, system, data):
    return {
        "model": model,
        **OPTIONS,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
        ],
    }


def named(text, value):
    return re.search(r"(?<![A-Za-z0-9_])" + re.escape(value) + r"(?![A-Za-z0-9_])", text) is not None


def quoted_counts(quote):
    """从数量短语读取阿拉伯或中文整数；型号与端点编号不能充当数量凭据。"""
    digits = dict(zip("零一二三四五六七八九两", (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 2)))
    values = set()
    for token in re.findall(
        r"(?<![A-Za-z0-9_])([0-9]+|[零一二三四五六七八九十百千两]+)\s*(?=件|个|只|张|箱|盒|块|套|盘|片|台|根|组|批|托|items?\b|pieces?\b|parts?\b|units?\b)",
        quote,
        flags=re.I,
    ):
        if token.isdecimal():
            values.add(int(token))
        else:
            total = digit = 0
            for char in token:
                if char in digits:
                    digit = digits[char]
                else:
                    total += (digit or 1) * {"十": 10, "百": 100, "千": 1000}[char]
                    digit = 0
            values.add(total + digit)
    return values


def validate_goals(answer, sag, instruction, *, allow_unknown_count=True, require_group_manifest=False):
    """检查闭集引用、正整数批量、硬约束来源、目标间的偏序和约束引用。"""
    if not isinstance(answer, dict) or not isinstance(answer.get("batches"), dict):
        raise ValueError("goals.batches 应为对象")
    batches = answer["batches"]

    def positive(n):
        return type(n) is int and n > 0

    if (
        not (
            positive(batches.get("count"))
            or (allow_unknown_count and "count" in batches and batches["count"] is None)
        )
        or not isinstance(batches.get("unit"), str)
        or not batches["unit"].strip()
        or type(batches.get("repeat_same_workflow")) is not bool
    ):
        raise ValueError("批量、复用标记或单位无效")
    subjects = set(sag["materials"]) | set(sag["carriers"])
    carrier_alias = {c["id"]: k for k, v in sag["carriers"].items() for c in v["instances"]}
    equipment = set(sag["devices"]) - subjects
    locations = set(sag["locations"])
    goals = answer.get("goals")
    if not isinstance(goals, list) or not goals:
        raise ValueError("缺少可检查的订单目标")
    ids = set()
    checked = []
    covered = set()
    for g in goals:
        if (
            not isinstance(g, dict)
            or not isinstance(g.get("id"), str)
            or not g["id"].strip()
            or g["id"] in ids
        ):
            raise ValueError("目标编号缺失或重复")
        ids.add(g["id"])
        if g.get("predicate") not in PREDICATES:
            raise ValueError(f"{g['id']} 使用了未知目标谓词")
        subject = g.get("subject")
        if (
            not isinstance(subject, dict)
            or not isinstance(subject.get("ref"), str)
            or not positive(subject.get("count_per_batch"))
        ):
            raise ValueError(f"{g['id']} 缺少物料或有效的单批数量")
        ref = carrier_alias.get(subject["ref"], subject["ref"])
        if ref not in subjects:
            raise ValueError(f"未知物料或载具 {ref}")
        cat = subject.get("category")
        if cat is not None and (
            not isinstance(cat, str)
            or cat not in sag["materials"].get(ref, {}).get("categories", [])
            and not named(instruction, cat)
        ):
            raise ValueError(f"{g['id']} 的物料类别无依据 {cat}")
        target = g.get("target")
        if target is not None:
            if (
                not isinstance(target, str)
                or target not in locations | set(sag["carriers"]) | equipment | set(carrier_alias)
                or not named(instruction, target)
            ):
                raise ValueError(f"{g['id']} 终点 {target} 没有原文或现场依据")
            covered.update([target, target.split(".")[0]])
        for field in ("required_actors", "required_devices"):
            values = g.get(field, [])
            if not isinstance(values, list) or any(
                not isinstance(v, str) or v not in equipment or not named(instruction, v) for v in values
            ):
                raise ValueError(f"{g['id']} 的 {field} 没有原文或现场依据")
            covered.update(values)
        if g.get("process_kind") is not None and not isinstance(g["process_kind"], str):
            raise ValueError("process_kind 应为字符串或 null")
        checked.append(
            {
                **g,
                "subject": {**subject, "ref": ref, "category": cat},
                "target": carrier_alias.get(target, target),
                "required_actors": g.get("required_actors", []),
                "required_devices": g.get("required_devices", []),
            }
        )
    explicit = {v for v in locations | equipment if named(instruction, v)}
    if explicit - covered:
        raise ValueError("遗漏订单点名的设备或位置：" + ", ".join(sorted(explicit - covered)))
    cons = answer.get("constraints")
    if not isinstance(cons, dict):
        raise ValueError("constraints 应为对象")
    for field in ("ordering", "concurrency", "distinct_targets", "free_choices"):
        if not isinstance(cons.get(field, []), list):
            raise ValueError(f"{field} 应为数组")
    graph = TopologicalSorter()
    for edge in cons.get("ordering", []):
        if not isinstance(edge, dict) or edge.get("before") not in ids or edge.get("after") not in ids:
            raise ValueError("订单顺序引用了未知目标")
        graph.add(edge["after"], edge["before"])
    try:
        list(graph.static_order())
    except CycleError as exc:
        raise ValueError("订单目标顺序成环") from exc
    groups = [c.get("goals") if isinstance(c, dict) else None for c in cons.get("concurrency", [])]
    for group in groups + list(cons.get("distinct_targets", [])):
        if (
            not isinstance(group, list)
            or len(group) < 2
            or any(not isinstance(k, str) or k not in ids for k in group)
            or len(set(group)) != len(group)
        ):
            raise ValueError("并发或不同去向约束应引用至少两个不同的已知目标")
    stops = cons.get("stops_per_batch")
    if stops is not None and not positive(stops):
        raise ValueError("stops_per_batch 必须为正整数或 null")
    if type(cons.get("same_origin_slot", False)) is not bool:
        raise ValueError("same_origin_slot 应为布尔值")
    sizes = cons.get("group_sizes", [])
    if not isinstance(sizes, list) or any(
        not isinstance(item, dict)
        or item.get("goal") not in ids
        or not positive(item.get("count"))
        or not isinstance(item.get("evidence"), str)
        or not item["evidence"]
        or item["evidence"] not in instruction
        for item in sizes
    ):
        raise ValueError("成组运输应给出已知目标、组内数量及订单原句")
    if require_group_manifest:
        movers = {e["actor"] for e in sag["edges"] if e.get("rack_pickup")}
        manifests = {item["goal"]: item for item in sizes}
        if len(manifests) != len(sizes):
            raise ValueError("一个成组交付目标只能有一条装载数量约束")
        for g in checked:
            actor_ids = set(g["required_actors"] + g["required_devices"])
            if g["predicate"] == "delivered" and movers & actor_ids and g["id"] not in manifests:
                raise ValueError(f"{g['id']} 指定整组接货设备，需要 group_sizes 记录一次接货数量和订单引文")
            manifest = manifests.get(g["id"])
            if manifest and manifest["count"] not in quoted_counts(manifest["evidence"]):
                raise ValueError(f"{g['id']} 单次成组数量在其订单数量引文中无依据")
            if manifest and g["subject"]["count_per_batch"] < manifest["count"]:
                raise ValueError(
                    f"{g['id']} 的单批载荷不足以组成订单要求的 {manifest['count']} 件，请以完整交付为规划批或报告缺口"
                )
            if manifest and type(manifest.get("separate_storage", False)) is not bool:
                raise ValueError("separate_storage 应为布尔值")
    unresolved = answer.get("unresolved", [])
    if not isinstance(unresolved, list) or not all(isinstance(s, str) for s in unresolved):
        raise ValueError("unresolved 应为字符串数组")
    return {"batches": batches, "goals": checked, "constraints": cons, "unresolved": unresolved}
