"""以载具停靠和槽位占用为共同条件，联合检索到站、分流、装载、加工回槽与出线。"""

from itertools import permutations

from .obligations import WorkOrder, assignments
from .routing import path_cost, require, role, travel
from .search import fact, movement


def dock_step(w, start, prefix, dock, after=(), *, purpose="托盘进站停靠", ops=None):
    net, ref = w.net, w.product
    path = prefix + travel(net.route(start, dock, ops), ref)
    actor = net.owner(dock)
    stop = net.service(
        actor,
        "dock",
        ref,
        dock,
        behavior=net.devices[actor]["ops"].get("convey"),
        effects=[fact("stopped_at", ref, dock)],
        evidence=net.locs[dock]["origin"],
    )
    return w.one(purpose, path + [stop], after=after, predicate="stopped_at")


def load(edge, lot, n, ref, *, returning=False):
    p = edge["to_loc"]
    lock = fact("stopped_at", ref, p)
    t = movement(edge, lot, n, op="load_slot", requires=[lock])
    t["carrier"] = ref
    t["effects"] = [fact("on_carrier", lot, ref), fact("loaded", lot, ref)]
    if returning:
        t["requires"].extend([fact("unloaded", lot, ref), fact("processed", lot, "machine")])
        t["effects"].append(fact("returned_to_origin_slot", lot, ref))
    return t


def unload(edge, lot, n, ref):
    on = fact("on_carrier", lot, ref)
    return {
        **edge,
        "op": "unload_slot",
        "carrier": ref,
        "subject": lot,
        "units": n,
        "requires": [on, fact("stopped_at", ref, edge["from_loc"])],
        "consume": [on],
        "effects": [fact("at", lot, edge["to_loc"]), fact("unloaded", lot, ref)],
    }


def finish_carrier(w, dock, after, *, ops=None):
    ref, net = w.product, w.net
    empty = "exit_empty" in w.ops
    require(empty or "deliver" in w.ops or "park" in w.ops, "载具离场方式缺失")
    requirement = fact("carrier_empty" if empty else "carrier_full", ref)
    target = w.target(ref)
    if "park" in w.ops:
        parks = net.points("conveyor", ("park",))
        require(parks, "找不到末端停车接口")
        reverse = sorted(
            parks, key=lambda p: sum(t["cost"] for t in net.route(net.owner(p) + ".entry", p)), reverse=True
        )
        reachable = [p for p in reverse if net.paths(dock, p, ops)]
        require(reachable, "满载停靠点与当前工位之间不连通")
        point = reachable[w.lane % len(reachable)]
        w.trace["parking_positions"] = reachable
        finish = net.service(
            net.owner(point),
            "park",
            ref,
            point,
            behavior="transport_to_position",
            requires=[requirement],
            effects=[fact("parked", ref, point)],
        )
        return w.one(
            "满载驶入末端停车位",
            travel(net.route(dock, point, ops), ref) + [finish],
            after=after,
            predicate="parked",
            claims=["park"],
        )
    paths = []
    for point in net.outlets(target):
        for moves in net.paths(dock, point, ops):
            end = net.delivered(ref, point, empty=empty, requires=[requirement])
            paths.append(travel(moves, ref) + [end])
    return w.step(
        "空载具退出" if empty else "满载具交付",
        sorted(paths, key=path_cost)[:3],
        after=after,
        target=target,
        claims=["exit_empty" if empty else "deliver"],
    )


def docking_points(w, origin):
    net = w.net
    if net.locs[origin]["role"] == "fixed_carrier":
        return [origin]
    docks = []
    for p in net.points("conveyor", ("station", "load", "dock", "belt")):
        paths = net.paths(origin, p, net.shuttle_ops)
        if paths:
            docks.append((path_cost(paths[0]), p))
    named = [p for _, p in sorted(docks) if role(p) != "belt"]
    return named or [p for _, p in sorted(docks)]


