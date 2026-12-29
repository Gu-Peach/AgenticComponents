"""Layout-driven station networks. Quantities and feeds come from the submitted order and inventory."""

import re
from algorithms.contracts import require, Issue
from .families import actor, carrier, lane, one


def assembly(n, e):
    layers = e["layers"]
    root = e["assembly_root"]
    n.batch_items = [[l["material"] for l in layers]]
    n.batches = 1
    n.roles["assembly"] = root
    feed = n.step("同步送入轮毂", e["infeed"], "transport_to_position", root, e["stock"][root], e["pickup"])
    physical = []
    for i, l in enumerate(layers):
        part = l["material"]
        held = part == root
        predecessors = ([feed] + physical[-1:]) if held else physical[-1:]
        physical.append(
            n.step(
                "就位 · " + part,
                e["robot"] if held else e["human"],
                "pick_and_place" if held else "carry_material",
                part,
                e["pickup"] if held else e["stock"][part],
                l["location"],
                after=predecessors,
            )
        )
    n.parallel.append([[feed], physical[:2]])
    last = layers[-1]
    n.step("换装紧固工具", e["robot"], "move_to_pose", e["tool"], e["rack"], e["coupling"])
    n.step("紧固轮毂", e["robot"], "process_material", root, e["coupling"], last["location"])
    n.step("总成下料", e["robot"], "pick_and_place", root, last["location"], e["deposit"])
    n.step("输送交付", e["outfeed"], "transport_to_position", root, e["deposit"], e["exit"])


def indexed(n, e):
    s = n.scene
    groups = e["groups"]
    require(n.batches == len(groups), "COUNT", "数量与可用成套物料不一致")
    n.batch_items = [g["parts"] for g in groups]
    n.meta["degrees"] = 360 / len(e["stations"])
    stations = e["stations"]
    n.roles.update(table=e["table"], unloader=e["unloader"])
    if e.get("feeds"):
        for f in e["feeds"]:
            key = f["pickup"]
            n.step(
                "零件供料", actor(key), "transport_to_position", str(f["part"]), f["source"], key, after=[]
            )
    else:
        n.roles["stock"] = {
            name: one(
                [k for d in s.devices.values() for k in d["locations"] if k.endswith("." + name)],
                "库存 " + name,
            )
            for g in groups
            for name in g["parts"]
        }
        for part in groups[0]["parts"]:
            n.step(
                "工装上料 · " + part,
                e["human"],
                "carry_material",
                part,
                n.roles["stock"][part],
                stations[0],
                variants=[n.roles["stock"][g["parts"][groups[0]["parts"].index(part)]] for g in groups],
            )
    for i, st in enumerate(stations):
        if i:
            n.step("分度至 " + st, e["table"], "rotate_to_station", "assembly", stations[i - 1], st, arc=True)
        for task in e.get("installation", []):
            if st != task["station"]:
                continue
            k = task["actor"]
            n.step(
                "安装零件",
                k,
                "carry_material" if s.type(k) == "human_operator" else "pick_and_place",
                str(task["part"]),
                task["pickup"],
                st,
            )
        for task in e["operations"]:
            if task["station"] == st:
                n.step(
                    "工序 · " + task["point"],
                    task["robot"],
                    "process_material",
                    str(task["part"]),
                    st,
                    st,
                    process=task["point"],
                )
    n.step("完成件出夹具", e["unloader"], "pick_and_place", "assembly", stations[-1], e["placement"])
    n.step("送出总成", actor(e["exit"]), "transport_to_position", "assembly", e["placement"], e["exit"])
    n.meta["beats"] = [
        {st: groups[b - i]["root"] for i, st in enumerate(stations) if 0 <= b - i < len(groups)}
        for b in range(len(groups) + len(stations) - 1)
    ]


def push(n, e):
    c, groups = carrier(n)
    columns = e["columns"]
    slots = one(list(groups.values()), "箱型")
    width = len(columns)
    require(len(slots) % width == 0 and n.batches == 1, "COUNT", "来料无法组成整排")
    rows = [slots[i : i + width] for i in range(0, len(slots), width)]
    n.meta["rows"] = rows
    dock = n.step(
        "空盘进站", e["deck"], "transport_to_position", c, e["pallet_line"][0] + ".entry", e["dock"]
    )
    adjust = n.step("调整支承高度", e["lift"], "lift_to_level", c, e["dock"], "platform.low")
    last = None
    for i, row in enumerate(rows):
        colsteps = []
        for col, slot in zip(columns, row):
            colsteps.append(
                n.step(
                    "逐箱成排",
                    e["roller"],
                    "transport_to_position",
                    slot,
                    e["material_line"][0] + ".entry",
                    col,
                    after=[last] if last else [],
                )
            )
            last = colsteps[-1]
        if not i:
            n.parallel.append([[dock, adjust], colsteps])
        last = n.step(
            f"横推第 {i+1} 排",
            e["pusher"],
            "move_to_position",
            f"row{i+1}",
            columns[0],
            "row." + str(i + 1),
            after=[last, adjust] if not i else [last],
            row=i,
        )
    n.step("提升满盘", e["lift"], "lift_to_level", c, "platform.low", "platform.high")
    n.step(
        "经转弯线交付",
        e["deck"],
        "transport_to_position",
        c,
        "platform.high",
        e["exit"],
        via=[k + ".end" for k in e["pallet_line"][3:-1]],
    )


