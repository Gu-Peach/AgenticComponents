"""Role and geometry-driven cell adapters, shared by rule and agent generation."""
from ac3.core import one, require
from .tree import (loop, seq, par, position, invoke, quantity, subject, release, pick, stop, home,
                   simple_jobs, jobs_task, grouped_by_step, exit_line)

MAT = "job.material"


def handoff(x, policy):
    transfer, place, out = x.op("handoff"), x.op("place_held"), x.op("deliver_exit")
    start = x.op("source_feed")["target"]
    grasp, hold = transfer["grasp_regions"]
    if policy["grasp"] == "reverse":
        grasp, hold = hold, grasp
    station = one(p for p in x.locations if p["kind"] == "handoff")
    require(station["reference"] == transfer["target"], "Handoff target mismatch")
    d = x.endpoint(transfer["source"])
    pick_fields = dict(material=MAT, source=transfer["source"], target=station["reference"],
                       receiver=place["device"], giver_grasp=repr(grasp), receiver_grasp=repr(hold))
    program = seq(position(x.ops("convey")[:2], MAT, transfer["source"], d),
                  stop(transfer, d) if policy["stop"] else None,
                  invoke(transfer, fields=pick_fields), home(transfer),
                  invoke(place, fields=dict(material=MAT, target=place["target"], grasp=repr(hold))),
                  home(place), position(out, MAT, out["target"]), release(out, MAT),
                  stop(out) if policy["stop"] else None)
    return simple_jobs(x, transfer["subject"], start, out["target"]), loop("job", "task.jobs", program)


def indexed(x, policy):
    inbound, outbound = x.ops("human_transfer")
    work = x.op("process_tool")
    part = work["subject"]
    fixture = inbound["target"]
    grasp = x.devices[part]["grasping"]["preferred_grasp"]
    tool = one(x.interfaces(work["device"], work["tool_role"]), "tool interface")
    point = one(x.interfaces(part, "process_target"), "workpiece interface")
    items = []
    for op in x.operations:
        if op["op"] == "human_transfer":
            src, dst = (("job.input", fixture) if op is inbound else (fixture, "job.target"))
            items.append(pick(op, MAT, src, dst, grasp))
        elif op["op"] == "index":
            pos = one(p for p in x.points if p["transition"] == op["transition"] and "angle_deg" in p)
            items.append(invoke(op, angleTag=quantity(pos["angle_deg"], "°")))
        elif op["op"] == "process_tool":
            items.append(invoke(op, fields=dict(material=MAT, station=fixture,
                                                tool=repr(tool), process=repr(point))))
    return simple_jobs(x, part, inbound["source"], outbound["target"]), loop("job", "task.jobs", seq(*items))


def tending(x, policy):
    loads = x.ops("transfer")[::2]
    unloads = x.ops("transfer")[1::2]
    machines = x.ops("process_machine")
    out = x.ops("deliver_exit")[0]
    src = x.ops("source_feed")[0]["target"]
    stations = [o["device"] for o in machines]
    if policy["machine_order"] == "reverse":
        stations.reverse()
    by_machine = {m["device"]: t["target"] for m, t in zip(machines, loads)}
    rows = []
    for i, material in enumerate(x.materials):
        station = stations[i % len(stations)]
        rows.append(dict(id=f"J{i+1}", material=material, prototype=out["subject"], input=src,
                         target=out["target"], machine=station, station=by_machine[station]))
    grip = one(k for k in x.devices[out["subject"]]["model"]["process_points"]["frames"] if k == "grip")
    lanes = [loop("job", "task.jobs", position(x.ops("source_feed"), MAT, loads[0]["source"],
                                              x.endpoint(loads[0]["source"])))]
    for a, b, m, end in zip(loads, unloads, machines, x.ops("deliver_exit")):
        group = f"select(task.jobs, machine={m['device']!r})"
        lanes.append(loop("job", group, seq(pick(a, MAT, a["source"], "job.station", grip),
                                              invoke(m, subject_id=subject(MAT)),
                                              pick(b, MAT, "job.station", b["target"], grip),
                                              position(end, MAT, end["target"]), release(end, MAT))))
    return jobs_task(x, rows), seq(par(*lanes), home(unloads[-1]))


def warehouse(x, policy):
    stores, retrievals = x.ops("store"), x.ops("retrieve")
    src, end = x.ops("source_feed")[0], x.ops("deliver_exit")[0]
    rows = []
    for i, (m, st, rt) in enumerate(zip(x.materials, stores, retrievals)):
        slot = st["target"]
        require(slot == rt["source"], "Storage/retrieval identity mismatch")
        row = dict(id=f"J{i+1:02d}", material=m, prototype=src["subject"], input=src["target"],
                   slot=slot, target=end["target"])
        for key, event in (("in", st), ("out", rt)):
            for axis in x.axes:
                if axis["reference"] == slot and axis["step"] == event["step"]:
                    field = "position" if axis["role"] == "rail" else "height"
                    row[f"{key}_slot_{field}"] = axis["value"]
        rows.append(row)

    def segment(steps, inbound):
        sub = [o for o in x.operations if o["step"] in steps]
        acts = []
        for op in x.ops(step=steps[0]):
            kind = op["op"]
            if kind == "lift_accept_release":
                acts.append(invoke(op, fields=dict(material=MAT, source=op["source"] if inbound else "job.slot")))
            elif kind == "lift_release":
                acts.append(invoke(op, fields=dict(material=MAT, target="job.slot" if inbound else op["target"])))
            elif kind in ("carry_rail", "lift"):
                axes = [a for a in x.axes if a["key"] == op["device"] and a["step"] == steps[0]]
                axis = axes[sum(n["device"] == op["device"] and n["behavior"] == op["behavior"] for n in acts)]
                value = axis["value"]
                if axis["reference"] == rows[0]["slot"]:
                    name = "position" if kind == "carry_rail" else "height"
                    value = f"job.{'in' if inbound else 'out'}_slot_{name}"
                key = "position_m" if kind == "carry_rail" else "move_to_level"
                acts.append(invoke(op, **{key: quantity(value)}))
        if inbound:
            feed = next(a for a in sub if a["op"] == "convey")
            acts = [exit_line(feed, MAT), stop(feed)] + acts
        else:
            acts.extend([exit_line(end, MAT), release(end, MAT), stop(end)])
        return loop("job", "task.jobs", seq(*acts))
    return jobs_task(x, rows), seq(segment([st["step"] for st in stores], True),
                                   segment([op["step"] for op in retrievals], False))
