"""约束装配、分度、随工工具和机床的工位选择；执行者来自设备接口和共同工作空间。"""

from itertools import combinations, product
from math import dist

from .obligations import WorkOrder
from .routing import require, travel, path_cost, first
from .search import fact, movement


def dispatch(w, lot, point, previous, *, requires=()):
    """整件由具有卸料能力的执行者移到接料位，然后由输送线送往终点。"""
    net = w.net
    paths = []
    if net.owner(point) in w.sag["belts"]:
        for end in net.outlets(w.target(lot)):
            for route in net.paths(point, end):
                paths.append(travel(route, lot) + [net.delivered(lot, end, requires=requires)])
    else:
        for dest, end, path in net.receiving(w.target(lot)):
            for transfer in net.handling(point, dest, actor=w.rules.get("unloader")):
                candidate = [
                    movement(transfer, lot, 1, requires=requires),
                    *travel(path, lot),
                    net.delivered(lot, end),
                ]
                paths.append(candidate)
    shortest = first(paths, "总成卸料位置与出线端无法接续")
    feasible = [x for x in sorted(paths, key=path_cost) if path_cost(x) <= path_cost(shortest) * 1.25]
    return w.step("成品卸料与出线", feasible[:3], after=previous, claims=["deliver"], target=w.target(lot))


def index_to(w, table, source, dest, previous):
    edge = w.net.edge(source, dest, "index", table)
    return w.one("带载正向分度", [movement(edge, w.product, 1)], after=previous, claims=["index"])


def operating_tool(w, actor, before):
    """从工具实物的观测位置推导取还支架，持有状态绑定执行者。"""
    tools = [(k, m["tool_rack"]) for k, m in w.sag["materials"].items() if m.get("tool_rack")]
    require(len(tools) == 1, "无法唯一识别随工工具及其初始支架")
    tool, rack = tools[0]
    w.intake(tool)
    grip = w.net.edge(rack, rack, "tool_take", actor)
    release = w.net.edge(rack, rack, "tool_return", actor)
    held = fact("held", tool, actor)
    used = fact("used", tool, actor)
    take = movement(grip, tool, 1, consume=[fact("at", tool, rack)])
    take["effects"] = [held]
    sid = w.one("从支架取下工具", [take], after=before)
    put = {
        **release,
        "subject": tool,
        "units": 1,
        "requires": [held, used],
        "consume": [held],
        "effects": [fact("at", tool, rack), fact("tool_returned", tool, rack)],
    }
    return sid, held, used, put


def process_at(w, point, previous, kind=None, actor=None, *, shared=False, component=None):
    net = w.net
    tools = [
        e
        for e in net.by_op["process_tool"]
        if e["from_loc"] == point
        and (not actor or actor == e["actor"])
        and (not kind or kind in e["process_kinds"])
    ]
    ready = []
    for edge in tools:
        targets = [k for k in w.lots if edge["tool_role"] in w.sag["materials"][k]["process_targets"]]
        if targets:
            ready.append((edge, component if component in targets else targets[-1]))
    require(ready, f"{point} 缺少匹配 {actor or kind} 的加工接口")
    edge, part = ready[0]
    kind = edge["process_kinds"][0]
    who = edge["actor"]
    requirements = [fact("at", w.product, point)]
    if "assemble" in w.ops:
        requirements.extend(fact("assembled_on", x, net.owner(point)) for x in w.lots)
    effects = [fact("processed", part, kind)]
    put = None
    if "tool_return" in w.ops and kind == "fasten":
        sid, held, used, put = operating_tool(w, who, previous)
        previous = [sid]
        requirements.append(held)
        effects.append(used)
    process = {
        **edge,
        "subject": part,
        "units": 1,
        "requires": requirements,
        "consume": [],
        "effects": effects,
        "shared_fixture": shared,
    }
    sid = w.one(
        {"fasten": "总成紧固", "weld": "焊接加工", "press": "压装加工"}[kind],
        [process],
        after=previous,
        predicate="processed",
        claims=[kind, "process"],
    )
    if put:
        sid = w.one("工具归还原支架", [put], after=[sid], claims=["tool_return"], predicate="tool_returned")
    return sid


