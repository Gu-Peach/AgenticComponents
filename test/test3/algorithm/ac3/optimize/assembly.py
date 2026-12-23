"""Compose load/operation/unload roles and index occupied fixtures by beat."""

from ac3.core import require, one
from ac3.generation.tree import seq, par, position, release, invoke, home, pick, quantity, jobs_task
from .graph import Network


def tool_action(operation, material, station, tool, port):
    return invoke(
        operation,
        fields={"material": material, "station": station, "tool": repr(tool), "process": repr(port)},
    )


def bench(x):
    e = x.env
    assembly = {a["subject"]: a for a in x.ops("assemble")}
    hub = e["assembly_root"]
    rows = [
        dict(
            id="J" + str(i + 1),
            material=m,
            input=e["stock"][m],
            target=e["exit"] if m == hub else assembly[m]["target"],
        )
        for i, m in enumerate(x.materials)
    ]
    g = Network(jobs_task(x, rows))
    feed = x.op("source_feed")
    g.add("infeed", "上料带输送基体", position(feed, hub, e["pickup"], e["infeed"]), group="intake")
    stock = []
    for layer in e["layers"]:
        m = layer["material"]
        a = assembly[m]
        cmd = pick(a, m, a["source"], layer["location"], "grip")
        if m == hub:
            g.add("base", "人工备件按装配层序就位", stock, group="intake")
            g.add("mount", "装配来料并清空工位", [cmd, home(a)], ["base", "infeed"])
            previous = "mount"
        elif "mount" not in g.nodes:
            stock.append(cmd)
        else:
            previous = g.add(a["step"], "追加零件 " + m, cmd, [previous])
    take, put = x.op("tool_take"), x.op("tool_return")

    def dock(a):
        return invoke(
            a, behavior="move_to_pose", fields={"target": e["coupling"]}, reason="tool_docking"
        )

    g.add("tool", "对接并取工具", [dock(take), invoke(take)], [previous])
    work = x.op("process_tool")
    top = work["subject"]
    station = assembly[top]["target"]
    g.add(
        "work",
        "经上层操作口紧固",
        tool_action(work, top, station, e["tool_port"], e["process_port"]),
        ["tool"],
    )
    g.add("return", "对接工具架再释放工具", [dock(put), invoke(put)], ["work"])
    off = x.op("transfer")
    g.add(
        "unload",
        "卸总成并退出工位",
        [pick(off, top, station, off["target"], "grip"), home(off)],
        ["return"],
    )
    g.add(
        "out",
        "输送整件到交付口",
        position(x.op("deliver_exit"), hub, e["exit"], e["outfeed"]),
        ["unload"],
    )
    return g


def welding(x):
    e = x.env
    dock = x.op("dock")
    fit = x.op("assemble")
    part = fit["subject"]
    base = dock["subject"]
    routes = {base: (x.ops("convey")[0]["source"], e["exit"]), part: (fit["source"], fit["target"])}
    g = Network(
        jobs_task(x, [dict(material=m, input=routes[m][0], target=routes[m][1]) for m in x.materials])
    )
    g.add("base", "基体装载到位", position(dock, base, e["dock"], e["line"]))
    g.add(
        "install",
        "安装零件及机械臂撤离",
        [pick(fit, part, fit["source"], fit["target"], e["grasp"]), home(fit)],
        ["base"],
    )
    for a in x.ops("process_tool"):
        recipe = one(r for r in e["operations"] if r["robot"] == a["device"])
        g.add(
            a["step"],
            "加工 " + recipe["point"],
            tool_action(a, part, e["dock"], recipe["tool"], recipe["point"]),
            ["install"],
            "overlapping_process",
        )
    out = x.op("deliver_exit")
    g.add(
        "out",
        "交付成品",
        [position(out, base, e["exit"], e["line"]), release(out, base, e["line"])],
        [a["step"] for a in x.ops("process_tool")],
    )
    return g


def pipeline(x):
    e = x.env
    feed = {a["part"]: a for a in e.get("feeds", [])}
    install = x.ops("assemble")
    group_rows = e["groups"]
    if any(r["ids"] for r in x.stock):
        by_parts = {frozenset(t["parts"]): t for t in group_rows}
        group_rows = [by_parts[frozenset(r["ids"])] for r in x.stock]
    stations = e["stations"]
    rotations = x.ops("index")
    intervals = [p["angle_deg"] for p in x.points if p["role"] == "index"]
    angle = intervals[0]
    require(angle * len(stations) == 360, "Unknown angle interval")
    keyed = {}
    for group in group_rows:
        for j, (m, op) in enumerate(zip(group["parts"], install)):
            src = feed[j]["source"] if j in feed else x.endpoint(op["source"]) + "." + m
            row = dict(material=m, input=src, target=e["exit"] if m == group["root"] else op["target"])
            if j in feed:
                row.update(prototype=op["subject"], lane=op["subject"])
                if j == 0:
                    row["assembly_members"] = {a["subject"]: v for a, v in zip(install, group["parts"])}
            keyed[m] = row
    g = Network(jobs_task(x, [keyed[m] for m in x.materials]))
    g.choices["station_priority"] = ["load", "unload"]
    active = {}
    restock = set(feed)
    prev = []
    for t in range(len(group_rows) + len(stations) - 1):
        movement = []
        if t:
            movement.append(
                invoke(rotations[(t - 1) % len(rotations)], angleTag=quantity((t * angle) % 360, "°"))
            )
        for j in sorted(restock):
            first = stations.index(install[j]["target"])
            i = t - first if t else 0
            if i >= len(group_rows):
                continue
            src = one(v for v in x.ops("source_feed") if v["subject"] == install[j]["subject"])
            movement.append(
                position(
                    src, group_rows[i]["parts"][j], feed[j]["pickup"], x.endpoint(feed[j]["pickup"])
                )
            )
        restock.clear()
        # Advance the material identities, dropping the last (already emptied) fixture.
        active = {j + 1: group for j, group in active.items() if j + 1 < len(stations)}
        if t < len(group_rows):
            active[0] = group_rows[t]
        lanes = []
        for j, group in sorted(active.items()):
            lane = []
            parts = group["parts"]
            for i, op in enumerate(install):
                if op["target"] != stations[j]:
                    continue
                src = feed[i]["pickup"] if i in feed else keyed[parts[i]]["input"]
                lane.append(pick(op, parts[i], src, stations[j], "grip"))
                if i in feed:
                    restock.add(i)
                if op["behavior"] == "pick_and_place":
                    lane.append(home(op))
            for rec in e["operations"]:
                if rec["station"] == stations[j]:
                    task = one(op for op in x.ops("process_tool") if op["device"] == rec["robot"])
                    lane.append(
                        tool_action(task, parts[rec["part"]], stations[j], rec["tool"], rec["point"])
                    )
            if j == len(stations) - 1:
                off, out = x.op("transfer"), x.op("deliver_exit")
                lane.extend(
                    [
                        pick(off, parts[-1], stations[j], e["placement"], "grip"),
                        home(off),
                        position(out, group["root"], out["target"]),
                        release(out, group["root"]),
                    ]
                )
            if lane:
                lanes.append(seq(*lane))
        operations = par(*lanes)
        if operations["kind"] == "par":
            operations["station_wave"] = True
        program = seq(par(*movement) if movement else None, operations)
        title = "分度与工位交接 " + "、".join(gp["root"] for gp in active.values())
        prev = [g.add(f"beat{t+1}", title, program, prev, scope="fixture_cycle")]
    return g
