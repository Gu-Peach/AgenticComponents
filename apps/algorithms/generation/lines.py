"""Finite production programs synthesized from stage roles, slots and beats."""

from .bindings import bind, advance_table
from .tree import (
    action,
    drive,
    home,
    index,
    items,
    move,
    output,
    parallel,
    payload,
    process,
    rail,
    repeat,
    seq,
)
from algorithms.contracts import require


def assembly(net, e, b):
    root = e["assembly_root"]
    arm = e["robot"]
    jobs = []
    assembly = []
    prefeed = []
    at = ""
    for ordinal, l in enumerate(e["layers"], 1):
        part = l["material"]
        start = e["stock"][part]
        at = l["location"]
        jobs.append(
            {
                "id": f"J{ordinal}",
                "material": part,
                "input": start,
                "target": e["exit"] if part == root else at,
            }
        )
        if part == root:
            assembly.extend(
                [
                    parallel(drive(e["infeed"], part, e["pickup"]), seq(*prefeed)),
                    move(arm, part, e["pickup"], at, "grip"),
                    home(arm),
                ]
            )
        else:
            (assembly if assembly else prefeed).append(move(e["human"], part, start, at, "grip", True))
    assembly.extend(
        [
            home(arm, e["coupling"]),
            action(arm, "grip"),
            process(arm, part, at, e["tool_port"], e["process_port"]),
            home(arm, e["coupling"]),
            action(arm, "release"),
            move(arm, part, at, e["deposit"], "grip"),
            home(arm),
            drive(e["outfeed"], root, e["exit"]),
        ]
    )
    return jobs, seq(*assembly)


def index_line(net, e, b):
    stations = e["stations"]
    groups = e["groups"]
    feeds = e.get("feeds", [])
    jobs = []
    body = []
    for group in groups:
        parts = group["parts"]
        for i, k in enumerate(parts):
            record = {"material": k, "target": e["exit"] if k == group["root"] else stations[0]}
            if feeds:
                role = k.rstrip("0123456789")
                record.update(input=feeds[i]["source"], prototype=role, lane=role)
                if k == group["root"]:
                    record["assembly_members"] = {p.rstrip("0123456789"): p for p in parts}
            else:
                record.update(id="J" + k, input=net.roles["stock"][k], phase="stock")
            jobs.append(record)

    def supply(f, g):
        return drive(f["pickup"].split(".")[0], groups[g]["parts"][f["part"]], f["pickup"])

    if feeds:
        body.append(parallel(*(supply(f, 0) for f in feeds)))
    upcoming = []
    # Fill, overlap and drain the table using the active assemblies on each beat.
    for beat, occupancy in enumerate(net.meta["beats"]):
        if beat:
            angle = round((b["station_increment_deg"] * beat) % 360, 6)
            turn = advance_table(index(e["table"], angle), net.meta["beats"][beat - 1], occupancy)
            body.append(parallel(turn, *upcoming))
        upcoming = []
        lanes = []
        for i, st in enumerate(stations):
            if st not in occupancy:
                continue
            g = beat - i
            parts = groups[g]["parts"]
            operations = []
            if i == 0 and not feeds:
                for part in parts:
                    operations.append(move(e["human"], part, net.roles["stock"][part], st, "grip", True))
            for ins in e.get("installation", []):
                if ins["station"] != st:
                    continue
                op = ins["actor"]
                j = ins["part"]
                manual = net.scene.type(op) == "human_operator"
                operations.append(move(op, parts[j], ins["pickup"], st, "grip", manual))
                if not manual:
                    operations.append(home(op))
                if g + 1 < len(groups):
                    upcoming.append(supply(feeds[j], g + 1))
            for op in e["operations"]:
                if op["station"] == st:
                    operations.append(process(op["robot"], parts[op["part"]], st, op["tool"], op["point"]))
            if i == len(stations) - 1:
                arm = e["unloader"]
                belt = e["exit"].split(".")[0]
                operations.extend(
                    [
                        move(arm, parts[-1], st, e["placement"], "grip"),
                        home(arm),
                        drive(belt, groups[g]["root"], e["exit"]),
                        *output(belt, groups[g]["root"]),
                    ]
                )
            if operations:
                lanes.append(seq(*operations))
        if lanes:
            body.append(parallel(*lanes))
    return jobs, seq(*body)


