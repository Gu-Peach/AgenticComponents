"""Parameterized workcell families. Every stage names a capability and actual location."""

import numpy as np
from collections import Counter
from scipy.optimize import linear_sum_assignment
from algorithms.contracts import require, Issue


def one(names, purpose):
    require(len(names) == 1, "CAPABILITY", "无法唯一确定" + purpose)
    return names[0]


def actor(ref):
    return ref.partition(".")[0]


def carrier(net):
    s = net.scene
    name = one([k for k, d in s.devices.items() if d.get("prefab")], "载具")
    slots = s.devices[name]["prefab"]["slots"]
    groups = {}
    for a in slots:
        category = a.get("category") or a["appearance"]["semantic_category"]
        groups.setdefault(category, []).append(a["id"])
    require(len(slots) * net.batches <= 10000, "COUNT", "物料展开超过上限")
    net.batch_items = [[f"M{j+1:02}_{i+1:02}" for i in range(len(slots))] for j in range(net.batches)]
    net.roles.update(carrier=name)
    net.meta.update(groups=groups, per_carrier={k: len(v) for k, v in groups.items()})
    return name, groups


def closest(s, keys, locs):
    require(len(keys) >= len(locs), "CAPABILITY", "装卸工位缺少操作设备")
    costs = [[np.linalg.norm(s.position(key) - s.point(loc)) for key in keys] for loc in locs]
    return {locs[i]: keys[j] for i, j in zip(*linear_sum_assignment(costs))}


def lane(s, belt):
    return next(
        (g["members"] for g in s.manifest.get("drive_groups", {}).values() if belt in g["members"]), [belt]
    )


def loading(net):
    s = net.scene
    load = net.order["kind"] == "load"
    cart, groups = carrier(net)
    stops = [
        ref
        for d in s.devices.values()
        for ref in d["locations"]
        if ".station" in ref or ref.endswith(".load")
    ]
    require(len(stops) == len(groups), "CAPACITY", "装卸工位与槽层数不一致")
    main = actor(stops[0])
    start = lane(s, main)[0] + ".entry"
    arms = closest(s, s.of_type("robot_arm"), stops)
    peers = [k for k, d in s.devices.items() if k + (".pick" if load else ".place") in d["locations"]]
    lines = closest(s, peers, stops)
    net.roles.update(main=main, stations=[])
    for cat, stop in zip(groups, stops):
        arm = arms[stop]
        line = lines[stop]
        feed = lane(s, line)
        station = {"category": cat, "arm": arm, "line": line, "stop": stop, "out": feed[-1]}
        net.roles["stations"].append(station)
        net.step("托盘分度 · " + cat, main, "transport_to_position", cart, start, stop)
        start = stop
        subject = cart + "#" + cat
        if load:
            net.step(
                "分支供料 · " + cat,
                line,
                "transport_to_position",
                subject,
                feed[0] + ".entry",
                line + ".pick",
            )
            net.step(
                "逐槽装载 · " + cat,
                arm,
                "pick_and_place",
                subject,
                line + ".pick",
                stop,
                slots=groups[cat],
                station=stop,
                fill=True,
            )
        else:
            net.step(
                "分层拆卸 · " + cat,
                arm,
                "pick_and_place",
                subject,
                stop,
                line + ".place",
                slots=groups[cat],
                station=stop,
            )
            net.step(
                "支线交付 · " + cat,
                feed[-1],
                "transport_to_exit",
                subject,
                line + ".place",
                feed[-1] + ".exit",
            )
    net.step("托盘送出", main, "transport_to_position", cart, start, main + ".exit")


def machining(net):
    s = net.scene
    cart, groups = carrier(net)
    arm = one(s.of_type("robot_arm"), "机械臂")
    station = one([p for d in s.devices.values() for p in d["locations"] if p.endswith(".station")], "停靠点")
    main = actor(station)
    tool = one(s.of_type("machine_tool"), "机床")
    net.roles.update(main=main, arm=arm, station=station, tool=tool)
    slots = one(list(groups.values()), "加工物料")
    net.step("托盘进站", main, "transport_to_position", cart, lane(s, main)[0] + ".entry", station)
    net.step(
        "逐槽装机",
        arm,
        "pick_and_place",
        cart + "#raw",
        station,
        tool + ".work",
        slots=slots,
        station=station,
    )
    net.step("加工", tool, "machine_material", cart + "#raw", tool + ".work", tool + ".work")
    net.step(
        "成品返回原槽",
        arm,
        "pick_and_place",
        cart + "#finished",
        tool + ".work",
        station,
        slots=slots,
        station=station,
        fill=True,
    )
    net.step("成品盘离线", main, "transport_to_position", cart, station, main + ".exit")


def bin_pick(net):
    s = net.scene
    net.batches = 1
    cart, groups = carrier(net)
    slots = one(list(groups.values()), "物料类别")
    one_bin = net.order["quantity"] == 1 and net.order["unit"] == "箱"
    require(
        net.order["quantity"] == len(slots) or one_bin,
        "CLARIFY",
        f"整箱清空需要处理 {len(slots)} 件，请确认件数或明确指定 1 箱",
    )
    arm = one(s.of_type("robot_arm"), "抓取机械臂")
    dest = one(
        [ref for d in s.devices.values() for ref in d["locations"] if ref.endswith(".place")], "皮带放料位"
    )
    out = lane(s, actor(dest))[-1]
    net.roles.update(arm=arm, place=dest, out=out)
    net.step("逐件取料", arm, "pick_and_place", cart + "#part", cart, dest, slots=slots, station=cart)
    net.step("交付并确认清箱", out, "transport_to_exit", cart + "#part", dest, out + ".exit")


def handoff(net):
    scene = net.scene
    source = one([i for i in scene.manifest["environment"] if i["kind"] == "finite_material_supply"], "供料")
    target = one(
        [
            loc
            for e in scene.manifest["environment"]
            if e["kind"] == "material_takeaway"
            for loc in e["sources"]
        ],
        "出口",
    )
    first, last = actor(source["target"]), actor(target)
    part = source["material_template"]
    giver = one(
        [k for k in scene.of_type("robot_arm") if k + ".handoff" in scene.devices[k]["locations"]],
        "交接机械臂",
    )
    receiver = one(
        [k for k in scene.of_type("robot_arm") if k != giver and "place_held_material" in scene.skills(k)],
        "接料机械臂",
    )
    net.roles.update(infeed=first, outfeed=last, material=part, giver=giver, receiver=receiver)
    net.step("直立进料", first, "transport_to_position", part, source["target"], first + ".exit")
    net.step("双臂头尾交接", giver, "pick_and_handoff", part, first + ".exit", giver + ".handoff")
    net.step("倒置放料", receiver, "place_held_material", part, giver + ".handoff", last + ".entry")
    net.step("倒置出线", last, "transport_to_position", part, last + ".entry", target)


def industrial(net):
    kind = net.order["kind"]
    handlers = {
        "load": loading,
        "unload": loading,
        "empty_bin": bin_pick,
        "machine": machining,
        "handoff": handoff,
    }
    if kind in handlers:
        handlers[kind](net)
    else:
        from .lines import production

        production(net)
