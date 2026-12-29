"""Finite material transfers and their causal dependencies.

Static layout and order constraints, not a scene filename, choose the skill family.
"""

from collections import Counter
from itertools import permutations
import numpy as np
from algorithms.contracts import digest, require, Issue
from .families import industrial
from ..intent import storage_targets, weld_angle, check_stops


def build_graph(scene, obs, ids):
    devices = {}
    for key, device in scene.devices.items():
        label = ids["entities"][key]
        devices[label] = {
            "type": scene.type(key),
            "position_m": scene.position(key).tolist(),
            "bounds": device["geometry"].get("bounds"),
            "behaviors": sorted(scene.skills(key)),
            "ports": [p["interface_id"] for p in device["contract"].get("interfaces", [])],
        }
    require(set(devices) == set(obs["instances"]), "STALE", "设备清单与观测不一致")
    graph = {
        "schema": "scene-affordances/2",
        "scene_id": scene.sid,
        "devices": devices,
        "model_sha256": scene.model_hash,
        "geometry_sources": scene.sources,
        "initial": obs["initial"],
        "connections": obs["connections"],
        "drive_groups": obs["drive_groups"],
        "slots": obs["slots"],
        "observation_sha256": digest(obs),
    }
    graph["sha256"] = digest(graph)
    return graph


class Network:
    def __init__(self, scene, order, sag):
        self.scene, self.order, self.sag = scene, order, sag
        self.steps = []
        self.roles = {}
        self.candidates = []
        self.parallel = []
        self.batches = order["quantity"] or 1
        self.batch_items = []
        self.meta = {}

    def step(self, name, actor, behavior, subject, start, end, *, after=None, repeat="batch", **data):
        n = len(self.steps) + 1
        sid = f"s{n:02}"
        dependencies = ([self.steps[-1]["id"]] if self.steps else []) if after is None else list(after)
        require(actor in self.scene.devices, "DEVICE", "工步引用未知设备 · " + actor)
        require(
            behavior in self.scene.skills(actor),
            "SKILL",
            f"{actor} 缺少可调度行为 {behavior}",
            device=actor,
            step=sid,
        )
        transition = {
            "id": "t" + str(n),
            "actor": actor,
            "behavior_id": behavior,
            "subject": subject,
            "from_loc": start,
            "to_loc": end,
            **data,
        }
        self.steps.append(
            {
                "id": sid,
                "name": name,
                "repeat": repeat,
                "after": dependencies,
                "transition_ids": [transition["id"]],
                "transitions": [transition],
            }
        )
        return sid

    def freeze(self):
        complete = set()
        for step in self.steps:
            require(
                set(step["after"]) <= complete and step["id"] not in complete,
                "DEPENDENCY",
                "工步依赖不完整",
                step=step["id"],
            )
            complete.add(step["id"])
        require(complete and self.batches <= 10000, "ORDER", "没有可执行工步或任务超出有限范围")
        rows = self.batch_items or [[f"M{i+1:02}"] for i in range(self.batches)]
        require(
            len(rows) == self.batches and sum(len(a) for a in rows) <= 10000, "COUNT", "批次数与订单不匹配"
        )
        seen = set()
        runs = []
        for i, items in enumerate(rows, 1):
            require(
                not seen.intersection(items) and len(set(items)) == len(items), "IDENTITY", "跨批物料标识重复"
            )
            seen.update(items)
            runs.append(
                {
                    "batch": i,
                    "items": items,
                    "steps": [s["id"] for s in self.steps if i == 1 or s["repeat"] != "once"],
                }
            )
        plan = {
            "schema_version": "process-step-dag/2",
            "scene_id": self.scene.sid,
            "sag_sha256": self.sag["sha256"],
            "order_sha256": digest(self.order),
            "steps": self.steps,
            "roles": self.roles,
            "metadata": self.meta,
            "batches": self.batches,
            "parallel_groups": self.parallel,
            "valid": True,
            "order_complete": True,
        }
        execution = {"runs": runs, "material_count": len(seen)}
        status = {
            "status": "produced",
            "route_valid": True,
            "steps_sha256": digest(plan),
            "execution_sha256": digest(execution),
        }
        return plan, execution, status


def plan_routes(scene, order, sag):
    net = Network(scene, order, sag)
    kind = order["kind"]
    if kind == "sort":
        sorting(net)
    elif kind == "transfer":
        transfer(net)
    elif kind == "weld":
        weld(net)
    elif kind == "storage":
        storage(net)
    else:
        industrial(net)
    return net


