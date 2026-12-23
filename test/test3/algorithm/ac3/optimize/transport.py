"""Combine transport transitions with machine services using explicit synchronization."""

from ac3.core import require, one
from ac3.generation.tree import (
    seq,
    par,
    loop,
    carrier_task,
    position,
    release,
    invoke,
    quantity,
    pick,
    home,
    jobs_task,
    subject,
)
from .graph import Network


def pushing(x):
    env = x.env
    g = Network(carrier_task(x))
    pallet = one(x.pallets)
    dock = x.op("dock")
    low, high = x.ops("lift")

    def set_height(a):
        pt = one(p for p in x.points if p["transition"] == a["transition"] and p["role"] == "lift")
        return invoke(a, move_to_level=quantity(pt["position_m"][1]))

    g.add(
        "align",
        "空盘到位并对准装盘面",
        [position(dock, pallet, dock["target"], env["deck"]), set_height(low)],
        group="feed",
    )
    cursor = 0
    previous = []
    for i, push in enumerate(x.ops("load_slot"), 1):
        cols = env["columns"]
        batch = x.materials[cursor : cursor + len(cols)]
        require(len(batch) == push["units"] == len(cols), "Incomplete row")
        cursor += len(cols)
        roller = [position(push, m, pt, env["roller"]) for m, pt in zip(batch, cols)]
        row = g.add(f"row{i}", "集齐整排", roller, previous, "feed" if i == 1 else "")
        stroke = one(
            p["stroke_m"]
            for p in x.points
            if p["role"] == "push" and p["transition"] == push["transition"]
        )
        cycle = [
            invoke(push, position_m=quantity(stroke)),
            invoke(push, position_m=quantity(0), reason="retract"),
        ]
        previous = [g.add(f"push{i}", "推排并退出", cycle, [row, "align"])]
    out = x.op("deliver_exit")
    g.add(
        "dispatch",
        "升至交付高度，整盘出线",
        [
            set_height(high),
            position(out, pallet, env["exit"], env["deck"]),
            release(out, pallet, env["deck"]),
        ],
        previous,
    )
    return g


def cutting(x):
    e = x.env
    feed = x.ops("convey")[0]
    parts = x.ops("transfer")
    laser = x.op("process_machine")
    exit_by_cat = {o["subject"]: o for o in x.ops("deliver_exit")}
    take, collect = x.ops("lift_accept_release")
    seat, waste = x.ops("lift_release")
    rail, back = x.ops("carry_rail")
    scrap = exit_by_cat[laser["subject"]]
    jobs = []
    stride = len(parts) + 1
    for i in range(0, len(x.materials), stride):
        group = x.materials[i : i + stride]
        assignments = {
            p["subject"].lower(): one(m for m in group[1:] if m.startswith(p["subject"])) for p in parts
        }
        jobs.append(
            dict(
                material=group[0],
                prototype=laser["subject"],
                kind="sheet",
                **assignments,
                input=feed["target"],
                target=scrap["target"],
            )
        )
        for m in group[1:]:
            cat = one(p["subject"] for p in parts if m.startswith(p["subject"]))
            jobs.append(
                dict(
                    material=m,
                    prototype=cat,
                    kind="part",
                    input=seat["target"],
                    target=exit_by_cat[cat]["target"],
                )
            )
    g = Network(jobs_task(x, jobs))
    mat = "job.material"

    def move(op, endpoint):
        return invoke(op, target=op["device"] + "." + endpoint)

    def carry(op, field):
        return invoke(op, fields={"material": mat, field: op[field]})

    line = [
        position(feed, mat, take["source"], e["feed"]),
        move(rail, "feed"),
        carry(take, "source"),
        move(rail, "table"),
        carry(seat, "target"),
        position(laser, mat, laser["source"], e["table"]),
        invoke(laser, subject_id=subject(mat)),
        position(laser, mat, seat["target"], e["table"]),
    ]
    shipments = []
    for part in parts:
        category = part["subject"]
        line.append(pick(part, "job." + category.lower(), part["source"], part["target"], "grip"))
        agv = one(
            a for a in x.ops("agv_group") if a["subject"] == category and a["source"].endswith(".pickup")
        )
        out = exit_by_cat[category]
        lead = jobs[0][category.lower()]
        name = one(b["group"] for b in e["bins"] if b["category"] == category)
        shipments.append(
            seq(
                invoke(agv, group=repr(name), source=agv["source"], target=agv["target"]),
                position(out, lead, out["target"]),
                release(out, lead),
            )
        )
    line.extend(
        [
            home(parts[-1]),
            carry(collect, "source"),
            move(back, "waste"),
            carry(waste, "target"),
            position(scrap, mat, scrap["target"]),
            release(scrap, mat),
        ]
    )
    # Each consumer waits for the basket count independently of the sheet loop.
    g.add(
        "sheets",
        "逐张加工、入箱、退余料",
        loop("job", "select(task.jobs, kind='sheet')", seq(*line)),
        group="stream",
    )
    g.add("freight", "达到库存门槛后按组出货", par(*shipments), group="stream")
    return g


