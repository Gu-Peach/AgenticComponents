"""利用槽型、缓存支线与轴安装关系组合多工位装盘、成组取放和包装后的移动交付。"""

from collections import defaultdict
from itertools import groupby, zip_longest
from math import dist

from .carrier_planning import load
from .obligations import WorkOrder
from .routing import Network, first, require, role, travel, path_cost
from .search import fact, movement


def truck_route(net, a, b):
    """车体导航点按与叉取/落料端的平面距离配对，将实际位姿及寻路留在阶段二。"""
    choices = []
    for vehicle in net.of_type("agv"):
        length = max(net.devices[vehicle]["bounds"]["size"][::2])
        load_length = max(max(net.devices[c]["bounds"]["size"][::2]) for c in net.sag["carriers"])
        dist_to = lambda x, y: dist(net.locs[x]["position"][::2], net.locs[y]["position"][::2])
        starts = [p for p in net.ports[vehicle] if dist_to(p, a) <= (length + load_length) / 2]
        ends = [p for p in net.ports[vehicle] if dist_to(p, b) <= (length + load_length) / 2]
        for u in starts:
            for v in ends:
                if u == v:
                    continue
                edge = net.local(vehicle, "agv_group", a, evidence="mobile_dock_candidate", navigation=[u, v])
                edge.update(to_loc=b, cost=dist_to(a, u) + dist_to(v, b))
                choices.append(edge)
    return min(choices, key=lambda e: e["cost"]) if choices else None


def stack_feed(w, stop):
    net = w.net
    ref = w.product
    stack = w.sag["carriers"][ref].get("stock")
    require(stack and len(stack["nodes"]) >= w.total, "已观测的整垛库存不足")
    origin, initial = w.intake(ref, w.total)
    options = []
    for pickup in net.ports[stack["support"]]:
        if role(pickup) != "pickup":
            continue
        for source in net.points("conveyor", ("entry",)):
            inbound = net.paths(source, stop)
            vehicle = truck_route(net, pickup, source)
            if inbound and vehicle:
                options.append(net.route(origin, pickup) + [vehicle] + inbound[0])
    path = first(options, "整垛来料位与分盘器之间没有可用的移动运输路径")
    actions = initial + travel(path, ref, w.total)
    actions[-1]["effects"].append(fact("stack_ready", ref, stop))
    return w.one(
        "整垛送至分盘器", actions, repeat="once_per_order", predicate="stack_ready", claims=["mobile"]
    )


def wrapping_outfeed(w, dock, before):
    net, ref = w.net, w.product
    wrapper = next(
        (k for k, v in net.devices.items() if v.get("equipped_process", {}).get("kind") == "wrap"), None
    )
    require(wrapper, "缺少缠膜机构的模型绑定")
    site = net.devices[wrapper]["support"]
    moves = travel(net.route(dock, site), ref)
    angles = net.devices[wrapper]["indexing"].get("stations_deg", [])
    require(len(angles) >= 2, "缠膜机构缺少回转角")
    for i, angle in enumerate(angles[1:] + angles[:1]):
        effects = [fact("processed", ref, "wrap")] if i == len(angles) - 1 else []
        moves.append(
            net.service(
                wrapper,
                "index",
                ref,
                site,
                requires=[fact("carrier_full", ref)],
                effects=effects,
                angle_deg=angle,
                evidence="wrapper_rotation",
                device_path=[wrapper],
            )
        )
    wrapped = w.one("满盘回线并缠膜一周", moves, after=[before], claims=["wrap"], predicate="processed")
    # 只使用沿转台出口与横移台相衔接的滚筒；不能从包装工位直接跳到交付端。
    paths = []
    for turn in net.of_type("rotary_table"):
        support = net.devices[turn].get("support")
        if not support or turn == wrapper:
            continue
        for pickup in net.points("conveyor", ("fork", "pickup")):
            for back in net.paths(support, pickup, net.shuttle_ops):
                for arrive in net.paths(site, support):
                    path = travel(arrive, ref)
                    path.append(
                        net.service(
                            turn,
                            "index",
                            ref,
                            support,
                            angle_deg=net.devices[turn]["indexing"]["process_deg"],
                            requires=[fact("processed", ref, "wrap")],
                            evidence="indexed_deck",
                        )
                    )
                    paths.append(path + travel(back, ref))
    out = first(paths, "缠膜后的转向与横移机构未衔接叉取位")
    ready = w.one("转向与横移出料", out, after=[wrapped])
    pickup = out[-1]["to_loc"]
    options = []
    for end in net.outlets(w.target(ref)):
        for receive in net.ports[net.owner(end)]:
            if role(receive) not in ("receive", "entry"):
                continue
            edge = truck_route(net, pickup, receive)
            if edge:
                for path in net.paths(receive, end):
                    options.append(
                        [
                            movement(edge, ref, 1),
                            *travel(path, ref),
                            net.delivered(
                                ref, end, requires=[fact("carrier_full", ref), fact("processed", ref, "wrap")]
                            ),
                        ]
                    )
    w.step("叉车取满盘送至交付带", options, after=[ready], claims=["mobile", "deliver"], target=w.target(ref))