def one(items, purpose):
    require(len(items) == 1, "CAPABILITY", "需要唯一" + purpose + "，实际 " + str(len(items)))
    return items[0]


def transfer(net):
    scene = net.scene
    cargo = one(scene.of_type("workpiece"), "工件")
    material = scene.devices[cargo]
    require(material["parameters"].get("mass_kg", 0) > 0, "PARAMETER", cargo + " · 请先设置质量 mass_kg")
    belts = scene.of_type("conveyor")
    load = scene.position(cargo)
    feeders = []
    for key in belts:
        a, b = scene.point(key + ".entry"), scene.point(key + ".exit")
        d = np.subtract(b, a)
        t = float(np.dot(load - a, d) / np.dot(d, d))
        gap = float(np.linalg.norm(load - (a + d * t)))
        p = scene.devices[key]["parameters"]
        if 0 <= t <= 1 and gap <= p["width_m"] / 2 and abs(load[1] - a[1]) < 0.015:
            feeders.append(key)
    belt = one(feeders, "初始支承输送带（请将工件置于带面内）")
    receiver = net.order["requirements"].get("support")
    if not receiver:
        receiver = (
            belt
            if len(belts) == 1 or any(t in net.order["instruction"] for t in ("放回", "原带", "该带", "同一"))
            else one([k for k in belts if k != belt], "目标带")
        )
    require(receiver in belts, "BINDING", "放料支承不属于当前现场")
    arms = scene.of_type("robot_arm")
    require(arms and len(belts) <= 2, "CAPABILITY", "当前取放工位支持一至两条输送带")
    target = scene.point(receiver + ".center")
    robot = min(arms, key=lambda k: np.linalg.norm(scene.position(k) - target))
    require(
        len(arms) == 1 and (len(belts) == 1 or receiver != belt),
        "CAPABILITY",
        "有设备尚未绑定到该物理工位，请移除或重新分配",
    )
    net.roles.update(conveyor=belt, robot=robot, material=cargo, support=receiver)
    net.step("输送至带尾", belt, "transport_to_exit", cargo, cargo, belt + ".pick")
    net.step("抓取并移交", robot, "pick_and_place", cargo, belt + ".pick", receiver + ".center")


def sorting(net):
    check_stops(net.order)
    s = net.scene
    order = net.order
    source = one(
        [e for e in s.manifest["environment"] if e["kind"] == "finite_loaded_carrier_supply"], "供盘站"
    )
    pallet = source["carrier_template"]
    cargo = s.devices[pallet]["prefab"]["slots"]
    counts = Counter(q["appearance"]["semantic_category"] for q in cargo)
    require(
        set(counts) == set(order["destinations"]) and all(counts[c] == v for c, v in order["items"].items()),
        "COUNT",
        "订单与托盘槽位的类别数量不匹配",
    )
    require(len(cargo) * net.batches <= 10000, "COUNT", "订单超过一万件")
    first = source["target"].split(".")[0]
    lines = one(
        [g["members"] for g in s.manifest["drive_groups"].values() if first in g["members"]], "主线驱动组"
    )
    empty_lines = {
        e["source"].split(".")[0] for e in s.manifest["environment"] if e["kind"] == "empty_carrier_takeaway"
    }
    main = one(
        [k for k in lines if k in empty_lines and "transport_to_position" in s.skills(k)], "停盘控制设备"
    )
    edges = s.manifest.get("connections", [])
    path = [first]
    while path[-1] != main:
        neighbors = []
        for e in edges:
            for a, b in [(e["a"], e["b"]), (e["b"], e["a"])]:
                if (
                    a["instanceId"] == path[-1]
                    and b["instanceId"] in lines
                    and b["instanceId"] not in path
                    and a["interfaceId"] == "end_positive_x"
                    and b["interfaceId"] == "end_negative_x"
                ):
                    neighbors.append(b["instanceId"])
        require(
            len(neighbors) == 1,
            "BROKEN_SEAM",
            "主线缺少明确接缝 · " + path[-1] + ".end_positive_x",
            device=path[-1],
        )
        path.append(neighbors[0])
    require(not order["empty"] or order["empty"] == main + ".exit", "ORDER", "空盘出口与主线不一致")
    outlets = {k: v.split(".")[0] for k, v in order["destinations"].items()}
    require(
        all(k not in lines and s.type(k) == "conveyor" for k in outlets.values()),
        "ORDER",
        "分类目标不能占用主线",
    )
    arms = [k for k in s.of_type("robot_arm") if "pick_and_place" in s.skills(k)]
    require(len(arms) >= len(outlets), "CAPABILITY", "单停并行分拣缺少独立机械臂")
    candidates = []
    for assignment in permutations(arms, len(outlets)):
        cost = sum(
            np.linalg.norm(s.position(a) - s.point(b + ".entry"))
            for a, b in zip(assignment, outlets.values())
        )
        candidates.append((float(cost), dict(zip(outlets, assignment))))
    candidates.sort(key=lambda row: row[0])
    net.candidates = [{"assignment": a, "distance_m": cost} for cost, a in candidates]
    pairing = candidates[0][1]
    net.roles.update(
        source=source["source_device"], main=main, lines=path, pallet=pallet, arms=pairing, outlets=outlets
    )
    arrive = net.step(
        "入线并共享停靠",
        main,
        "transport_to_position",
        pallet,
        first + ".entry",
        "scene.sorting",
        via=[k + ".exit" for k in path[:-1]],
    )
    branches = []
    for cat, target in outlets.items():
        subject = pallet + "#" + cat
        net.step(
            cat + " 类逐槽抓放",
            pairing[cat],
            "pick_and_place",
            subject,
            "slots:" + cat,
            target + ".entry",
            after=[arrive],
            category=cat,
        )
        branches.append(
            net.step(
                cat + " 类出料", target, "transport_to_exit", subject, target + ".entry", target + ".exit"
            )
        )
    net.parallel.append([[net.steps[1]["id"], branches[0]], [net.steps[3]["id"], branches[1]]])
    net.step(
        "两支汇合，空盘退出",
        main,
        "transport_to_position",
        pallet,
        "scene.sorting",
        main + ".exit",
        after=branches,
    )
    net.batch_items = [[f"M{i+1:02}_{j+1:02}" for j in range(len(cargo))] for i in range(net.batches)]