def paired_lanes(x):
    e = x.env
    g = Network(carrier_task(x))
    prev = []
    width = len(e["lanes"])
    for i in range(0, len(x.pallets), width):
        inbound, clear, shipping = [], [], []
        loads = []
        for offset, lane in enumerate(e["lanes"]):
            idx = i + offset
            pid = x.pallets[idx]
            op = one(o for o in x.ops("load_slot") if idx + 1 in o["batches"])
            require(
                op["device"] == lane["robot"] and op["target"] == lane["load"], "Wrong handling lane"
            )
            inbound.append(position(op, pid, e["infeed"] + ".receive", e["infeed"]))
            if offset:
                inbound.append(
                    invoke(op, e["input_shuttle"], "move_to_location", target=lane["in_rail"])
                )
            inbound.append(position(op, pid, op["target"], lane["conveyor"]))
            part = seq(
                position(op, "item.material", op["source"], e["box_line"]),
                pick(op, "item.material", op["source"], "item.target", "grip"),
            )
            loads.append(
                loop("pallet", f"select(task.pallets, id={pid!r})", loop("item", "pallet.items", part))
            )
            clear.append(home(op))
            shipping.extend(
                [
                    invoke(op, e["output_shuttle"], "move_to_location", target=lane["out_rail"]),
                    position(op, pid, lane["conveyor"] + ".merge", lane["conveyor"]),
                    invoke(
                        op, e["output_shuttle"], "move_to_location", target=e["output_shuttle"] + ".out"
                    ),
                    position(op, pid, e["parking_points"][idx], e["exit_line"]),
                ]
            )
        inbound.append(
            invoke(op, e["input_shuttle"], "move_to_location", target=e["lanes"][0]["in_rail"])
        )
        intake = g.add(f"take{i}", "成对分盘并复位横移台", inbound, prev)
        pack = g.add(f"pair{i}", "按指定通道交替抓取", par(*loads), [intake])
        withdraw = g.add(f"clear{i}", "两臂离开后准许合流", par(*clear), [pack])
        prev = [g.add(f"park{i}", "按各自停车位逐盘合流", shipping, [withdraw])]
    return g


def layered(x):
    task = carrier_task(x)
    g = Network(task)
    slots = x.devices[task["carrier_template"]]["prefab"]["slots"]
    stack = x.ops("agv_group")[0]
    p = x.pallets[0]
    fork = stack["device"]
    dock = x.env["stack_stop"]
    start = g.add(
        "stack",
        "整垛供料",
        [
            position(stack, p, stack["source"], x.endpoint(stack["source"])),
            invoke(stack, group=repr("stack"), source=fork + ".stack", target=fork + ".main"),
            position(stack, p, dock, x.endpoint(dock)),
        ],
    )
    prev = [start]
    width = len(x.env["sides"])
    for pair in range(0, len(x.pallets), width):
        active = []
        finish = []
        for j in range(pair, pair + width):
            n = j + 1
            pid = x.pallets[j]

            def batch(k):
                return [a for a in x.ops(k) if n in a["batches"]]

            bay = one(batch("dock"))
            prev = [
                g.add("admit" + pid, "分盘至 " + bay["target"], position(bay, pid, bay["target"]), prev)
            ]
            commands = []
            cursor = 0
            for op in batch("load_slot"):
                size = op["grip_size"]
                require(op["units"] % size == 0, "Invalid grip")
                for _ in range(op["units"] // size):
                    slot = slots[cursor]
                    require(slot["material_template"] == op["subject"], "Unexpected payload")
                    m = x.materials[j * len(slots) + cursor]
                    if size > 1:
                        commands.append(position(op, m, op["source"], x.endpoint(op["source"])))
                    commands.append(pick(op, m, op["source"], pid + "." + slot["id"], "grip"))
                    cursor += size
            require(cursor == len(slots), "Uncovered slots")
            active.append((pid, commands))
            end = one(batch("deliver_exit"))
            group = one(a for a in batch("agv_group") if a != stack)
            rail = batch("carry_rail")
            turn = batch("index")
            exit_cmd = []
            last_station = None
            for r in turn:
                if last_station != r["source"]:
                    exit_cmd.append(position(r, pid, r["source"], x.endpoint(r["source"])))
                    last_station = r["source"]
                exit_cmd.append(invoke(r, angleTag=quantity(r["angle_deg"], "°")))
            exit_cmd.extend(
                [
                    position(rail[0], pid, rail[0]["source"], x.endpoint(rail[0]["source"])),
                    invoke(turn[-1], angleTag=quantity(0, "°"), reason="reset_index"),
                    invoke(rail[1], target=rail[1]["target"]),
                    position(group, pid, group["source"], x.endpoint(group["source"])),
                    invoke(rail[-1], target=rail[0]["target"], reason="reset_axis"),
                    invoke(group, group=repr(pid), source=fork + ".full", target=fork + ".end"),
                    position(end, pid, end["target"]),
                    release(end, pid),
                ]
            )
            finish.append((pid, exit_cmd))
        ready = [
            g.add("layers" + pid, pid + "分组码垛与铺垫板", cmds, prev, "pair" + str(pair))
            for pid, cmds in active
        ]
        for pid, cmds in finish:
            ready = [g.add("out" + pid, pid + "包膜及整盘交付", cmds, ready)]
        prev = ready
    return g