def rotary_work(w):
    """同一工装零位上件，加工后沿正向回到人员侧。"""
    net = w.net
    cells = []
    origin, prefix = w.intake(w.product)
    for actor in net.of_type("rotary_table"):
        cycle = net.devices[actor]["cycle"]
        if len(cycle) < 2:
            continue
        home = cycle[0]
        for put in net.handling(origin, home, kind="human_operator" if w.rules.get("human_feed") else None):
            for take in net.handling(home, origin, actor=put["actor"]):
                cells.append((actor, cycle, put, take))
    require(cells, "没有可往返上料车的分度位")
    table, cycle, put, take = min(cells, key=lambda item: item[2]["cost"])
    before = w.one("人员取件装夹", prefix + [movement(put, w.product, 1)], claims=["load"])
    work = [k for k in w.intent["operations"] if k in ("weld", "press", "fasten", "process")]
    require(len(work) == len(cycle) - 1, "分度加工工位数与工艺目标不匹配")
    for i, kind in enumerate(work):
        before = index_to(w, table, cycle[i], cycle[i + 1], [before])
        before = process_at(w, cycle[i + 1], [before], kind if kind != "process" else None)
    before = index_to(w, table, cycle[-1], cycle[0], [before])
    end = movement(take, w.product, 1, effects=[fact("returned", w.product, origin)])
    w.one("人员将焊后件送回原车", [end], after=[before], predicate="returned", claims=["return_source"])


def station_allocations(w, stages, parts, feeds, reserved):
    """有序分割连续装配层次，按总路程联合分配工位和操作者，避免同拍占用。"""
    net = w.net
    feasible = []
    for cuts in combinations(range(1, len(parts)), len(stages) - 1):
        boundaries = (0, *cuts, len(parts))
        menus = []
        for i, p in enumerate(stages):
            group = parts[boundaries[i] : boundaries[i + 1]]
            choices = []
            actors = set(net.of_type("robot_arm") + net.of_type("human_operator")) - reserved
            for actor in sorted(actors):
                edges = [net.handling(feeds[x], p, actor) for x in group]
                if all(edges):
                    choices.append([v[0] for v in edges])
            menus.append(choices)
        for allocation in product(*menus):
            actors = [moves[0]["actor"] for moves in allocation]
            if len(set(actors)) != len(actors):
                continue
            selected = sum(allocation, [])
            # 同时工作的人员和机械臂按取料、落料跨度分配。接近不同工位时优先短距离搬运。
            reach = sum(
                dist(net.locs[t["from_loc"]]["position"], net.locs[t["to_loc"]]["position"]) for t in selected
            )
            feasible.append((reach + path_cost(selected) * 0.10, selected))
    require(feasible, "分度工位找不到独立的执行者与装配层序组合")
    best = min(v for v, _ in feasible)
    return [row for cost, row in sorted(feasible, key=lambda item: item[0]) if cost <= best + 0.3][:3]


