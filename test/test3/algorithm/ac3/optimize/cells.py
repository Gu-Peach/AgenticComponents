"""Translate transfer facts to typed work blocks. Scope is fixed by the job set,
part and carrier; language-model output never contains Python expressions."""

from collections import defaultdict
from ac3.core import require, one
from ac3.generation.tree import (
    seq,
    loop,
    carrier_task,
    position,
    exit_line,
    stop,
    release,
    invoke,
    home,
    pick,
    subject,
    quantity,
    simple_jobs,
    jobs_task,
)
from .graph import Network

PART = "item.material"
JOB = "job.material"


def carriers(x):
    task = carrier_task(x)
    kit = x.devices[task["carrier_template"]]["prefab"]
    categories = {v["category"] for v in kit["slots"]}
    net = Network(task, outer=("pallet", "task.pallets"))
    stations = {t["reference"]: t for t in x.locations}
    outputs = {
        a["category"]: a for a in x.ops("deliver_exit") if a["subject"] != task["carrier_template"]
    }
    shared = len(stations) == 1 and len(outputs) > 1
    for step in x.steps:
        key = step["id"]
        group = x.ops(step=key)
        ops = {a["op"]: a for a in group}
        deps = step["after"]
        if "dock" in ops:
            loc = stations[ops["dock"]["target"]]
            ref = repr("scene.sorting") if loc["sorting"] else loc["reference"]
            net.add(
                key,
                step["name"],
                position(group, "pallet.id", ref, loc["controller"]),
                deps,
                scope="carrier",
            )
            continue
        take = ops.get("unload_slot")
        place = ops.get("load_slot")
        move = take or place
        if move:
            cat = move["category"]
            domain = "pallet.items"
            if len(categories) > 1:
                require(cat in categories, "Unknown carrier item category")
                domain = f"select(pallet.items, category={cat!r})"
            actions = []
            if take:
                grasp = x.devices[take["subject"]]["grasping"]
                frame = grasp.get("preferred_grasp") if grasp.get("frames") and not place else None
                actions += [pick(take, PART, "item.source", take["target"], frame), home(take)]
                if place:
                    actions.append(invoke(ops["process_machine"], subject_id=subject(PART)))
                else:
                    out = outputs[cat]
                    actions.extend([exit_line(out, PART), release(out, PART)])
                    if len(stations) <= 1:
                        actions.append(stop(out))
                    if shared:
                        net.clearance[key] = take["device"]
                        net.optional_stops.add(key)
                        net.choices.update(clearance=["item", "carrier"], stop=["explicit", "observed"])
            if place:
                if not take:
                    line = [a for a in group if a["op"] in ("convey", "seam_transfer")]
                    src = place["source"]
                    actions.append(position(line, PART, src, x.endpoint(src)))
                actions.extend(
                    [
                        pick(place, PART, place["source"], "item.source" if take else "item.target"),
                        home(place),
                    ]
                )
            net.add(
                key,
                step["name"] + " " + cat,
                loop("item", domain, seq(*actions)),
                deps,
                group="sort" if shared else "",
                scope=domain,
            )
        elif "deliver_exit" in ops:
            out = ops["deliver_exit"]
            if out["subject"] == task["carrier_template"]:
                event = [position(group, "pallet.id", out["target"], out["device"])]
                if kit["kind"] == "empty_carrier" or x.ops("process_machine"):
                    event.extend([release(out, "pallet.id"), stop(out)])
                net.add(key, step["name"], event, deps, scope="carrier")
                net.transport_ids.append(key)
            else:
                # The output conveyor consumes one part and must be scoped to that part.
                require(
                    any(v["category"] == out["category"] for v in x.ops("unload_slot")),
                    "Orphan discharge",
                )
    return net


def handoff(x):
    give, put = x.op("handoff"), x.op("place_held")
    final = x.op("deliver_exit")
    grasp, receive = give["grasp_regions"]
    feeding = x.op("source_feed")
    net = Network(
        simple_jobs(x, give["subject"], feeding["target"], final["target"]), outer=("job", "task.jobs")
    )
    belt = x.endpoint(give["source"])
    first = net.add(
        "supply",
        "送至交接位置并停稳",
        [position(feeding, JOB, give["source"], belt), stop(feeding, belt)],
    )
    dock = one(v["reference"] for v in x.locations if v["kind"] == "handoff")
    require(dock == give["target"] and give["partner"] == put["device"], "Handoff anchor mismatch")
    call = invoke(
        give,
        fields=dict(
            material=JOB,
            source=give["source"],
            target=dock,
            receiver=put["device"],
            giver_grasp=repr(grasp),
            receiver_grasp=repr(receive),
        ),
    )
    receive_at = net.add("transfer", "同件交接", [call], [first])
    withdraw = net.add("withdraw", "交出方撤离", home(give), [receive_at])
    drop = net.add(
        "place",
        "接收方放件",
        [invoke(put, fields=dict(material=JOB, target=put["target"], grasp=repr(receive)))],
        [receive_at],
    )
    net.add("clear", "接收方撤离", home(put), [drop])
    net.add(
        "out",
        "倒置出带并交付",
        [position(final, JOB, final["target"]), release(final, JOB), stop(final)],
        [withdraw, "clear"],
    )
    return net