def turning(n, e):
    from ..intent import dispatch_order

    assignments = e["dispatch_order"]
    dispatch_order(n.order, assignments)
    n.meta["assignment"] = [assignments[i % len(assignments)] for i in range(n.batches)]
    n.roles.update(arm=e["robot"], machines=assignments)
    feed = n.step(
        "毛坯呈送", e["infeed"], "transport_to_position", "blank", e["infeed"] + ".entry", e["pickup"]
    )
    branches = []
    for machine in assignments:
        chuck = machine + ".chuck"
        load = n.step(
            "装机 " + machine, e["robot"], "pick_and_place", machine, e["pickup"], chuck, after=[feed]
        )
        cut = n.step("车削 " + machine, machine, "machine_material", machine, chuck, chuck)
        unload = n.step("成品卸机", e["robot"], "pick_and_place", machine, chuck, e["deposit"])
        out = n.step("成品交付", e["outfeed"], "transport_to_position", machine, e["deposit"], e["exit"])
        branches.append([load, cut, unload, out])
    n.parallel.append(branches)


def line_weld(n, e):
    n.batches = 1
    n.batch_items = [[e["root"], e["member"]]]
    n.step(
        "车体进入工装",
        e["line"],
        "transport_to_position",
        e["root"],
        lane(n.scene, e["line"])[0] + ".entry",
        e["dock"],
    )
    load = n.step("装配顶架", e["loader"], "pick_and_place", e["member"], e["rack"], e["dock"])
    welding = [
        n.step(
            "点焊 · " + op["point"],
            op["robot"],
            "process_material",
            e["member"],
            e["dock"],
            "weld." + op["point"],
            after=[load],
        )
        for op in e["operations"]
    ]
    n.parallel.append([[item] for item in welding])
    n.step("整车出线", e["line"], "transport_to_position", e["root"], e["dock"], e["exit"], after=welding)


def wrapping(n, e):
    cart, groups = carrier(n)
    n.step("送入托盘垛", "Supply", "transport_to_position", cart, "Supply", "Supply.pickup", repeat="once")
    n.step("叉车移交空盘", "Fork", "transport_group", cart, "Fork.stack", "Fork.main", repeat="once")
    gate = n.step(
        "挡停分盘", "Gate", "transport_to_position", cart, "Main.entry", e["stack_stop"], repeat="once"
    )
    lanes = []
    arms = []
    for side in e["sides"]:
        arm = side["robot"]
        for buf, bay in zip(side["buffers"], side["bays"]):
            load = bay + ".load"
            dock = n.step("空盘入位", bay, "transport_to_position", cart, e["stack_stop"], load, after=[gate])
            feed = n.step(
                "缓存箱体", buf, "transport_to_position", "box", side["source"] + ".out", buf + ".pick"
            )
            box = n.step(
                "分层码垛",
                arm,
                "pick_and_place",
                "box",
                buf + ".pick",
                load,
                slots=groups["box"],
                station=load,
                fill=True,
            )
            pad = n.step(
                "层间隔板",
                arm,
                "pick_and_place",
                "pad",
                side["magazine"] + ".top",
                load,
                slots=groups["pad"],
                station=load,
                fill=True,
            )
            lanes.append(
                n.step(
                    "移出满盘", "WrapDeck", "transport_to_position", cart, load, "WrapDeck.wrap", logical=True
                )
            )
            arms.append([dock, feed, box, pad])
    n.parallel.append(arms)
    n.step("转台缠膜", "Wrap", "rotate_to_station", cart, "WrapDeck.wrap", "WrapDeck.wrap", after=lanes)
    n.step("移至转角", "TurnDeck", "transport_to_position", cart, "WrapDeck.wrap", "TurnDeck.turn")
    n.step("转向", "Turn", "rotate_to_station", cart, "TurnDeck.turn", "TurnDeck.turn")
    n.step("转运甲板", "RailDeck", "transport_to_position", cart, "TurnDeck.turn", "RailDeck.receive")
    n.step("横移出站", "Rail", "move_to_location", cart, "Rail.receive", "Rail.send")
    n.step("叉车接驳", "Pickup", "transport_to_position", cart, "Rail.send", "Pickup.fork")
    n.step("满盘搬运", "Fork", "transport_group", cart, "Fork.full", "Fork.end")
    n.step("出料交付", "End", "transport_to_position", cart, "End.receive", "End.exit")


