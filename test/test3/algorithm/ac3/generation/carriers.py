"""Coupled lines, preloaded bins, pallet unloading, loading and machining."""
from ac3.core import one, require
from .tree import (carrier_task, loop, seq, par, grouped_by_step, precedes, invoke, home,
                   position, exit_line, release, stop, subject, pick)


def synthesize(x, policy):
    header = carrier_task(x)
    carrier = header["carrier_template"]
    package = x.devices[carrier]["prefab"]
    categories = {s["category"] for s in package["slots"]}
    station_by_point = {p["reference"]: p for p in x.locations}
    mat = "item.material"
    pallet = "pallet.id"
    body, lanes, exits = [], [], []

    def flush():
        if not lanes:
            return
        may_overlap = policy["parallel"] and all(
            not precedes(a, b, x.steps) and not precedes(b, a, x.steps)
            for i, (a, _) in enumerate(lanes) for b, _ in lanes[i+1:])
        order = lanes[::-1] if may_overlap and policy["reverse_lanes"] else lanes
        join = par if may_overlap else seq
        body.append(join(*(n for _, n in order)))
        if exits:
            body.append(join(*exits))
        lanes.clear()
        exits.clear()

    for step, group in grouped_by_step(x):
        task = {o["op"]: o for o in group}
        if "dock" in task:
            flush()
            dock = task["dock"]
            bind = station_by_point[dock["target"]]
            target = repr("scene.sorting") if bind["sorting"] else bind["reference"]
            body.append(position(group, pallet, target, bind["controller"]))
            continue
        if "deliver_exit" in task and task["deliver_exit"]["subject"] == carrier:
            flush()
            out = task["deliver_exit"]
            body.append(position(group, pallet, out["target"], out["device"]))
            if package["kind"] == "empty_carrier" or x.ops("process_machine"):
                body.extend([release(out, pallet), stop(out)])
            continue
        if not ({"load_slot", "unload_slot"} & task.keys()):
            continue
        handling = task.get("unload_slot") or task["load_slot"]
        category = handling["category"]
        collection = "pallet.items"
        if len(categories) > 1:
            require(category in categories, "Unresolved category " + category)
            collection = f"select(pallet.items, category={category!r})"
        robots = []
        if "process_machine" in task:
            machine, give, take = task["process_machine"], task["unload_slot"], task["load_slot"]
            robots.extend([pick(give, mat, "item.source", give["target"]), home(give),
                           invoke(machine, subject_id=subject(mat)),
                           pick(take, mat, take["source"], "item.source"), home(take)])
        elif "load_slot" in task:
            load = task["load_slot"]
            feed = [o for o in group if o["op"] in ("convey", "seam_transfer")]
            robots.extend([position(feed, mat, load["source"], x.endpoint(load["source"])),
                           pick(load, mat, load["source"], "item.target"), home(load)])
        else:
            take = task["unload_slot"]
            dest = one((v for v in x.ops("deliver_exit")
                        if v["subject"] == take["subject"] and v["category"] == take["category"]),
                       "material exit")
            grasp = x.devices[take["subject"]]["grasping"]
            frame = grasp.get("preferred_grasp") if grasp.get("frames") else None
            robots.append(pick(take, mat, "item.source", take["target"], frame))
            if policy["withdraw"] == "pallet" and x.ops("dock"):
                exits.append(home(take))
            else:
                robots.append(home(take))
            robots.extend([exit_line(dest, mat), release(dest, mat)])
            if policy["stop"] and len(x.locations) <= 1:
                robots.append(stop(dest))
        lanes.append((step["id"], loop("item", collection, seq(*robots))))
    flush()
    return header, loop("pallet", "task.pallets", seq(*body))
