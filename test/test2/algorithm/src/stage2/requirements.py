"""从阶段一工步与批次记录生成几何需求清单。这里只登记待验证的约束，不把符号通过当作几何通过。"""

from collections import Counter, defaultdict
from math import dist

from artifact_io import fingerprint, save
from stage1.prepare_scene import read_json
from stage1.process_steps import neutral_sag


# 设备决定运动模型，操作决定接触方式。相同装槽操作可由机械臂或直线推板完成。
DEVICE_CHECK = {
    "material_source_station": "supply",
    "conveyor": "conveyance",
    "robot_arm": "arm",
    "human_operator": "human",
    "linear_rail": "axis",
    "lift_table": "axis",
    "rotary_table": "rotation",
    "storage_rack": "storage",
    "agv": "mobile",
}
OPERATION_CHECK = {
    "dock": "stop",
    "park": "parking",
    "load_slot": "slot",
    "unload_slot": "slot",
    "assemble": "assembly",
    "handoff": "handoff",
    "place_held": "handoff",
    "tool_take": "tool",
    "tool_return": "tool",
    "process_tool": "tool",
}
# 其余动作使用执行设备的运动模型。新增操作须显式确认，不能自动当作普通搬运。
KNOWN_OPS = set(OPERATION_CHECK) | {
    "source",
    "source_feed",
    "convey",
    "seam_transfer",
    "deliver_exit",
    "transfer",
    "human_transfer",
    "index",
    "carry_rail",
    "lift",
    "lift_accept_release",
    "lift_release",
    "process_machine",
    "store",
    "retrieve",
    "agv_group",
}
CHECKS = {
    "supply": "供料姿态和首个接收面",
    "conveyance": "输送、接缝与终端支承",
    "stop": "载荷停位及共同作业窗口",
    "parking": "末端多载具排队与停稳",
    "arm": "机械臂抓放、工具姿态与连续逆解",
    "slot": "槽位、层间支承与取放次序",
    "group_grip": "成组抓取与多接触点",
    "handoff": "双臂同件交接与姿态切换",
    "human": "人员动作模拟与交接状态",
    "axis": "直线轴、升降与组合接驳",
    "push": "推板接触、整排横推与回撤",
    "rotation": "转台、转向及带载回转",
    "wrap": "缠膜回转包络和完整转角",
    "storage": "货位出入、存取空间与占用",
    "mobile": "移动底盘停靠、空驶和载货通道",
    "assembly": "零件配合与总成位姿传递",
    "tool": "工具取还与工件加工接口",
    "machine": "机床装夹、进退与取成品",
    "cut": "切割轮廓、工具轨迹与分件",
    "unclassified": "需补充动作或设备语义",
}
COMMON = [
    "坐标系与点位来源",
    "载荷身份、支承和允许接触",
    "进退与带载扫掠碰撞",
    "并发占用与时序",
    "候选注入及物理回执",
]

# 路由按能力归并。输送、分度和设备接口等标签保留为上下文，不额外触发求解器。
SOLVER_CHECKS = {
    "arm": ("arm",),
    "carrier_storage": ("slot", "storage"),
    "linear_axes": ("axis",),
    "agv": ("mobile",),
}


def solver_coverage(cases):
    """统计每类求解器涉及的订单，每份订单在同一类只计一次，固定点也计入校验范围。"""
    return {
        solver: [
            f"{case['scene_id']}/{case['variant']}"
            for case in cases
            if any(case.get("by_check", {}).get(check) for check in tags)
        ]
        for solver, tags in SOLVER_CHECKS.items()
    }


def checks_for(t, devices):
    """按已选转移的类型和参数触发检查。未知加工方式留给调用者显式处理。"""
    op = t["op"]
    device = devices[t["actor"]]
    kind = device["device_type"]
    checks = []
    if op == "process_machine":
        kinds = t.get("process_kinds", [])
        checks.extend(k if k in ("cut", "machine") else "unclassified" for k in kinds)
    elif kind in DEVICE_CHECK:
        checks.append(DEVICE_CHECK[kind])
    else:
        checks.append("unclassified")
    if op in OPERATION_CHECK:
        checks.append(OPERATION_CHECK[op])
    if op == "load_slot" and kind == "linear_rail":
        checks.append("push" if device.get("transfer_kind") == "pusher" else "unclassified")
    if kind == "robot_arm" and t.get("grip_size", 1) > 1:
        checks.append("group_grip")
    if op == "index" and device.get("equipped_process", {}).get("kind") == "wrap":
        checks.append("wrap")
    if t.get("axes"):
        checks.append("axis")
    if op not in KNOWN_OPS:
        checks.append("unclassified")
    return list(dict.fromkeys(checks)) or ["unclassified"]


def exit_review(t, graph):
    """标出沿输送方向越过当前带段的名义出口。联动交付点可落在其他带段，需另查支承。"""
    if t["op"] not in ("seam_transfer", "deliver_exit"):
        return None
    source = graph["locations"][t["from_loc"]]
    belt = graph["belts"].get(source["owner"])
    if not belt or source["role"] != "exit":
        return None
    start, end = belt["entry"], belt["exit"]
    length = dist(start, end)
    if not length:
        return {"reason": "degenerate_surface"}
    excess = sum((x - b) * (b - a) for a, b, x in zip(start, end, source["position"])) / length
    if excess <= 1e-6:  # 浮点舍入余量，不是交接容差
        return None
    review = {"reason": "exit_beyond_segment", "overrun_m": round(excess, 6)}
    if t["op"] == "seam_transfer":
        target = graph["locations"][t["to_loc"]]
        review["named_distance_m"] = round(dist(source["position"], target["position"]), 6)
        review["surface_end_to_target_m"] = round(dist(end, target["position"]), 6)
    return review