def cutting(n, e):
    g = e["gauges"]
    n.batches = e["threshold"]
    n.batch_items = [
        [a + f"{j+1:02}" for a in ["S"] + [b["category"] for b in e["bins"]]] for j in range(n.batches)
    ]
    n.step("板料进线", e["feed"], "transport_to_position", "sheet", "Feed.entry", g["feed"])
    n.step("龙门搬板", e["gantry"], "move_to_location", "sheet", g["feed"], g["sort"])
    n.step("进入切割位", e["table"], "transport_to_position", "sheet", g["sort"], g["cut"])
    n.step("切出轮廓", e["laser"], "machine_material", "sheet", g["cut"], g["cut"])
    n.step("回分拣位", e["table"], "transport_to_position", "sheet", g["cut"], g["sort"])
    for box in e["bins"]:
        n.step(
            "分拣 " + box["category"], e["robot"], "pick_and_place", box["category"], g["sort"], box["point"]
        )
    n.step("移走骨架", e["gantry"], "move_to_location", "sheet", g["sort"], g["waste"])
    scrap = n.step("骨架回收", e["waste"], "transport_to_position", "sheet", g["waste"], e["waste"] + ".exit")
    lanes = []
    for box in e["bins"]:
        k = box["category"]
        agv = n.step(
            "满箱集运 " + k,
            e["agv"],
            "transport_group",
            k,
            box["pickup"],
            g["agv_target"],
            after=[scrap],
            repeat="after_all",
        )
        out = n.step(
            "批量交付 " + k,
            e["terminal"],
            "transport_to_position",
            k,
            g["drop"],
            e["terminal"] + ".exit",
            repeat="after_all",
        )
        lanes.append([agv, out])
    n.parallel.append(lanes)


def dual(n, e):
    cart, groups = carrier(n)
    require(n.batches == len(e["parking_points"]), "COUNT", "满盘数与末端停车点不一致")
    lanes = []
    for line in e["lanes"]:
        who = line["conveyor"]
        enter = n.step(
            "空盘接入",
            e["infeed"],
            "transport_to_position",
            cart,
            e["infeed"] + ".source",
            e["infeed"] + ".receive",
            after=[],
        )
        shift = n.step(
            "分流", e["input_shuttle"], "move_to_location", cart, e["infeed"] + ".receive", line["in_rail"]
        )
        ready = n.step("空盘定位", who, "transport_to_position", cart, line["in_rail"], line["load"])
        feed = n.step("箱体进料", e["box_line"], "transport_to_position", "box", e["source"], line["pickup"])
        pick = n.step(
            "抓取码放",
            line["robot"],
            "pick_and_place",
            "box",
            line["pickup"],
            line["load"],
            slots=groups["box"],
            station=line["load"],
            fill=True,
        )
        merge = n.step("合线", who, "transport_to_position", cart, line["load"], who + ".merge")
        leave = n.step(
            "移交满盘",
            e["output_shuttle"],
            "move_to_location",
            cart,
            line["out_rail"],
            e["output_shuttle"] + ".out",
        )
        lanes.append([enter, shift, ready, feed, pick, merge, leave])
    n.parallel.append(lanes)
    for place in e["parking_points"]:
        n.step(
            "满盘停靠",
            e["exit_line"],
            "transport_to_position",
            cart,
            e["output_shuttle"] + ".out",
            place,
            after=[row[-1] for row in lanes],
            logical=True,
        )


def production(n):
    env = n.scene.manifest["environment"][0]
    kind = n.order["kind"]
    handlers = {
        "assemble": assembly,
        "index": indexed,
        "push": push,
        "turn": turning,
        "line_weld": line_weld,
        "wrap": wrapping,
        "cut": cutting,
        "dual_load": dual,
    }
    require(kind in handlers, "CAPABILITY", "没有与该布局对应的设备组合")
    n.roles["line"] = env
    handlers[kind](n, env)
    require(n.batches == n.order["quantity"], "COUNT", "请求数量与当前工装或可用库存不符")
