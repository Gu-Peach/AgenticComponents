"""库存任务以入库实物为依据生成取回候选，区分单件生产、集中出库和成组交付。"""

from math import dist

import numpy as np

from .carrier_planning import dock_step, finish_carrier, load
from .obligations import WorkOrder, assignments
from .routing import require, travel, role, path_cost
from .search import fact, movement


def store(edge, lot, n):
    at = fact("at", lot, edge["from_loc"])
    return {
        **edge,
        "subject": lot,
        "units": n,
        "requires": [at],
        "consume": [at],
        "effects": [fact("stored", lot, edge["to_loc"])],
    }


def retrieve(net, edge, lot, n):
    cell = edge["from_loc"]
    stored = fact("stored", lot, cell)
    return {
        **edge,
        "subject": lot,
        "units": n,
        "requires": [stored],
        "consume": [stored],
        "effects": [fact("at", lot, edge["to_loc"]), fact("released_from_rack", lot, net.owner(cell))],
    }


def positioned(net, path, lot):
    """安装在轨道上的升降机，在接料及放料前分别完成水平、竖直定位。"""
    steps = []
    for edge in path:
        actor = edge["actor"]
        loc = edge["from_loc"]
        mount = net.devices[actor].get("mounted_on")
        if mount and edge["op"] in ("lift_accept_release", "lift_release"):
            point = loc if edge["op"] == "lift_accept_release" else edge["to_loc"]
            for drive, op, behavior in (
                (mount, "carry_rail", "move_to_position"),
                (actor, "lift", "lift_to_level"),
            ):
                steps.append(
                    net.service(
                        drive,
                        op,
                        lot,
                        loc,
                        behavior=behavior,
                        effects=[fact("aligned", drive, point)],
                        evidence="mounted_transfer_port",
                        pending_geometry=True,
                        device_path=[drive],
                    )
                )
            step = movement(edge, lot, 1, requires=[fact("aligned", axis, point) for axis in (mount, actor)])
            if edge["op"] == "lift_accept_release":
                step["device_path"] = [actor]
                if net.sag["schema_version"] == "scene-affordances/4":
                    # 空载对位保留为动作，不让货物在进入平台前“穿过”两根轴。
                    for alignment in steps[-2:]:
                        alignment["positioning_only"] = True
                    step["device_path"] = [net.owner(loc), actor]
        else:
            step = movement(edge, lot, 1)
        steps.append(step)
    return steps


def warehouse(sag, intent):
    w = WorkOrder(sag, intent, aggregate=True)
    net = w.net
    require(w.total and w.total > 0, "分层仓储需要入库件数")
    origin = net.origin(w.product)
    choices = []
    for put in net.by_op["store"]:
        cell = put["to_loc"]
        for take in net.outgoing[cell]:
            if take["op"] != "retrieve":
                continue
            for end in net.outlets(w.target(w.product)):
                for inbound in net.paths(origin, cell, net.gantry_ops):
                    for outbound in net.paths(take["to_loc"], end, net.gantry_ops):
                        choices.append((inbound, put, take, outbound, end))
    choices.sort(
        key=lambda r: (
            net.locs[r[1]["to_loc"]]["position"][1],
            path_cost(r[0]) + path_cost(r[3]),
            dist(net.locs[r[1]["to_loc"]]["position"], net.locs[origin]["position"]),
        )
    )
    selected = []
    levels = set()
    for joint in choices:
        site = joint[1]["to_loc"]
        level = round(net.locs[site]["position"][1], 3)
        if w.rules.get("levels") and level in levels:
            continue
        if any(v[1]["to_loc"] == site for v in selected):
            continue
        selected.append(joint)
        levels.add(level)
        if len(selected) == w.total:
            break
    require(len(selected) == w.total, "满足接放料接口和层数要求的库位不足")
    inbound_steps = []
    for i, (inbound, put, _, _, _) in enumerate(selected, 1):
        item = f"{w.product}#item{i}"
        _, prefix = w.intake(item)
        inbound_steps.append(
            w.one(
                f"第{i}件分层入库",
                prefix + positioned(net, inbound, item) + [store(put, item, 1)],
                predicate="stored",
                repeat="per_item",
                claims=["store"],
            )
        )
    for i, (_, _, take, outbound, end) in enumerate(selected, 1):
        item = f"{w.product}#item{i}"
        w.one(
            f"第{i}件按原身份取回并出库",
            [retrieve(net, take, item, 1), *positioned(net, outbound, item), net.delivered(item, end)],
            after=inbound_steps,
            repeat="per_item",
            claims=["retrieve", "deliver"],
        )
    w.trace["storage_levels"] = sorted(levels)
    w.trace["dispatch_sequence"] = "按来料身份顺序，订单未给出其他排列"
    return [w]