def weld(net):
    scene = net.scene
    human = one(scene.of_type("human_operator"), "操作员")
    robot = one(scene.of_type("robot_arm"), "作业机械臂")
    table = one(scene.of_type("rotary_table"), "转台")
    source = one(scene.of_type("material_source_station"), "供料站")
    part = one(scene.of_type("workpiece"), "工件原型")
    slot = one(list(scene.devices[table]["locations"]), "工装")
    spec = scene.devices[table]["contract"]["type_specific_contract"]["indexing_policy"]
    net.roles.update(human=human, robot=robot, table=table, source=source, material=part, slot=slot)
    weld_angle(net.order, spec, table)
    net.meta.update(angle=spec["process_deg"], home=spec["home_deg"])
    net.step("操作员装夹", human, "carry_material", part, source + ".work", slot)
    net.step("负载分度", table, "rotate_to_station", part, slot, "indexed.work")
    net.step("对接并焊接", robot, "process_material", part, "indexed.work", "indexed.weld")
    net.step("回到人工工位", table, "rotate_to_station", part, "indexed.work", slot)
    net.step("卸件", human, "carry_material", part, slot, source + ".work")


def storage(net):
    scene = net.scene
    rack = one(scene.of_type("storage_rack"), "货架")
    source = one(
        [e for e in scene.manifest["environment"] if e["kind"] == "finite_material_supply"], "入库供料"
    )
    first = source["target"].split(".")[0]
    last = one([k for k in scene.of_type("conveyor") if k != first], "出库带")
    lifts = sorted(
        scene.of_type("lift_table"),
        key=lambda k: np.linalg.norm(scene.position(k) - scene.point(first + ".exit")),
    )
    require(len(lifts) == 2, "CAPABILITY", "出入库各需一台升降机")
    selected = storage_targets(rack, scene.devices[rack], net.order) or [
        f"{rack}.slot{i+1}" for i in range(net.batches)
    ]
    require(
        len(selected) == net.batches
        and len(set(selected)) == net.batches
        and all(s in scene.devices[rack]["locations"] for s in selected),
        "CAPACITY",
        "请检查货位数量、唯一性和库存容量",
    )
    material = one(scene.of_type("workpiece"), "箱体原型")
    net.roles.update(infeed=first, outfeed=last, lifts=lifts, rack=rack, material=material)
    net.meta["slots"] = selected
    net.step("进料", first, "transport_to_exit", material, first + ".entry", first + ".exit")
    net.step("带载入库", lifts[0], "transfer_material", material, first + ".exit", "rack.slots")
    net.step("按单出库", lifts[1], "transfer_material", material, "rack.slots", last + ".entry")
    net.step("出库交付", last, "transport_to_exit", material, last + ".entry", last + ".exit")
