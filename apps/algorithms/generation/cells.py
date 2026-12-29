"""Bind route roles and finite loop variables to the web workbench skill signatures."""

from .bindings import bind
from .tree import (
    Node,
    action,
    convey,
    drive,
    home,
    index,
    items,
    move,
    output,
    pallets,
    parallel,
    payload,
    process,
    repeat,
    seq,
)


def job_list(count, material, start, target):
    return [
        {"id": f"J{i:02}", "material": f"M{i:02}", "prototype": material, "input": start, "target": target}
        for i in range(1, count + 1)
    ]


def cell(net, bindings, rank):
    r = net.roles
    kind = net.order["kind"]
    if kind == "transfer":
        aliases = {
            "belt": r["conveyor"],
            "arm": r["robot"],
            "receiver": r["support"],
            "material": r["material"],
        }
        task = {
            "jobs": [
                {
                    "material": r["material"],
                    "input": r["conveyor"] + ".exit",
                    "target": r["support"] + ".center",
                }
            ],
            "pallets": [],
        }
        return (
            task,
            seq(convey("belt", "material"), move("arm", "material", "belt.exit", "receiver.center")),
            aliases,
        )
    if kind in ("weld", "handoff", "turn", "storage"):
        return cycles(net, kind, r, bindings)
    task = {"carrier_template": r.get("pallet", r.get("carrier")), "count": net.batches}
    part = "item.material"
    tray = "tray.id"
    if kind == "sort":
        lane = bindings["support"]
        arrival = drive(lane, tray, repr(bindings["station"]))
        branches = []
        for cat, arm in r["arms"].items():
            target = r["outlets"][cat]
            segment = next(t["id"] for t in net.steps if t["transitions"][0].get("category") == cat)
            branch = items(
                [
                    move(arm, part, "item.source", target + ".entry"),
                    home(arm),
                    convey(target, part),
                    *output(target, part, True),
                ],
                cat,
            )
            branches.append((rank[segment], branch))
        branches.sort(key=lambda a: a[0])
        tree = pallets(arrival, parallel(*(b for _, b in branches)), drive(lane, tray, repr(lane + ".exit")))
    elif kind == "empty_bin":
        tree = pallets(
            items(
                [
                    move(r["arm"], part, "item.source", r["place"], "grip"),
                    home(r["arm"]),
                    convey(r["out"], part),
                    *output(r["out"], part, True),
                ]
            )
        )
    elif kind == "machine":
        main = r["main"]
        arm = r["arm"]
        mc = r["tool"]
        tree = pallets(
            drive(main, tray, repr(r["station"])),
            items(
                [
                    move(arm, part, "item.source", mc + ".work"),
                    home(arm),
                    action(mc, "machine_material", subject_id="subject_id(item.material)"),
                    move(arm, part, mc + ".work", "item.source"),
                    home(arm),
                ]
            ),
            drive(main, tray, repr(main + ".exit")),
            *output(main, tray, True),
        )
    else:
        axes = []
        main = r["main"]
        loading = kind == "load"
        if loading:
            task["per_carrier"] = net.meta["per_carrier"]
        for stage in r["stations"]:
            arm = stage["arm"]
            feed = stage["line"]
            end = stage["out"]
            axes.append(drive(main, tray, stage["stop"]))
            if loading:
                at = feed + ".pick"
                actions = [drive(feed, part, at), move(arm, part, at, "item.target"), home(arm)]
            else:
                actions = [
                    move(arm, part, "item.source", feed + ".place"),
                    home(arm),
                    convey(end, part),
                    *output(end, part),
                ]
            axes.append(items(actions, stage["category"] if len(r["stations"]) > 1 else None))
        axes.append(drive(main, tray, main + ".exit"))
        if loading:
            axes.extend(output(main, tray, True))
        tree = pallets(*axes)
    # A separate order scope keeps batch admission and the first item activation on distinct scans.
    if kind in ("sort", "load", "machine"):
        tree = Node("seq", "production", children=[tree])
    return task, tree, {}