def assembly(w):
    net = w.net
    root = w.product
    family = w.sag["materials"][root]
    require(set([root, *family["components"]]) == set(w.lots), "总成成员未完整绑定")
    # 同型多套实体按契约的配套关系复用一张工步图，逐套锁定实物，不得重复领料。
    group = [root, *family["components"]]
    signature = [w.sag["materials"][k]["display_name"] for k in group]
    stock = []
    for key, m in w.sag["materials"].items():
        instance = [key, *m["components"]]
        if [w.sag["materials"][k]["display_name"] for k in instance] == signature:
            stock.append(instance)
    if not family["prefab"]:
        require(len(stock) >= (w.total or 1), "库存中的完整总成套数不足")
        for col, key in enumerate(group):
            chosen = [row[col] for row in stock[: w.total]]
            require(len(set(chosen)) == len(chosen), "同一实物重复用于多个总成")
            w.inventory_sets[key] = chosen
    table = next((k for k in net.of_type("rotary_table") if net.devices[k]["cycle"]), None)
    stages = net.devices[table]["cycle"] if table else []
    if w.rules.get("stations"):
        require(len(stages) == w.rules["stations"], "实际分度工位数和订单不同")
    base_on_belt = net.owner(net.origin(root)) in w.sag["belts"]
    feeds = {}
    feed_ids = {}
    prefixes = {}
    for lot in w.lots:
        start, prefix = w.intake(lot)
        if lot == root and base_on_belt:
            targets = [p for p in net.points("conveyor", ("dock",)) if net.paths(start, p)]
            require(targets, "总成基体没有在途加工停靠点")
            p = targets[0]
            prefix += travel(net.route(start, p), lot)
            feeds[lot] = p
            prefixes[lot] = prefix
            continue
        choices = net.pickup_paths(start)
        require(choices, f"{lot} 无备料位置")
        pickup, legs = min(choices, key=lambda x: path_cost(x[1]))
        feeds[lot] = pickup
        if legs:
            feed_ids[lot] = w.one("物料进线至取件位", prefix + travel(legs, lot))
            prefix = []
        prefixes[lot] = prefix
    processors = w.rules.get("processing_actors", [])
    processing = [k for k in w.intent["operations"] if k in ("fasten", "weld", "press", "process")]
    work = [(None, actor) for actor in processors] if processors else [(op, None) for op in processing]
    if table:
        count = len(stages) - len(work) - 1
        require(0 < count <= len(w.lots), "工位数量不足以完成装配、加工和卸料")
        reserved = set(processors)
        reserved.update(
            e["actor"]
            for e in net.by_op["process_tool"]
            if e["from_loc"] in stages[count:-1] and any(kind in processing for kind in e["process_kinds"])
        )
        reserved.update([w.rules.get("unloader")])
        for place, _, _ in net.receiving(w.target(root)):
            unloaders = net.handling(stages[-1], place, actor=w.rules.get("unloader"))
            if unloaders:
                reserved.add(unloaders[0]["actor"])
        variants = station_allocations(w, stages[:count], w.lots, feeds, reserved)
    elif base_on_belt:
        p = feeds[root]
        require(w.lots[0] == root, "在途装配必须先定位基体")
        variants = [
            [None]
            + [
                first([[t] for t in net.handling(feeds[x], p, kind="robot_arm")], "基件装配点不可达")[0]
                for x in w.lots[1:]
            ]
        ]
    else:
        benches = [
            sorted(
                (p for p in net.ports[k] if net.locs[p]["role"] == "fixture"),
                key=lambda p: net.locs[p]["position"][1],
            )
            for k in net.of_type("workbench")
        ]
        points = next((p for p in benches if len(p) == len(w.lots)), None)
        require(points, "工作台缺少有序装配位")
        entries = []
        for lot, p in zip(w.lots, points):
            hands = net.handling(feeds[lot], p)
            require(hands, f"{lot} 无法交到 {p}")
            entries.append(hands)
        variants = sorted(product(*entries), key=path_cost)[:3]
    before = None
    root_at = None
    stations = []
    for i, lot in enumerate(w.lots):
        if lot == root and base_on_belt:
            p = feeds[lot]
            parked = net.service(
                net.owner(p),
                "dock",
                root,
                p,
                behavior="transport_to_position",
                effects=[
                    fact("stopped_at", root, p),
                    fact("assembled", root, p),
                    fact("assembled_on", root, net.owner(p)),
                ],
            )
            before = w.one(
                "基件到站并停靠", prefixes[lot] + [parked], predicate="assembled", claims=["assemble"]
            )
            root_at = p
            continue
        dest = variants[0][i]["to_loc"]
        if table and root_at and root_at != dest:
            before = index_to(w, table, root_at, dest, [before])
            root_at = dest
        owner = net.owner(dest)
        if not stations or dest != stations[-1]:
            stations.append(dest)
        options = []
        for variant in variants:
            edge = variant[i]
            if edge["to_loc"] != dest:
                continue
            before_facts = [fact("at", root, root_at)] if root_at and lot != root else []
            action = movement(
                edge,
                lot,
                1,
                op="assemble",
                requires=before_facts,
                effects=[fact("assembled", lot, dest), fact("assembled_on", lot, owner)],
            )
            if lot != root:
                action["effects"] = action["effects"][1:] + [fact("attached", lot, root)]
            options.append(prefixes[lot] + [action])
        before = w.step(
            "装配" + w.sag["materials"][lot]["display_name"],
            options,
            after=[before, feed_ids.get(lot)],
            predicate="assembled",
            group="installation" if len(options) > 1 else None,
            claims=["assemble"],
        )
        if lot == root:
            root_at = dest
        if not feed_ids.get(lot):
            feed_ids[lot] = before
    needed = w.rules.get("parallel_feeds", 0)
    if needed:
        ready = list(dict.fromkeys(feed_ids.values()))
        require(len(ready) >= needed, "独立进料工步数不足")
        w.concurrent(ready[:needed])
    require(root_at, "总成没有基体位置")
    before = [before]
    if table:
        for i, (op, actor) in enumerate(work):
            point = stages[count + i]
            advance = index_to(w, table, root_at, point, before)
            root_at = point
            before = [
                process_at(
                    w,
                    point,
                    [advance],
                    op if op != "process" else None,
                    actor,
                    component=w.lots[i] if actor else None,
                )
            ]
        before = [index_to(w, table, root_at, stages[-1], before)]
        root_at = stages[-1]
    else:
        for op, actor in work:
            welders = w.rules.get("welders", 1) if op == "weld" else 1
            if welders > 1:
                actors = sorted(
                    {
                        e["actor"]
                        for e in net.by_op["process_tool"]
                        if e["from_loc"] == root_at and op in e["process_kinds"]
                    }
                )
                require(len(actors) >= welders, "并行焊接工具数量不足")
                before = [process_at(w, root_at, before, op, k, shared=True) for k in actors[:welders]]
                w.concurrent(before)
            else:
                before = [process_at(w, root_at, before, op, actor)]
    dispatch(
        w, root, root_at, before, requires=[fact("assembled_on", lot, net.owner(root_at)) for lot in w.lots]
    )