def loading_options(w, lot, dock):
    n = w.quantity(lot)
    paths = []
    for p, legs in w.net.pickup_paths(w.net.origin(lot)):
        for edge in w.net.handling(p, dock, kind="robot_arm"):
            t = load(edge, lot, n, w.product)
            paths.append(travel(legs, lot, n) + [t])
    return paths


def unloading_options(w, lot, dock):
    n = w.quantity(lot)
    paths = []
    for point, dest, legs in w.net.receiving(w.target(lot)):
        for edge in w.net.handling(dock, point, actor=w.rules.get("unloader"), kind="robot_arm"):
            paths.append(
                [unload(edge, lot, n, w.product), *travel(legs, lot, n), w.net.delivered(lot, dest, n)]
            )
    return paths


def machine_cycle(w, lot, dock, after):
    """一个槽位循环包含取件、机床加工、取回同一件。数量记作重复次数。"""
    n = w.quantity(lot)
    choices = []
    for m in w.net.by_op["process_machine"]:
        p = m["from_loc"]
        if w.net.kind(w.net.owner(p)) != "machine_tool" or "machine" not in m["process_kinds"]:
            continue
        for put in w.net.handling(dock, p, kind="robot_arm"):
            for take in w.net.handling(p, dock, kind="robot_arm"):
                choices.append(
                    [
                        unload(put, lot, n, w.product),
                        movement(m, lot, n, effects=[fact("processed", lot, "machine")]),
                        load(take, lot, n, w.product, returning=True),
                    ]
                )
    require(choices, "受加工件缺少机床入料、取出或回原槽的可达路径")
    w.trace["per_item_cycle"] = {"units": n, "order": ["unload_slot", "process_machine", "load_slot"]}
    return w.step(
        "逐件入机、加工、回原槽",
        choices,
        after=after,
        repeat="per_item",
        claims=["machine", "return_slot"],
        predicate="returned_to_origin_slot",
    )