def indexed(x):
    start, end = x.ops("human_transfer")
    part = start["subject"]
    slot = start["target"]
    net = Network(simple_jobs(x, part, start["source"], end["target"]), outer=("job", "task.jobs"))
    for st in x.steps:
        a = one(
            q for q in x.ops(step=st["id"]) if q["op"] in ("human_transfer", "index", "process_tool")
        )
        if a["op"] == "index":
            angle = one(
                pt["angle_deg"]
                for pt in x.points
                if pt["transition"] == a["transition"] and "angle_deg" in pt
            )
            cmd = invoke(a, angleTag=quantity(angle, "°"))
        elif a["op"] == "human_transfer":
            src, dst = ("job.input", slot) if a == start else (slot, "job.target")
            cmd = pick(a, JOB, src, dst, x.devices[part]["grasping"]["preferred_grasp"])
        else:
            tool = one(x.interfaces(a["device"], a["tool_role"]))
            process = one(x.interfaces(part, "process_target"))
            cmd = invoke(
                a, fields=dict(material=JOB, station=slot, tool=repr(tool), process=repr(process))
            )
        net.add(st["id"], st["name"], cmd, st["after"], scope="job")
    return net


def warehouse(x):
    slots = [v["target"] for v in x.ops("store")]
    require(slots == [v["source"] for v in x.ops("retrieve")], "Rack order changed")
    start, end = x.ops("source_feed")[0], x.ops("deliver_exit")[0]
    orders = []
    for i, (m, slot) in enumerate(zip(x.materials, slots), 1):
        item = dict(
            id=f"J{i:02d}",
            material=m,
            prototype=start["subject"],
            input=start["target"],
            slot=slot,
            target=end["target"],
        )
        for a in x.axes:
            if a["reference"] == slot:
                prefix = "in" if a["loaded"] else "out"
                dimension = "position" if a["role"] == "rail" else "height"
                item[prefix + "_slot_" + dimension] = a["value"]
        orders.append(item)
    net = Network(jobs_task(x, orders))
    for op, direction, prev in [("store", "in", ()), ("retrieve", "out", ("in",))]:
        first = x.ops(op)[0]["step"]
        operations = x.ops(step=first)
        loaded = next(a for a in operations if a["op"] == "lift_accept_release")
        off = next(a for a in operations if a["op"] == "lift_release")
        inbound = direction == "in"
        acts = []
        if inbound:
            convey = next(a for a in operations if a["op"] == "convey")
            acts.extend([exit_line(convey, JOB), stop(convey)])
        for carrying in (False, True):
            axes = [a for a in x.axes if a["step"] == first and a["loaded"] == carrying]
            require(len(axes) == 2, "Missing registered axes")
            for a in axes:
                rail = a["role"] == "rail"
                action = next(
                    v
                    for v in operations
                    if v["device"] == a["key"] and v["op"] in ("carry_rail", "lift")
                )
                val = a["value"]
                if a["reference"] in slots:
                    val = "job." + direction + "_slot_" + ("position" if rail else "height")
                acts.append(
                    invoke(action, **{("position_m" if rail else "move_to_level"): quantity(val)})
                )
            if not carrying:
                acts.append(
                    invoke(
                        loaded,
                        fields=dict(material=JOB, source=loaded["source"] if inbound else "job.slot"),
                    )
                )
            else:
                acts.append(
                    invoke(
                        off, fields=dict(material=JOB, target="job.slot" if inbound else off["target"])
                    )
                )
        if not inbound:
            acts.extend([exit_line(end, JOB), release(end, JOB), stop(end)])
        net.add(direction, op, loop("job", "task.jobs", seq(*acts)), prev, scope="all_jobs")
    return net


def tend(x):
    machines = x.ops("process_machine")
    stations = x.env["dispatch_order"]
    pairs = list(zip(x.ops("transfer")[::2], x.ops("transfer")[1::2]))
    infeed = x.ops("source_feed")[0]
    info = {a["device"]: pair for a, pair in zip(machines, pairs)}
    orders = []
    final = x.ops("deliver_exit")[0]
    for i, m in enumerate(x.materials):
        station = stations[i % len(stations)]
        orders.append(
            dict(
                id=f"J{i+1}",
                material=m,
                prototype=final["subject"],
                input=infeed["target"],
                target=final["target"],
                machine=station,
                station=info[station][0]["target"],
            )
        )
    net = Network(jobs_task(x, orders))
    point = pairs[0][0]["source"]
    net.add(
        "feed",
        "全量进料",
        loop("job", "task.jobs", position(infeed, JOB, point, x.endpoint(point))),
        group="cycle",
    )
    for idx, op in enumerate(machines):
        d = op["device"]
        a, b = info[d]
        outlet = x.ops("deliver_exit")[idx]
        line = seq(
            pick(a, JOB, a["source"], "job.station", "grip"),
            invoke(op, subject_id=subject(JOB)),
            pick(b, JOB, "job.station", b["target"], "grip"),
            position(outlet, JOB, outlet["target"]),
            release(outlet, JOB),
        )
        net.add(
            d,
            "本机装夹、加工、卸料与放行",
            loop("job", f"select(task.jobs, machine={d!r})", line),
            group="cycle",
            scope="jobs:" + d,
        )
    net.add("park", "卸件后机械臂归位", home(pairs[-1][1]), list(net.nodes))
    return net