def machining(sag, intent):
    """按设备铭牌序号循环分配，空闲时优先卸料是调度条件，保留原工件身份。"""
    net = WorkOrder(sag, intent).net
    tools = [
        e
        for e in net.by_op["process_machine"]
        if "machine" in e["process_kinds"] and net.owner(e["from_loc"]) == e["actor"]
    ]
    numbers = intent["rules"].get("machine_order")
    if numbers:
        by_number = {net.devices[e["actor"]].get("equipment_number"): e for e in tools}
        require(all(n in by_number for n in numbers), "订单中的机台序号无对应设备")
        tools = [by_number[n] for n in numbers]
    require(tools, "机床没有加工口")
    plans = []
    for i, m in enumerate(tools):
        if intent["batches"]["count"] and i >= intent["batches"]["count"]:
            break
        w = WorkOrder(sag, intent, lane=i, period=len(tools))
        lot = w.product
        start, prefix = w.intake(lot)
        options = []
        for pickup, legs in net.pickup_paths(start):
            for e in net.handling(pickup, m["from_loc"], kind="robot_arm"):
                options.append(prefix + travel(legs, lot) + [movement(e, lot, 1)])
        before = w.step("毛坯进线与装夹", options)
        finish = w.sag["materials"][lot].get("finished_as")
        action = movement(m, lot, 1, effects=[fact("processed", lot, "machine")])
        action["finished_template"] = finish
        done = w.one("机床加工", [action], after=[before], predicate="processed", claims=["machine"])
        dispatch(w, lot, m["from_loc"], [done], requires=[fact("processed", lot, "machine")])
        w.trace["machine"] = {
            "actor": m["actor"],
            "first": i + 1,
            "stride": len(tools),
            "completed_first": bool(w.rules.get("priority")),
        }
        plans.append(w)
    return plans


def handoff(w):
    net = w.net
    lot = w.product
    regions = w.sag["materials"][lot]["grasp_regions"]
    require(len(regions) >= 2, "交接载荷缺少两个独立抓取接口")
    start, prefix = w.intake(lot)
    paths = []
    for pick, legs in net.pickup_paths(start):
        for give in net.outgoing[pick]:
            if give["op"] != "handoff":
                continue
            mid = give["to_loc"]
            for place, end, run in net.receiving(w.target(lot)):
                if net.owner(place) == net.owner(pick):
                    continue
                for receive in net.outgoing[mid]:
                    if (
                        receive["op"] != "place_held"
                        or receive["actor"] != give["partner"]
                        or receive["to_loc"] != place
                    ):
                        continue
                    held = fact("held", lot, receive["actor"])
                    take = movement(give, lot, 1)
                    take.update(
                        effects=[held],
                        grasp_regions=regions[:2],
                        device_path=[net.owner(pick), give["actor"], receive["actor"]],
                    )
                    put = movement(receive, lot, 1)
                    put.update(
                        requires=[held], consume=[held], device_path=[receive["actor"], net.owner(place)]
                    )
                    if "invert" in w.ops:
                        put["effects"].append(fact("inverted", lot, place))
                    paths.append(
                        prefix
                        + travel(legs, lot)
                        + [take, put]
                        + travel(run, lot)
                        + [net.delivered(lot, end)]
                    )
    if w.intent.get("schema_version") and paths:
        segments = []
        for path in paths:
            hand = next(i for i, t in enumerate(path) if t["op"] == "handoff")
            segments.append([path[:hand], path[hand : hand + 2], path[hand + 2 :]])
        lead = w.step("直立进料至交接取件位", [r[0] for r in segments], group="handoff")
        next_step = w.step(
            "异端交接与倒置放料",
            [r[1] for r in segments],
            group="handoff",
            after=[lead],
            claims=["handoff", "invert"],
        )
        w.step(
            "倒置输送并交付", [r[2] for r in segments], group="handoff", after=[next_step], claims=["deliver"]
        )
    else:
        w.step("双臂异端交接、翻转、出线", paths, claims=["handoff", "invert", "deliver"])