def push(net, e, b):
    pallet = e["pallet"]

    def level(key):
        return bind(
            action(e["lift"], "lift_to_level", move_to_level=f"quantity({b[key]}, 'm')"),
            to_loc="platform." + key,
        )

    actions = []
    for i, row in enumerate(net.meta["rows"]):
        staged = seq(
            *(
                bind(drive(e["roller"], net.batch_items[0][i * len(row) + j], loc), subject=row[j])
                for j, loc in enumerate(e["columns"])
            )
        )
        if i == 0:
            staged = parallel(seq(drive(e["deck"], pallet, e["dock"]), level("low")), staged)
        actions.append(staged)
        for distance in (b["strokes"][i], 0):
            actions.append(
                bind(
                    action(e["pusher"], "move_to_position", position_m=f"quantity({distance:.8f}, 'm')"),
                    row=i,
                )
            )
    actions.extend([level("high"), drive(e["deck"], pallet, e["exit"]), *output(e["deck"], pallet)])
    return None, seq(*actions)


def line_weld(net, e, b):
    first = net.steps[0]["transitions"][0]["from_loc"]
    jobs = [
        {"material": e["root"], "input": first, "target": e["exit"]},
        {"material": e["member"], "input": e["rack"], "target": e["dock"]},
    ]
    return jobs, seq(
        drive(e["line"], e["root"], e["dock"]),
        move(e["loader"], e["member"], e["rack"], e["dock"], e["grasp"]),
        home(e["loader"]),
        parallel(
            *(process(op["robot"], e["member"], e["dock"], op["tool"], op["point"]) for op in e["operations"])
        ),
        drive(e["line"], e["root"], e["exit"]),
        *output(e["line"], e["root"]),
    )


def transport(vehicle, group, start, end):
    return bind(
        action(vehicle, "transport_group", group=repr(group), source=start, target=end), from_loc=start
    )


def cut(net, e, b):
    g = e["gauges"]
    arm = e["robot"]
    lift = e["lift"]
    axis = e["gantry"]
    plate = "sheet.material"
    jobs = []
    for ids in net.batch_items:
        by_category = {item["category"].lower(): part for item, part in zip(e["bins"], ids[1:])}
        jobs.append(
            {
                "material": ids[0],
                "prototype": "Sheet",
                "kind": "sheet",
                **by_category,
                "input": "Feed.entry",
                "target": e["waste"] + ".exit",
            }
        )
        jobs.extend(
            {
                "material": part,
                "prototype": item["category"],
                "kind": "part",
                "input": g["sort"],
                "target": e["terminal"] + ".exit",
            }
            for item, part in zip(e["bins"], ids[1:])
        )

    def take(source):
        return bind(
            payload(lift, "accept_material", material=plate, source=source),
            actor=axis,
            behavior_id="move_to_location",
            from_loc=source,
        )

    def place(target):
        return bind(
            payload(lift, "release_material", material=plate, target=target),
            actor=axis,
            behavior_id="move_to_location",
            to_loc=target,
        )

    flow = repeat(
        "select(task.jobs, kind='sheet')",
        "sheet",
        "job_count",
        drive(e["feed"], plate, g["feed"]),
        bind(rail(axis, axis + ".feed"), from_loc=g["feed"]),
        take(g["feed"]),
        bind(rail(axis, axis + ".table"), to_loc=g["sort"]),
        place(g["sort"]),
        drive(e["table"], plate, g["cut"]),
        action(e["laser"], "machine_material", subject_id="subject_id(sheet.material)"),
        drive(e["table"], plate, g["sort"]),
        *(move(arm, "sheet." + c["category"].lower(), g["sort"], c["point"], "grip") for c in e["bins"]),
        home(arm),
        take(g["sort"]),
        bind(rail(axis, axis + ".waste"), to_loc=g["waste"]),
        place(g["waste"]),
        drive(e["waste"], plate, e["waste"] + ".exit"),
        *output(e["waste"], plate),
    )
    deliveries = []
    for container, subject in zip(e["bins"], net.batch_items[0][1:]):
        deliveries.append(
            seq(
                transport(e["agv"], container["group"], container["pickup"], g["agv_target"]),
                bind(drive(e["terminal"], subject, e["terminal"] + ".exit"), subject=container["category"]),
                *output(e["terminal"], subject),
            )
        )
    return jobs, parallel(flow, parallel(*deliveries))