def packing_templates(sag, intent):
    """按机械臂覆盖的独立装载位分配周期分支，层序由实际槽位的连续同类区间确定。"""
    net = Network(sag)
    ref = intent["product"]
    rules = intent["rules"]
    carrier = sag["carriers"][ref]
    require(intent["batches"]["count"], "整垛跨工位分配需要已知托盘数")
    groups = [
        (key, len(list(cells)))
        for key, cells in groupby(
            carrier["slots"], key=lambda x: x["material_template"] + "#" + x["category"]
        )
    ]
    require(sum(n for _, n in groups) == carrier["capacity"], "槽位不完整")
    layer = rules.get("per_layer", max(n for _, n in groups))
    layers = rules.get("layers", sum(n == layer for _, n in groups))
    require(
        [n for _, n in groups] == [layer if i % 2 == 0 else 1 for i in range(2 * layers - 1)],
        "层间垫件和整层装载数量错误",
    )
    dispenser = next(
        (k for k, d in net.devices.items() if d.get("transfer_kind") == "pallet_dispenser"), None
    )
    require(dispenser, "整垛载具缺少逐盘放行机构")
    stops = net.points("conveyor", ("stop",))
    require(stops, "分盘器缺少辊道停位")
    stop = min(
        stops, key=lambda p: dist(net.devices[dispenser]["position"][::2], net.locs[p]["position"][::2])
    )
    bays = defaultdict(list)
    for dock in net.points("conveyor", ("load",)):
        if not net.paths(stop, dock):
            continue
        feeds = defaultdict(lambda: defaultdict(list))
        for lot in intent["lots"]:
            for start in net.carriers(lot.split("#")[0]):
                for pickup, legs in net.pickup_paths(start):
                    for arm in net.handling(pickup, dock, kind="robot_arm"):
                        feeds[arm["actor"]][lot].append((start, legs, arm))
        for actor, catalog in feeds.items():
            if all(lot in catalog for lot in intent["lots"]):
                bays[actor].append((dock, catalog))
    require(len(bays) >= 2 if rules.get("two_sides") else bool(bays), "独立侧线与层间物料不同时可达")
    scheduled = []
    for group in zip_longest(*(sorted(bays[actor]) for actor in sorted(bays))):
        scheduled.extend(pair for pair in group if pair)
    plans = []
    for i, (dock, feeds) in enumerate(scheduled[: intent["batches"]["count"]]):
        w = WorkOrder(sag, intent, lane=i, period=len(scheduled))
        supply = stack_feed(w, stop)
        release = net.service(
            dispenser,
            "lift",
            ref,
            stop,
            requires=[fact("stack_ready", ref, stop)],
            effects=[fact("dispensed", ref, stop)],
            evidence="pallet_dispenser",
        )
        to_bay = travel(net.route(stop, dock), ref)
        stop_event = net.service(
            net.owner(dock),
            "dock",
            ref,
            dock,
            behavior="transport_to_position",
            effects=[fact("stopped_at", ref, dock)],
        )
        before = w.one(
            "底部分盘并驶入装载位", [release, *to_bay, stop_event], after=[supply], predicate="stopped_at"
        )
        for j, (lot, n) in enumerate(groups):
            grip = rules.get("grip", 1) if n == layer else 1
            require(n % grip == 0, "组内件数不能整除每层载荷")
            choices = []
            starts = set()
            for start, path, arm in feeds[lot]:
                starts.add(start)
                route = travel(path, lot, n)
                action = load(arm, lot, n, ref)
                action.update(grip_size=grip, grips=n // grip)
                choices.append(route + [action])
            require(len(starts) == 1, "同一装载位有多处供料，需联合绑定供料出口")
            _, prefix = w.intake(lot, n, next(iter(starts)))
            choices = sorted(choices, key=path_cost)
            feasible = [
                prefix + p for p in choices if p[-1]["cost"] <= min(x[-1]["cost"] for x in choices) + 0.25
            ]
            before = w.step(
                f"第{j//2+1}层分组码放" if n == layer else "铺放层间垫板",
                feasible,
                after=[before],
                claims=["load"],
                repeat="per_layer",
            )
        wrapping_outfeed(w, dock, before)
        w.trace["pallet_stock"] = {
            "cycles": w.repeats,
            "dock": dock,
            "nodes": carrier["stock"]["nodes"][i : w.total : w.period],
        }
        plans.append(w)
    return plans