def cut_and_store(sag, intent):
    w = WorkOrder(sag, intent, aggregate=True)
    net = w.net
    n = w.total
    require(n, "累计出库需给出本单投入数量")
    ref = w.product
    start, prefix = w.intake(ref, n)
    # 机器具名加工点与分拣点分别定位，床身允许反送时才会出现回程边。
    cuts = [e for e in net.by_op["process_machine"] if "cut" in e["process_kinds"]]
    sites = [e for e in cuts if role(e["from_loc"]) == "cut"] or cuts
    options = []
    for op in sites:
        at = op["from_loc"]
        for point in net.ports[net.owner(at)]:
            if not any(
                e["op"] == "transfer" and net.kind(net.owner(e["to_loc"])) == "storage_rack"
                for e in net.outgoing[point]
            ):
                continue
            for inward in net.paths(start, at, net.gantry_ops):
                for back in net.paths(at, point):
                    options.append((inward, op, back, point))
    require(options, "没有可送入机床且可回到分拣工位的切割位置")
    inward, op, back, point = min(options, key=lambda row: path_cost(row[0]) + path_cost(row[2]))
    feeding = w.one("原料入线、起吊与送入加工位", prefix + travel(inward, ref, n))
    cut = movement(op, ref, n, effects=[fact("processed", ref, "cut")])
    cut["axes"] = net.devices[op["actor"]].get("cutting_axes", [])
    work = [cut] + travel(back, ref, n)
    for lot in w.lots:
        require(sag["materials"][lot].get("cut_from") == ref, "未找到子件与母材的包含关系")
        work[-1]["effects"].extend([fact("split_from", lot, ref), fact("at", lot, point)])
    done = w.one("切割后随床身返回分拣位", work, after=[feeding], claims=["cut"])
    # 为同一分拣点的所有物料联合分配独立料箱，且每个料箱必须能被指定搬运设备接走。
    columns = []
    for lot in w.lots:
        branches = []
        for put in net.by_op["store"]:
            cell = put["from_loc"]
            for handler in net.handling(point, cell, kind="robot_arm"):
                for release in net.outgoing[cell]:
                    if release["op"] != "retrieve":
                        continue
                    dock = release["to_loc"]
                    for move in net.outgoing[dock]:
                        if move["op"] != "agv_group" or not move.get("rack_pickup"):
                            continue
                        if (
                            w.rules.get("transport_actors")
                            and move["actor"] not in w.rules["transport_actors"]
                        ):
                            continue
                        for dest in net.outlets(w.target(lot)):
                            for route in net.paths(move["to_loc"], dest, (*net.line_ops, "agv_group")):
                                branches.append([handler, put, release, move, *route])
        columns.append(branches)
    options = assignments(
        columns,
        lambda prev, p: not w.rules.get("separate") or all(v[1]["actor"] != p[1]["actor"] for v in prev),
        limit=6,
    )
    require(options, "同一生产点与独立料箱无法组成可取回的完整分配")
    group = w.rules.get("group_size", n)
    require(n == group, "累计入箱数与一次整组交付量不同，缺少分组批次定义")
    stocks = []
    for col, lot in enumerate(w.lots):
        paths = []
        for row in options:
            arm, put = row[col][:2]
            paths.append([movement(arm, lot, n, requires=[fact("split_from", lot, ref)]), store(put, lot, n)])
        stocks.append(
            w.step("逐批分拣入箱", paths, after=[done], group="storage", claims=["store"], predicate="stored")
        )
    scraps = []
    for outlet in net.outlets(w.target(ref)):
        for route in net.paths(point, outlet, net.gantry_ops):
            if any(e["op"] == "lift_accept_release" for e in route):
                scraps.append(travel(route, ref, n) + [net.delivered(ref, outlet, n)])
    w.step("清走余料并送出", scraps, after=stocks, target=w.target(ref), claims=["deliver"])
    for col, lot in enumerate(w.lots):
        paths = []
        for row in options:
            _, _, release, agv, *rest = row[col]
            pull = retrieve(net, release, lot, group)
            ready = pull["effects"][1]
            pickup = movement(agv, lot, group, requires=[ready])
            pickup["consume"].append(ready)
            paths.append(
                [pull, pickup, *travel(rest, lot, group), net.delivered(lot, rest[-1]["to_loc"], group)]
            )
        sid = w.step(
            "集齐后一次整组提货交付",
            paths,
            after=stocks,
            group="storage",
            repeat="once_per_order",
            target=w.target(lot),
            claims=["group_ship", "retrieve", "mobile", "deliver"],
        )
        w.constraints.setdefault("group_sizes", []).append(
            {"goal": w.tasks[sid]["goal"], "count": group, "separate_storage": w.rules.get("separate", False)}
        )
    w.trace["accumulation"] = {"batches": n, "one_per_batch": w.lots, "group_size": group, "source": ref}
    return [w]


