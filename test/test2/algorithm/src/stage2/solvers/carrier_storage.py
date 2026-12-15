"""载具与仓储。槽位来自第一阶段批次账本，载具局部坐标随停位一起移动。"""

from collections import defaultdict
from itertools import permutations

import numpy as np

from ..geometry import Evidence, xyz
from ..problem import center, footprint, material_id, world_offset


def world_point(data, anchors, key):
    """只有显式求出的停位可替换固定点；禁止回退到模板中的示范坐标。"""
    return np.asarray(anchors[key] if key in anchors else data["locations"][key]["position"], dtype=float)


def carrier_level(data, t):
    """找出与本次入盘关联的升降高度。输送交接高度与装盘高度分别保存。"""
    target = t["to_loc"]
    levels = [
        data["devices"][p["actor"]].get("axis", {}).get("loading_height_m")
        for p in data["operations"]
        if p["op"] == "lift"
        and p["to_loc"] == target
        and p["subject"] == t.get("carrier")
        and any(x[0] == "levelled" for x in p["effects"])
    ]
    return next((x for x in levels if x is not None), None)


def packing_size(size, centers, deck, press):
    """按相邻槽距与承载范围选可用正交朝向。普通抓放保留竖直轴，推排优先充分利用横向节距。"""
    options = list(dict.fromkeys(permutations(size))) if press else [size, np.asarray(size)[[2, 1, 0]]]
    limits = deck[[0, 2]] - np.abs(centers[:, [0, 2]]).max(axis=0) * 2
    distances = np.abs(centers[:, None, :] - centers[None, :, :])
    for j, other in [(0, 2), (2, 0)]:
        gaps = distances[:, :, j][
            (distances[:, :, j] > 0.0001) & (distances[:, :, 1] < 0.0001) & (distances[:, :, other] < 0.0001)
        ]
        if gaps.size:
            limits[j // 2] = min(limits[j // 2], gaps.min())

    def key(choice):
        slack = limits - np.asarray(choice)[[0, 2]]
        return (min(float(slack.min()) + 0.001, 0), -abs(slack[0]) if press else 0)

    return np.asarray(max(options, key=key))


def shape_table(data, carrier):
    """对已有物料保留实测外廓和偏心原点；空槽按支承面、零件外廓推导中心。"""
    d = data["devices"][carrier]
    deck = np.asarray(d["geometry"]["bounds"]["size"])
    table = {}
    classes = defaultdict(list)
    # 整垛下叉交给分盘机构后，载具在装载位按水平甲板重定向。原 CAD 堆垛朝向不再适用。
    redocked = any(
        t["op"] == "agv_group" and material_id(t) == carrier and t.get("navigation")
        for t in data["operations"]
    )
    for s in data["carriers"][carrier]["slots"]:
        key = s["slot_id"]
        loc = d["locations"][carrier + "." + key]
        if loc["frame"] != "carrier_local_m":
            raise ValueError(f"槽位 {key} 未提供载具局部坐标")
        base = world_offset(d, loc["position"])
        if redocked:
            x, y, z = loc["position"]
            base = np.asarray([x, z, -y])
        row = {**s, "bottom": base, "layer": loc.get("support_layer", "deck"), "preloaded": False}
        raw = d["slots"][key].get("source_world")
        if raw:
            row.update(
                offset=center(raw["bounds"]) - d["geometry"]["world_position"],
                size=np.asarray(raw["bounds"]["size"]),
                preloaded=True,
            )
        else:
            classes[s["material_template"]].append(key)
        table[key] = row
    for material, keys in classes.items():
        size = data["devices"][material]["geometry"]["bounds"]["size"]
        press = any(t.get("columns") and material_id(t) == material for t in data["operations"])
        dims = packing_size(size, np.array([table[k]["bottom"] for k in keys]), deck, press)
        for key in keys:
            r = table[key]
            r.update(size=dims, offset=r["bottom"] + [0, dims[1] / 2, 0])
    return table


def slot_groups(data, table, t, cursors):
    """按实际批次的令牌顺序分组。每层、每排、每次夹取都占用自己的槽位。"""
    batch = t["batches"][0]
    run = next(r for r in data["execution"]["runs"] if r["batch"] == batch)
    lot = t["subject"].partition("#")[2]
    keys = [k for k, s in table.items() if s["category"] == lot]
    if t["op"] == "load_slot":
        keys = [k for k in run["slots"] if k in keys]
    cursor = (batch, t["carrier"], t["op"], lot)
    begin = cursors[cursor]
    end = begin + t["units"]
    cursors[cursor] = end
    chosen = keys[begin:end]
    n = t.get("grip_size", len(t.get("columns", [])) or 1)
    return [chosen[j : j + n] for j in range(0, len(chosen), n)]


def carrier_ledger(data):
    """同槽复装与上层先卸通过占用历史核验。初始实测槽的重叠外包盒不直接等同模型穿透。"""
    ev = Evidence()
    tables = {p: shape_table(data, p) for p in data["carriers"]}
    cursors = defaultdict(int)
    assignments = {}
    occupied = {}
    for t in data["operations"]:
        if t["op"] not in ("load_slot", "unload_slot"):
            continue
        p = t["carrier"]
        table = tables[p]
        load = t["op"] == "load_slot"
        first = t["batches"][0]
        current = occupied.setdefault((first, p), {k for k, r in table.items() if r["preloaded"]})
        dims = footprint(data["devices"][p])
        groups = slot_groups(data, table, t, cursors)
        count = sum(map(len, groups))
        ev.check(t, "allocated_units", -abs(count - t["units"]), 1, expected=t["units"], found=count)
        if t.get("grips") is not None:
            ev.check(t, "grip_partition", -abs(len(groups) - t["grips"]), 1, grips=len(groups))
        assignments[t["id"]] = []
        for group in groups:
            assignments[t["id"]].append([table[k] for k in group])
            for k in group:
                s = table[k]
                q, h = s["offset"], s["size"] / 2
                ev.check(t, "slot_occupancy", 0 if ((k in current) != load) else -1, slot=k)
                # 取出时任何仍有竖直覆盖的上层零件均会挡住该槽。
                peers = [table[o] for o in sorted(current - {k})]
                supports = []
                for other in peers:
                    overlap = h + other["size"] / 2 - np.abs(q - other["offset"])
                    if min(overlap[0], overlap[2]) <= 0.001:
                        continue
                    if other["offset"][1] > q[1] + h[1]:
                        ev.check(
                            t,
                            "upper_obstruction",
                            -min(overlap[0], overlap[2]),
                            0.02,
                            slot=k,
                            above=other["slot_id"],
                        )
                    if other["offset"][1] < q[1] - h[1]:
                        supports.append(other)
                    if load and not s["preloaded"] and overlap[1] > 0.002:
                        ev.check(
                            t,
                            "occupied_volume",
                            0.002 - float(overlap.min()),
                            0.002,
                            slot=k,
                            other=other["slot_id"],
                        )
                clearance = np.minimum(q - h - dims.min(axis=0), dims.max(axis=0) - q - h)[[0, 2]]
                ev.check(t, "deck_extent", float(clearance.min()) + 0.001, 0.01, slot=k)
                if s["preloaded"]:
                    # 有些料箱的实体半埋在槽内；绝对高度取测量模型，检查依赖关系及层序。
                    if s["layer"] != "deck":
                        ev.check(
                            t,
                            "layer_present",
                            0 if any(x["category"] == s["layer"] for x in supports) else -1,
                            slot=k,
                        )
                elif load:
                    surface = dims[:, 1].max()
                    if s["layer"] != "deck" or supports:
                        compatible = [
                            x for x in supports if x["category"] == s["layer"] or s["layer"] == "deck"
                        ]
                        if compatible:
                            surface = max(x["offset"][1] + x["size"][1] / 2 for x in compatible)
                        else:
                            ev.check(t, "layer_present", -1, slot=k)
                    gap = float(q[1] - h[1] - surface)
                    ev.check(t, "vertical_support", 0.005 - abs(gap), 0.005, slot=k, gap_m=gap)
                if load:
                    current.add(k)
                else:
                    current.discard(k)
        for other in (r for r in data["execution"]["runs"] if r["batch"] in t["batches"][1:]):
            run = next(r for r in data["execution"]["runs"] if r["batch"] == first)
            ev.check(
                t,
                "batch_slot_identity",
                0 if list(other["slots"]) == list(run["slots"]) else -1,
                batch=other["batch"],
            )
    return ev, assignments


def slot_points(data, t, groups, anchors, ev):
    """返回每次抓取或一次推排的有效中心、包络与支承点，同时保留每个物料的落点。"""
    load = t["op"] == "load_slot"
    ref = t["to_loc"] if load else t["from_loc"]
    base = world_point(data, anchors, ref).copy()
    level = carrier_level(data, t)
    if level is not None:
        base[1] = level
    result = []
    for j, group in enumerate(groups):
        positions = []
        for s in group:
            c = base + s["offset"]
            positions.append(c)
            ev.add(
                t,
                "slot_place" if load else "slot_pick",
                c,
                "carrier_transform",
                carrier=t["carrier"],
                slot=s["slot_id"],
                layer=s["layer"],
                reference=ref,
                grip=j + 1,
                support_m=xyz(c - [0, s["size"][1] / 2, 0]),
                size_m=xyz(s["size"]),
                batches=t["batches"],
            )
        pts = np.asarray(positions)
        half = np.asarray([s["size"] for s in group]) / 2
        low = (pts - half).min(axis=0)
        high = (pts + half).max(axis=0)
        result.append(((low + high) / 2, high - low, pts))
    return result


def storage(data, ev):
    """逐件保管、取出和终端缓存。检查多批任务实际不同的停车位置。"""
    rack = defaultdict(int)
    parked = []
    for t in data["operations"]:
        op = t["op"]
        if op == "park":
            for run in data["execution"]["runs"]:
                if run["batch"] not in t["batches"]:
                    continue
                for receipt in run["receipts"]:
                    if receipt["state"] != "parked":
                        continue
                    ref = receipt["target"]
                    pos = world_point(data, {}, ref)
                    size = np.asarray(data["devices"][material_id(t)]["geometry"]["bounds"]["size"])
                    ev.add(t, "park", pos, "batch_receipt", reference=ref, batch=run["batch"])
                    for old, prev, oldsize in parked:
                        gap = float(np.max(np.abs(pos - prev) - (size + oldsize) / 2))
                        ev.check(t, "park_clearance", gap, 0.01, point=ref, previous=old)
                    parked.append((ref, pos, size))
        if op not in ("store", "retrieve"):
            continue
        key = t["to_loc"] if op == "store" else t["from_loc"]
        point = world_point(data, {}, key)
        rack[key] += t["units"] * (1 if op == "store" else -1)
        device = data["devices"][t["actor"]]
        params = device["parameters"]
        size = np.asarray(data["devices"][material_id(t)]["geometry"]["bounds"]["size"])
        ev.add(
            t,
            "rack_slot" if op == "store" else "rack_pick",
            point,
            "calibrated",
            reference=key,
            units=t["units"],
            occupancy=rack[key],
        )
        capacity = device.get("rack_capacity") or params.get("capacity_per_cell")
        if isinstance(capacity, dict):
            capacity = (
                capacity.get("per_cell")
                if device.get("mounted_on") or t["units"] == 1
                else capacity.get("total")
            )
        if isinstance(capacity, int):
            ev.check(
                t, "rack_occupancy", min(rack[key], capacity - rack[key]), 1, point=key, capacity=capacity
            )
        if all(f"cell_{k}_m" in params for k in ["width", "height", "depth"]) and not device.get("axis"):
            gap = np.asarray([params["cell_width_m"], params["cell_height_m"], params["cell_depth_m"]]) - size
            ev.check(t, "rack_extent", gap.min(), 0.05, point=key)
    return ev
