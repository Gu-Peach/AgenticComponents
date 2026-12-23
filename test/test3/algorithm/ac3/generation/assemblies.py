"""Assembly, tool handling and multi-fixture pipeline synthesis."""
from ac3.core import one, require
from .tree import (jobs_task, seq, par, invoke, position, release, quantity, pick, home)


def grip(x, material):
    d = x.devices[material]
    points = d["model"].get("process_points", {}).get("frames", {})
    if "grip" in points:
        return "grip"
    return d["grasping"].get("preferred_grasp") or "grip"


def process(o, material, station, tool, port):
    return invoke(o, fields=dict(material=material, station=station, tool=repr(tool), process=repr(port)))


def collaborative(x, policy):
    e = x.env
    root = e["assembly_root"]
    layers = x.ops("assemble")
    inputs = e["stock"]
    targets = {a["subject"]: a["target"] for a in layers}
    rows = [dict(id=f"J{i}", material=m, input=inputs[m],
                 target=e["exit"] if m == root else targets[m]) for i, m in enumerate(x.materials, 1)]
    prefix, rest = [], []
    for op in layers:
        m = op["subject"]
        if op["source"] == e["pickup"]:
            feed = position(x.ops("source_feed"), m, e["pickup"], e["infeed"])
            rest.append(par(feed, seq(*prefix)))
        dst = rest if rest else prefix
        dst.append(pick(op, m, op["source"], op["target"], grip(x,m)))
        if op["behavior"] == "pick_and_place":
            dst.append(home(op))
    take, work, back, off = [x.op(k) for k in ("tool_take", "process_tool", "tool_return", "transfer")]
    top = work["subject"]
    station = targets[top]
    def dock(op):
        return invoke(op, behavior="move_to_pose", fields={"target": e["coupling"]}, reason="tool_docking")
    return jobs_task(x, rows), seq(*rest, dock(take), invoke(take),
            process(work, top, station, e["tool_port"], e["process_port"]),
            dock(back), invoke(back), pick(off, top, station, off["target"], grip(x,top)),
            home(off), position(x.op("deliver_exit"), root, e["exit"], e["outfeed"]))


def conveyor(x, policy):
    e = x.env
    dock, fit, out = x.op("dock"), x.op("assemble"), x.op("deliver_exit")
    shell, part = dock["subject"], fit["subject"]
    inputs = {shell: x.ops("convey")[0]["source"], part: fit["source"]}
    targets = {shell: e["exit"], part: fit["target"]}
    rows = [dict(material=m, input=inputs[m], target=targets[m]) for m in x.materials]
    actions = []
    for op in x.ops("process_tool"):
        tool = one(v for v in e["operations"] if v["robot"] == op["device"])
        actions.append(process(op, part, e["dock"], tool["tool"], tool["point"]))
    return jobs_task(x, rows), seq(position(dock, shell, e["dock"], e["line"]),
        pick(fit, part, fit["source"], e["dock"], e["grasp"]), home(fit),
        par(*actions), position(out, shell, e["exit"], e["line"]), release(out, shell, e["line"]))


def stock_order(x):
    groups = x.env["groups"]
    if not any(r["ids"] for r in x.stock):
        return groups
    chosen = [one((g for g in groups if set(g["parts"]) == set(r["ids"])), "stock membership")
              for r in x.stock]
    require(len({g["root"] for g in chosen}) == len(groups), "Incomplete group order")
    return chosen


def pipeline(x, policy):
    """Diagonal wavefront schedule. Fill, overlap and drain an arbitrary station count."""
    e = x.env
    groups = stock_order(x)
    installations = x.ops("assemble")
    feeds = {f["part"]: f for f in e.get("feeds", [])}
    stations = e["stations"]
    transfer = x.op("transfer")
    out = x.op("deliver_exit")
    count = len(groups)
    step_angle = one(p["angle_deg"] for p in x.points if p["role"] == "index"
                     and p["transition"] == x.ops("index")[0]["transition"])
    require(step_angle * len(stations) == 360, "Unsupported indexing policy")
    sequence = []
    members = {}
    for group in groups:
        parts = group["parts"]
        require(len(parts) == len(installations), "Incomplete kit")
        for i, (m, op) in enumerate(zip(parts, installations)):
            src = feeds[i]["source"] if i in feeds else op["source"].split(".")[0]+"."+m
            members[m] = dict(material=m, input=src, target=e["exit"] if i == 0 else op["target"])
            if i in feeds:
                members[m]["prototype"] = op["subject"]
                members[m]["lane"] = op["subject"]
                if i == 0:
                    members[m]["assembly_members"] = {
                        a["subject"]: part for a, part in zip(installations, parts)
                    }
    # A part consumed at station j can be replenished at the start of the following beat.
    for beat in range(count + len(stations) - 1):
        advance = []
        if beat:
            index = x.ops("index")[(beat-1) % len(x.ops("index"))]
            advance.append(invoke(index, angleTag=quantity(beat * step_angle % 360, "°")))
        for part, lane in feeds.items():
            station_index = stations.index(installations[part]["target"])
            target = 0 if beat == 0 else beat-station_index
            if not (beat == 0 or 0 < target < count):
                continue
            m = groups[target]["parts"][part]
            supply = one(o for o in x.ops("source_feed") if o["subject"] == installations[part]["subject"])
            advance.append(position(supply, m, lane["pickup"], x.endpoint(lane["pickup"])))
        if advance:
            sequence.append(par(*advance))
        active = []
        for j, station in enumerate(stations):
            if not 0 <= beat-j < count:
                continue
            group = groups[beat-j]
            parts, lane = group["parts"], []
            for i, op in enumerate(installations):
                if op["target"] == station:
                    m = parts[i]
                    src = op["source"] if i in feeds else members[m]["input"]
                    lane.append(pick(op, m, src, station, grip(x, op["subject"])))
                    if op["behavior"] == "pick_and_place":
                        lane.append(home(op))
            for process_spec in e["operations"]:
                if process_spec["station"] == station:
                    k = process_spec
                    op = one(o for o in x.ops("process_tool") if o["device"] == k["robot"])
                    lane.append(process(op, parts[k["part"]], station, k["tool"], k["point"]))
            if station == stations[-1]:
                lane.extend([pick(transfer, parts[-1], station, e["placement"], grip(x,installations[-1]["subject"])),
                             home(transfer), position(out, group["root"], e["exit"]),
                             release(out, group["root"])])
            if lane:
                active.append(seq(*lane))
        sequence.append(par(*active))
    return jobs_task(x,[members[m] for m in x.materials]), seq(*sequence)