def inventory_case(graph, plan, execution):
    """保留工步身份和实际使用的点。轴对位目标、载荷组、工具接触与批次停车位单独展开。"""
    groups = defaultdict(list)
    aliases = {}
    records = []
    stops = []
    active = {}
    for step in plan["steps"]:
        for t in step["transitions"]:
            checks = checks_for(t, graph["devices"])
            for name in checks:
                groups[name].append(t["id"])
            record = {
                k: t[k]
                for k in (
                    "id",
                    "op",
                    "actor",
                    "partner",
                    "subject",
                    "units",
                    "from_loc",
                    "to_loc",
                    "carrier",
                    "axes",
                    "columns",
                    "row",
                    "grip_size",
                    "grips",
                    "navigation",
                    "grasp_regions",
                    "angle_deg",
                    "tool_role",
                    "process_kinds",
                    "positioning_only",
                    "evidence",
                )
                if k in t
            }
            record.update(step=step["id"], repeat=step["repeat"], checks=checks)
            for point in (t["from_loc"], t["to_loc"]):
                loc = graph["locations"][point]
                if loc.get("declared_owner"):
                    aliases[point] = {"declared": loc["declared_owner"], "support_candidate": loc["owner"]}
            for kind, subject, point in t["requires"]:
                key = (subject, point)
                if kind == "stopped_at" and key not in active:
                    # 固定容器可能在初始状态就已停稳，没有到站转移。
                    active[key] = {"subject": subject, "location": point, "producer": None, "uses": []}
                    stops.append(active[key])
                # 工件已在夹具上时，装配和加工可以通过 at 引用同一基件位姿。
                uses_dock = kind == "stopped_at" or (
                    kind == "at" and t["op"] in ("assemble", "process_tool", "lift")
                )
                if uses_dock and key in active and t["id"] not in active[key]["uses"]:
                    active[key]["uses"].append(t["id"])
            for kind, subject, point in t["consume"]:
                if kind in ("at", "stopped_at"):
                    active.pop((subject, point), None)
            for kind, subject, point in t["effects"]:
                if kind == "aligned":
                    record["alignment_target"] = point
                elif kind == "stopped_at":
                    group = {"subject": subject, "location": point, "producer": t["id"], "uses": []}
                    active[subject, point] = group
                    stops.append(group)
            review = exit_review(t, graph)
            if review:
                record["review"] = review
            records.append(record)
    parking = [
        {"batch": run["batch"], "lot": receipt["lot"], "location": receipt["target"]}
        for run in execution["runs"]
        for receipt in run["receipts"]
        if receipt["state"] == "parked"
    ]
    return {
        "step_count": len(plan["steps"]),
        "transition_count": len(records),
        "batch_scope": execution["scope"],
        "parking": parking,
        "stop_groups": stops,
        "cycles": plan["cycles"],
        "step_predecessors": {s["id"]: s["after"] for s in plan["steps"]},
        "controller_aliases": aliases,
        "parallel_groups": plan["parallel_groups"],
        "by_check": dict(groups),
        "transitions": records,
    }


def write_inventory(root, output):
    """读取本次规划的冻结图和工步。只生成需求，整份文件一次原子发布。"""
    protocol = read_json(root / "protocol.json")
    if not protocol.get("sag") or protocol.get("workflow_revision", 0) < 8:
        raise ValueError("校验需求需要带 steps.json 与逐批 execution.json 的阶段一工步归档")
    cases = []
    counts = Counter()
    for sid, variant in protocol["cases"]:
        stage = root / sid / variant / "stage1"
        status = read_json(stage / "status.json")
        case = {"scene_id": sid, "variant": variant}
        cases.append(case)
        if status["status"] != "produced":
            case.update(status="blocked_by_stage1", reason=status.get("error"))
            continue
        graph = read_json(root / sid / "sag.json")
        if graph.pop("sha256") != protocol["sag"][sid] or fingerprint(graph) != protocol["sag"][sid]:
            raise ValueError(f"{sid} 场景图与归档不一致")
        graph["sha256"] = protocol["sag"][sid]
        if variant == "vague":
            graph = neutral_sag(graph)
        plan = read_json(stage / "steps.json")
        if (
            not plan["valid"]
            or plan["scene_id"] != sid
            or plan["sag_sha256"] != graph["sha256"]
            or fingerprint(plan) != status["steps_sha256"]
        ):
            raise ValueError(f"{sid}/{variant} 工步与场景图、状态或输入指纹不一致")
        execution = read_json(stage / "execution.json")
        case.update(
            status="requirements_only",
            steps_sha256=status["steps_sha256"],
            execution_sha256=fingerprint(execution),
            **inventory_case(graph, plan, execution),
        )
        counts.update(t["op"] for t in case["transitions"])
    coverage = {
        key: {
            "name": label,
            "cases": [f"{c['scene_id']}/{c['variant']}" for c in cases if key in c.get("by_check", {})],
        }
        for key, label in CHECKS.items()
    }
    path = output / "requirements.json"
    save(
        path,
        {
            "schema_version": "stage2-requirements/1",
            "source": root.name,
            "common_checks": COMMON,
            "solver_coverage": solver_coverage(cases),
            "coverage": coverage,
            "operations": dict(counts),
            "step_count": sum(c.get("step_count", 0) for c in cases),
            "transition_count": sum(counts.values()),
            "cases": cases,
        },
    )
    return path
