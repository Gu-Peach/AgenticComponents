"""Check supervisor labels against the contracted operation and real station duty.

The model assigns a code per participant from the scene's public vocabulary.
Only the local checker uses the expected code (derived from the work assignment).
"""

VOCAB = {
    "PASS": "联动输送，通过本段转给下游（@pass）",
    "BUFFER": "四盒集组并在缓存取料点定位",
    "BAY": "接收单只空托盘并停在装载工位",
    "GATE": "整垛挡停定位",
    "STACK": "供应空托盘整垛至取货位",
    "DECK": "向缠膜、转向、横移或叉车接驳点送料",
    "END": "包装末端交付与留站",
    "LINE": "普通带的定位、出料、停带或接放",
    "FEED": "按单件周期供给纸箱（@feed）",
    "PAD": "供给一张层间垫板（@pad）",
    "SPLIT": "托盘垛底部逐盘放行（@dispense）",
    "WRAP": "按半圈行程缠膜",
    "TURN": "带盘转向与空载复位",
    "INDEX": "工装分度定位",
    "SHIFT": "滑轨定位或横移",
    "PUSH": "按整排横推并回位",
    "LIFT": "平台定位或接放",
    "FORK": "整垛及满盘叉车转运",
    "GROUP_MOVE": "搬运满箱料组",
    "LOAD": "装盘机械臂，按本单分组抓放",
    "ARM": "机械臂搬运、装卸、分拣或交接",
    "PROCESS": "机械臂工具加工或紧固",
    "HUMAN": "仿真人员搬运与撤离",
    "CUT": "板料切割",
    "MACHINE": "加工毛坯",
    "SUPPLY": "环境托管供料，不独立发令",
    "STORE": "库存或料箱协作，观察真实交接",
    "OBSERVE": "联动协作或信号观察，不独立发令",
}


ROLE_SCOPE = {
    "conveyor": "PASS BUFFER BAY GATE STACK DECK END LINE",
    "robot-arm": "ARM LOAD PROCESS",
    "agv": "FORK GROUP_MOVE",
    "machine-tool": "CUT MACHINE",
    "linear-rail": "SHIFT PUSH",
    "lift-table": "LIFT SPLIT",
    "material-source-station": "FEED PAD",
    "rotary-table": "INDEX TURN WRAP",
    "human-operator": "HUMAN",
}


def candidates_for_role(entry, vocabulary):
    """Restrict on type and control authority only, with no role labels from the judge."""
    if entry["operations"]:
        allowed = ROLE_SCOPE.get(entry["type"], "").split()
    else:
        allowed = ["SUPPLY", "STORE", "OBSERVE"]
        entry["work"] = {
            "material-source-station": "托管供料，不独立发令",
            "storage-rack": "托管库存，不独立发令",
        }.get(entry["type"], entry["work"])
    return sorted(set(allowed) & set(vocabulary))


def role_code(scene, dev, ops):
    kind = scene.types[dev]
    if not ops:
        return {"material_source_station": "SUPPLY", "storage_rack": "STORE"}.get(kind, "OBSERVE")
    for service, code in [("@feed", "FEED"), ("@pad", "PAD"), ("@dispense", "SPLIT"), ("@pass", "PASS")]:
        if service in ops:
            return code
    if kind == "conveyor":
        if scene.id != "S16":
            return "LINE"
        if dev.startswith("Buffer"):
            return "BUFFER"
        if dev.startswith("Bay"):
            return "BAY"
        return {"Supply": "STACK", "Gate": "GATE", "End": "END"}.get(dev, "DECK")
    if kind == "rotary_table":
        return {"Wrap": "WRAP", "Turn": "TURN"}.get(dev, "INDEX")
    if kind == "linear_rail":
        return "PUSH" if dev == scene.env[0].get("pusher") else "SHIFT"
    if kind == "robot_arm":
        if "process_material" in ops:
            return "PROCESS"
        return "LOAD" if scene.id in ("S02", "S07", "S16", "S18") else "ARM"
    if kind == "agv":
        return "FORK" if scene.id == "S16" else "GROUP_MOVE"
    if kind == "machine_tool":
        return "CUT" if scene.env[0].get("laser") == dev else "MACHINE"
    return {"human_operator": "HUMAN", "lift_table": "LIFT"}[kind]


def roles(scene, plan):
    ops = {name: set() for name, t in scene.types.items() if t != "workpiece"}
    for s in plan.values():
        ops[s.device].add(s.op)
    return {dev: role_code(scene, dev, verbs) for dev, verbs in ops.items()}


def validate_roles(obj, expected, scene):
    assigned = obj.get("roles")
    if not isinstance(assigned, dict) or set(assigned) != set(expected):
        return "roles 的键须覆盖全部列出的实例，不能合并、遗漏或增加。"
    bad = [dev for dev, value in assigned.items() if value != expected[dev]]
    if bad:
        return "以下实例的角色与可用动作或工位职责冲突，请按角色字典和设备资料重新选取：" + ",".join(bad)
    if obj.get("materialCount") != len(scene.materials) or obj.get("palletCount") != len(scene.pallets):
        return "数量与订单不一致"
    return ""