def row_loading(sag, intent):
    w = WorkOrder(sag, intent)
    net = w.net
    ref = w.product
    (lot,) = w.lots
    rows, size = w.rules["rows"], w.rules["row_size"]
    require(rows * size == w.quantity(lot), "排数、组内件数与载具槽数不符")
    pusher = next((k for k, d in net.devices.items() if d.get("transfer_kind") == "pusher"), None)
    lift = next((k for k, d in net.devices.items() if d.get("transfer_kind") == "powered_deck"), None)
    require(lift and pusher, "没有具备台面和横推能力的设备")
    dock = min(
        net.points("conveyor", ("dock",)),
        key=lambda p: dist(net.devices[lift]["position"][::2], net.locs[p]["position"][::2]),
    )
    axis = net.devices[pusher]["axis"]
    push = np.asarray(axis["axis_world"])
    center = np.asarray(net.locs[dock]["position"])
    points = net.points("conveyor", ("col",))
    require(len(points) == size and len({net.owner(p) for p in points}) == 1, "滚筒列数与横推组不符")
    for p in points:
        reach = (center - np.asarray(net.locs[p]["position"])) @ push
        require(axis["limits_m"][0] < reach < axis["limits_m"][1], "推板行程无法覆盖托盘")
    departure, prefix = w.intake(ref)
    arrival = dock_step(w, departure, prefix, dock)
    level = net.service(lift, "lift", ref, dock, effects=[fact("levelled", ref, dock)])
    ready = w.one("升降对齐装载面", [level], after=[arrival], claims=["lift"])
    before = ready
    group_paths = []
    for row in range(rows):
        start, feed = w.intake(lot, size)
        lanes = [net.route(start, p) for p in points]
        longest = max(lanes, key=len)
        stop = longest[-1]["to_loc"]
        stage = feed + travel(longest, lot, size)
        stage[-1]["columns"] = points
        staged = w.one("滚筒集齐一排", stage, after=[] if row == 0 else [before], repeat="per_row")
        group_paths.append(staged)
        motion = net.local(pusher, "push", stop, behavior="move_to_position", evidence="blade_axis_travel")
        motion.update(to_loc=dock, row=row + 1, columns=points)
        move = load(motion, lot, size, ref)
        move["requires"].append(fact("levelled", ref, dock))
        move["read_once"] = [move["requires"][-1]]
        before = w.one(
            "横推整排装载", [move], after=[staged, before], claims=["push", "load"], repeat="per_row"
        )
    if w.rules.get("parallel_feeds"):
        w.concurrent([arrival, group_paths[0]])
    raise_deck = net.service(
        lift,
        "lift",
        ref,
        dock,
        requires=[fact("carrier_full", ref)],
        effects=[fact("ready_to_depart", ref, dock)],
    )
    raised = w.one("满盘升至出料高度", [raise_deck], after=[before])
    finish_carrier(w, dock, [raised])
    return [w]