def cycles(net, kind, r, bindings):
    m = "job.material"
    if kind == "weld":
        source = r["source"] + ".work"
        jobs = job_list(net.batches, r["material"], source, source)
        slot = r["slot"]
        root = repeat(
            "task.jobs",
            "job",
            "material_count",
            move(r["human"], m, "job.input", slot, "handle", True),
            bind(index(r["table"], bindings["angle_deg"]), from_loc=slot),
            process(r["robot"], m, slot, "torch", "weld"),
            bind(index(r["table"], bindings["home_deg"]), to_loc=slot),
            move(r["human"], m, slot, "job.target", "handle", True),
        )
    elif kind == "handoff":
        i, o, a, b = (r[k] for k in ("infeed", "outfeed", "giver", "receiver"))
        jobs = job_list(net.batches, r["material"], i + ".entry", o + ".exit")
        root = repeat(
            "task.jobs",
            "job",
            "material_count",
            drive(i, m, i + ".exit"),
            action(i, "stop_conveying"),
            payload(
                a,
                "pick_and_handoff",
                material=m,
                source=i + ".exit",
                target=a + ".handoff",
                receiver=b,
                giver_grasp="'head'",
                receiver_grasp="'tail'",
            ),
            home(a),
            payload(b, "place_held_material", material=m, target=o + ".entry", grasp="'tail'"),
            home(b),
            drive(o, m, o + ".exit"),
            *output(o, m, True),
        )
    elif kind == "turn":
        e = r["line"]
        a = e["robot"]
        jobs = job_list(net.batches, "Blank", e["infeed"] + ".entry", e["exit"])
        for row, mc in zip(jobs, net.meta["assignment"]):
            row.update(machine=mc, station=mc + ".chuck")
        lanes = [repeat("task.jobs", "job", "job_count", drive(e["infeed"], m, e["pickup"]))]
        for mc in e["dispatch_order"]:
            lanes.append(
                repeat(
                    f"select(task.jobs, machine={mc!r})",
                    "job",
                    "job_count",
                    bind(move(a, m, e["pickup"], "job.station", "grip"), subject=mc, from_loc=e["pickup"]),
                    action(mc, "machine_material", subject_id="subject_id(job.material)"),
                    bind(move(a, m, "job.station", e["deposit"], "grip"), subject=mc, to_loc=e["deposit"]),
                    bind(drive(e["outfeed"], m, e["exit"]), subject=mc),
                    *output(e["outfeed"], m),
                )
            )
        root = seq(parallel(*lanes), home(a))
    else:
        jobs, root = warehouse(net, bindings)
    return {"jobs": jobs, "pallets": []}, root, {}


def warehouse(net, bindings):
    s = net.scene
    r = net.roles
    i, o = r["infeed"], r["outfeed"]
    m = "job.material"
    jobs = job_list(net.batches, r["material"], i + ".entry", o + ".exit")
    for row, slot in zip(jobs, bindings["slots"]):
        row.update(
            slot=slot["reference"],
            in_slot_position=slot["rail"],
            in_slot_height=slot["lift"],
            out_slot_position=slot["rail"],
            out_slot_height=slot["lift"],
        )
    loops = []
    for number, lift in enumerate(r["lifts"]):
        inbound = number == 0
        rail = next(
            e["a"]["instanceId"] if e["b"]["instanceId"] == lift else e["b"]["instanceId"]
            for e in s.manifest["connections"]
            if lift in (e["a"]["instanceId"], e["b"]["instanceId"])
        )
        point = i + ".exit" if inbound else o + ".entry"
        dock = s.point(point)
        base = s.position(lift)
        key = "in" if inbound else "out"

        def travel(x, y):
            return [
                action(rail, "move_to_position", position_m=f"quantity({x}, 'm')"),
                action(lift, "lift_to_level", move_to_level=f"quantity({y}, 'm')"),
            ]

        to_dock = travel(round(dock[0] - base[0], 8), round(dock[1] - base[1], 8))
        to_slot = travel(f"job.{key}_slot_position", f"job.{key}_slot_height")
        cycle = [convey(i, m), action(i, "stop_conveying")] if inbound else []
        cycle += to_dock if inbound else to_slot
        cycle.append(payload(lift, "accept_material", material=m, source=point if inbound else "job.slot"))
        cycle += to_slot if inbound else to_dock
        cycle.append(payload(lift, "release_material", material=m, target="job.slot" if inbound else point))
        if not inbound:
            cycle.extend([convey(o, m), *output(o, m, True)])
        for node in cycle:
            if node.actor in (rail, lift):
                bind(node, actor=lift, behavior_id="transfer_material")
        loops.append(repeat("task.jobs", "job", "material_count", *cycle))
    return jobs, seq(*loops)