def wrap(net, e, b):
    pallet = net.roles["carrier"]
    slots = net.scene.devices[pallet]["prefab"]["slots"]
    sides = e["sides"]
    body = [
        drive("Supply", "P01", "Supply.pickup"),
        transport("Fork", "stack", "Fork.stack", "Fork.main"),
        drive("Gate", "P01", e["stack_stop"]),
    ]
    for offset in range(0, net.batches, len(sides)):
        lanes = []
        depart = []
        for i, side in enumerate(sides):
            batch = offset + i
            if batch >= net.batches:
                break
            cart = f"P{batch+1:02}"
            bay = side["bays"][(batch // len(sides)) % len(side["bays"])]
            body.append(drive(bay, cart, bay + ".load"))
            arm = side["robot"]
            cycle = []
            picked = 0
            for slot, part in zip(slots, net.batch_items[batch]):
                if slot["category"] == "pad":
                    source = side["magazine"] + ".top"
                else:
                    picked += 1
                    if (picked - 1) % 4:
                        continue
                    source = b["slot_sources"][bay + ".load"][slot["id"]]
                    buffer = source.split(".")[0]
                    cycle.append(drive(buffer, part, source))
                cycle.append(
                    bind(
                        move(arm, part, source, cart + "." + slot["id"], "grip"),
                        subject=slot["category"],
                        to_loc=bay + ".load",
                    )
                )
            lanes.append(seq(*cycle))
            depart.extend(
                [
                    bind(drive("WrapDeck", cart, "WrapDeck.wrap"), from_loc=bay + ".load"),
                    index("Wrap", 180),
                    index("Wrap", 0),
                    drive("TurnDeck", cart, "TurnDeck.turn"),
                    index("Turn", 90),
                    drive("RailDeck", cart, "RailDeck.receive"),
                    index("Turn", 0),
                    rail("Rail", "Rail.send"),
                    drive("Pickup", cart, "Pickup.fork"),
                    rail("Rail", "Rail.receive"),
                    transport("Fork", cart, "Fork.full", "Fork.end"),
                    drive("End", cart, "End.exit"),
                    *output("End", cart),
                ]
            )
        body.extend([parallel(*lanes), *depart])
    return None, seq(*body)


def dual(net, e, b):
    body = []
    lanes = e["lanes"]
    require(net.batches % len(lanes) == 0, "COUNT", "双线订单须分成完整轮次")
    for i in range(0, net.batches, len(lanes)):
        groups = []
        retreat = []
        leave = []
        for j, lane in enumerate(lanes):
            tray = f"P{i+j+1:02}"
            arm = lane["robot"]
            main = lane["conveyor"]
            incoming = next(s["transitions"][0]["id"] for s in net.steps if s["id"] == net.parallel[0][j][0])
            body.append(bind(drive(e["infeed"], tray, e["infeed"] + ".receive"), id=incoming))
            if j:
                body.append(bind(rail(e["input_shuttle"], lane["in_rail"]), to_loc=lane["in_rail"]))
            body.append(drive(main, tray, lane["load"]))
            groups.append(
                repeat(
                    f"select(task.pallets, id={tray!r})",
                    "tray",
                    "pallet_count",
                    items(
                        [
                            drive(e["box_line"], "item.material", lane["pickup"]),
                            move(arm, "item.material", lane["pickup"], "item.target", "grip"),
                        ]
                    ),
                )
            )
            retreat.append(home(arm))
            axis = e["output_shuttle"]
            leave.extend(
                [
                    bind(rail(axis, lane["out_rail"]), from_loc=lane["out_rail"]),
                    drive(main, tray, main + ".merge"),
                    bind(rail(axis, axis + ".out"), from_loc=lane["out_rail"]),
                    drive(e["exit_line"], tray, e["parking_points"][i + j]),
                ]
            )
        body.extend(
            [
                bind(rail(e["input_shuttle"], lanes[0]["in_rail"]), to_loc=lanes[0]["in_rail"]),
                parallel(*groups),
                parallel(*retreat),
                *leave,
            ]
        )
    return None, seq(*body)


def line(net, bindings):
    functions = {
        "assemble": assembly,
        "index": index_line,
        "push": push,
        "line_weld": line_weld,
        "cut": cut,
        "wrap": wrap,
        "dual_load": dual,
    }
    jobs, tree = functions[net.order["kind"]](net, net.roles["line"], bindings)
    task = (
        {"jobs": jobs, "pallets": []}
        if jobs
        else {
            "carrier_template": net.roles["carrier"],
            "count": net.batches,
            "per_carrier": net.meta["per_carrier"],
        }
    )
    return task, tree, {}
