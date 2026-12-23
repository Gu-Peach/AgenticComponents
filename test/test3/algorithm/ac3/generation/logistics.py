"""Row loading, cross-batch cutting logistics and shuttle cells."""
from ac3.core import require, one
from .tree import (carrier_task, jobs_task, seq, par, loop, position, subject, release, invoke, pick,
                   home, quantity)


def rows(x, policy):
    e = x.env
    pallet = one(x.pallets)
    lifts = x.ops("lift")
    levels = [p["position_m"][1] for p in x.points if p["role"] == "lift"]
    stages = []
    offset = 0
    for op, stroke in zip(x.ops("load_slot"), x.push):
        parts = x.materials[offset:offset + op["units"]]
        require(len(parts) == len(e["columns"]), "Incomplete row")
        stage = seq(*(position(op, m, target, e["roller"]) for m, target in zip(parts, e["columns"])))
        if not offset:
            docking = seq(position(x.op("dock"), pallet, e["dock"], e["deck"]),
                          invoke(lifts[0], move_to_level=quantity(levels[0])))
            stage = par(docking, stage)
        stages.extend([stage, invoke(op, position_m=quantity(stroke)),
                       invoke(op, position_m=quantity(0), reason="retract")])
        offset += op["units"]
    require(offset == len(x.materials), "Unassigned row items")
    leave = x.op("deliver_exit")
    return carrier_task(x), seq(*stages, invoke(lifts[-1], move_to_level=quantity(levels[-1])),
                                position(leave, pallet, e["exit"], e["deck"]),
                                release(leave, pallet, e["deck"]))


def selected_bins(x):
    return {o["subject"]: o["device"] for o in x.ops("store")}


def cutting(x, policy):
    e = x.env
    blank, scrap = x.ops("lift_accept_release")
    table, drop = x.ops("lift_release")
    rail, waste = x.ops("carry_rail")
    cut = x.op("process_machine")
    sheet = cut["subject"]
    parts = x.ops("transfer")
    outgoing = {o["subject"]:o for o in x.ops("deliver_exit")}
    material_exit = outgoing[sheet]
    group_size = len(parts)+1
    head, body, deliveries = [], [], []
    feed = x.ops("convey")[0]
    categories = [o["subject"] for o in parts]
    for i in range(0, len(x.materials), group_size):
        chunk = x.materials[i:i+group_size]
        ids = {cat.lower(): one(m for m in chunk[1:] if m.startswith(cat)) for cat in categories}
        head.append(dict(material=chunk[0], prototype=sheet, kind="sheet", **ids,
                         input=feed["target"], target=material_exit["target"]))
        for material in chunk[1:]:
            cat = one(c for c in categories if material.startswith(c))
            head.append(dict(material=material, prototype=cat, kind="part", input=table["target"],
                             target=outgoing[cat]["target"]))
    mat = "job.material"
    def move(op, loc):
        return invoke(op, target=op["device"]+"."+loc)
    body.extend([position(feed, mat, blank["source"], e["feed"]), move(rail, "feed"),
                 invoke(blank, fields={"material": mat, "source": blank["source"]}),
                 move(rail, "table"), invoke(table, fields={"material": mat, "target": table["target"]}),
                 position(cut, mat, cut["source"], e["table"]), invoke(cut, subject_id=subject(mat)),
                 position(cut, mat, table["target"], e["table"])])
    for op in parts:
        key = op["subject"]
        body.append(pick(op, "job."+key.lower(), op["source"], op["target"], "grip"))
        agv = next(a for a in x.ops("agv_group") if a["subject"] == key)
        group = one(b["group"] for b in e["bins"] if b["category"] == key)
        out = outgoing[key]
        delivery = head[0][key.lower()]
        deliveries.append(seq(invoke(agv, source=agv["source"], target=agv["target"], group=repr(group)),
                              position(out, delivery, out["target"]), release(out, delivery)))
    body.extend([home(parts[-1]),invoke(scrap,fields=dict(material=mat,source=scrap["source"])),
                 move(waste, "waste"),invoke(drop,fields=dict(material=mat,target=drop["target"])),
                 position(material_exit,mat,material_exit["target"]),release(material_exit,mat)])
    return jobs_task(x, head), par(loop("job","select(task.jobs, kind='sheet')",seq(*body)),par(*deliveries))


def shuttles(x, policy):
    env = x.env
    lanes = env["lanes"]
    take, leave = env["input_shuttle"], env["output_shuttle"]
    body = []
    for i in range(0, len(x.pallets), len(lanes)):
        load, clear, park = [], [], []
        for j, cfg in enumerate(lanes):
            pid = x.pallets[i+j]
            op = one(o for o in x.ops("load_slot") if i+j+1 in o["batches"])
            require(op["device"] == cfg["robot"] and cfg["load"] == op["target"], "Lane mismatch")
            port = env["infeed"]
            body.append(position(op,pid,port+".receive",port))
            if j:
                body.append(invoke(op,take,"move_to_location",target=cfg["in_rail"]))
            body.append(position(op,pid,op["target"],cfg["conveyor"]))
            part = "item.material"
            acts = seq(position(op,part,cfg["pickup"],env["box_line"]),
                       pick(op,part,op["source"],"item.target","grip"))
            load.append(loop("pallet", f"select(task.pallets, id={pid!r})", loop("item","pallet.items",acts)))
            clear.append(home(op))
            park.extend([invoke(op,leave,"move_to_location",target=cfg["out_rail"]),
                         position(op,pid,cfg["conveyor"]+".merge",cfg["conveyor"]),
                         invoke(op,leave,"move_to_location",target=leave+".out"),
                         position(op,pid,env["parking_points"][i+j],env["exit_line"])])
        body.extend([invoke(op,take,"move_to_location",target=lanes[0]["in_rail"]),
                     par(*load),par(*clear),*park])
    return carrier_task(x),seq(*body)