def serve_carrier(w, *, fixed_dock=None, actor=None):
    net, ref = w.net, w.product
    origin, prefix = w.intake(ref)
    docks = docking_points(w, origin)
    if fixed_dock:
        docks = [fixed_dock]
    require(docks, "来料载具无法到达任何停靠位置")
    fixed = net.locs[origin]["role"] == "fixed_carrier"
    if "return_slot" in w.ops:
        require(len(w.lots) == 1, "混合物料加工需指定回槽批的次序")
        supported = [
            p
            for p in docks
            if any(
                net.handling(p, e["from_loc"]) and net.handling(e["from_loc"], p)
                for e in net.by_op["process_machine"]
            )
        ]
        require(supported, "机床与载具之间未找到共同可达的抓放位置")
        dock = supported[0]
        before = dock_step(w, origin, prefix, dock)
        done = machine_cycle(w, w.lots[0], dock, [before])
        finish_carrier(w, dock, [done])
        return
    incoming = "load" in w.ops
    find = loading_options if incoming else unloading_options
    segmented = w.rules.get("sequential") or w.rules.get("stations", 1) > 1
    if segmented and len(docks) > 1:
        require(len(w.lots) == len(docks), "装卸分段数与在途作业工位数不同")
        visits = docks
    else:
        feasible = [p for p in docks if all(find(w, lot, p) for lot in w.lots)]
        require(feasible, "各物料与载具没有共同可用的停靠位置")

        def handling_cost(p):
            return sum(min(map(path_cost, find(w, lot, p))) for lot in w.lots)

        visits = [min(feasible, key=handling_cost)] * len(w.lots)
    if w.rules.get("stations"):
        require(len(set(visits)) == w.rules["stations"], "装载工位数量与订单不符")
    columns = []
    for lot, dock in zip(w.lots, visits):
        paths = find(w, lot, dock)
        if actor:
            paths = [p for p in paths if any(t["actor"] == actor for t in p)]
        require(paths, f"{lot} 在 {dock} 缺少装卸路径")
        columns.append(paths)

    def compatible(previous, path):
        if (
            not incoming
            and (w.rules.get("separate") or len(set(visits)) > 1)
            and any(p[-1]["to_loc"] == path[-1]["to_loc"] for p in previous)
        ):
            return False
        return True

    options = assignments(columns, compatible, limit=max(4, len(w.lots)))
    require(options, "装卸工位与交付去向之间没有兼容分配")

    # 对同等可行的组合优先无交叉、独立抓取。明显绕远的组合不进入闭集。
    def score(paths):
        arms = [e["actor"] for p in paths for e in p if e["op"] in ("load_slot", "unload_slot")]
        return sum(path_cost(p) for p in paths) + (len(arms) - len(set(arms))) * 1.5

    best = min(map(score, options))
    alternatives = [ps for ps in options if score(ps) <= best + max(0.5, 0.2 * best)]
    options = sorted(alternatives, key=score)
    previous = None
    position = origin
    stop = None
    done = []
    for i, (lot, dock) in enumerate(zip(w.lots, visits)):
        if not fixed and (stop is None or dock != position):
            stop = dock_step(w, position, prefix, dock, after=[previous], ops=net.shuttle_ops)
            position, prefix = dock, []
        paths = [row[i] for row in options]
        parents = [stop, previous if segmented else None]
        if incoming:
            _, source = w.intake(lot, w.quantity(lot))
            paths = [source + p for p in paths]
        if fixed and not incoming and w.intent.get("schema_version"):
            pick = w.step(
                "原位取件并放入接料带",
                [path[:1] for path in paths],
                after=parents,
                group="handling",
                claims=["unload"],
            )
            previous = w.step(
                "输送至指定出口交付",
                [path[1:] for path in paths],
                after=[pick],
                group="handling",
                claims=["deliver"],
                target=w.target(lot),
            )
            done.append(previous)
            continue
        previous = w.step(
            "到料并逐件装盘" if incoming else "卸件并分类交付",
            paths,
            after=parents,
            group="handling" if len(options) > 1 else None,
            claims=["load"] if incoming else ["unload", "deliver"],
            target=w.target(lot),
        )
        done.append(previous)
    if "keep_empty" in w.ops:
        require(fixed, "订单要求原位留空，但未找到固定容器初态")
        w.trace["stationary_empty"] = ref
    else:
        finish_carrier(w, position, done, ops=net.shuttle_ops)


def carrier_templates(sag, intent):
    w = WorkOrder(sag, intent)
    if not w.rules.get("alternate"):
        serve_carrier(w)
        return [w]
    # 每条装载线需要独立取料者和停靠位，并在末端重新汇合。
    origin = w.net.origin(w.product)
    docks = docking_points(w, origin)
    arms = w.net.of_type("robot_arm")
    require(len(arms) >= 2 and len(docks) >= len(arms), "交替作业缺少独立的装载位或抓取者")
    feasible = []
    for perm in permutations(docks, len(arms)):
        costs = []
        for arm, dock in zip(arms, perm):
            choices = [path for path in loading_options(w, w.lots[0], dock) if path[-1]["actor"] == arm]
            if choices:
                costs.append(min(path_cost(p) for p in choices))
        if len(costs) == len(arms):
            feasible.append((sum(costs), perm))
    require(feasible, "交替抓取没有覆盖全部来料线的匹配")
    _, matched = min(feasible)
    pairs = sorted(zip(arms, matched), key=lambda pair: len(w.net.route(origin, pair[1], w.net.shuttle_ops)))
    plans = []
    for i, (arm, dock) in enumerate(pairs):
        item = WorkOrder(sag, intent, lane=i, period=len(pairs))
        serve_carrier(item, fixed_dock=dock, actor=arm)
        item.trace["pickup_order"] = {
            "actor": arm,
            "first": i + 1,
            "stride": len(pairs),
            "units_per_carrier": sum(w.quantity(k) for k in w.lots),
        }
        plans.append(item)
    return plans
