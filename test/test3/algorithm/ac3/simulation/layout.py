"""Input-only layout overlays. No accesses to process.py, process.body or compiled calls."""
from ac3.core import require, one, read, write
from ac3.generation.assemblies import stock_order
from ac3.generation.logistics import selected_bins
from ac3.generation.packaging import feeds


def bind_layout(x, manifest, dst):
    env = manifest["environment"][0]
    if env.get("kind") == "indexed_assembly_pipeline":
        env["groups"] = stock_order(x)
    if env.get("kind") == "sheet_cutting":
        bins = selected_bins(x)
        ports = {q["id"]:dict(q) for q in env["bins"]}
        require(set(bins.values()) == set(ports), "Missing bin")
        for bin_ in env["bins"]:
            target = ports[bins[bin_["category"]]]
            bin_.update({k:target[k] for k in ("id","point","pickup")})
    if env.get("kind") != "layered_packaging":
        return []
    config = {r["robot"]: r for r in env["sides"]}
    sequence, bays = [], {}
    for i in range(1,len(x.pallets)+1):
        tasks = [o for o in x.ops("load_slot") if i in o["batches"]]
        robot, bay = one({(o["device"],x.endpoint(o["target"])) for o in tasks})
        side = config[robot]
        require(bay in side["bays"], "Different loading side")
        require(all(x.endpoint(o["source"]) in side["buffers"]+[side["magazine"]] for o in tasks),
                "Wrong buffer")
        if robot not in sequence:
            sequence.append(robot)
            bays[robot] = []
        if bay not in bays[robot]:
            bays[robot].append(bay)
        require(sequence[(i-1)%len(config)] == robot, "Unsupported dispensing order")
    sides = [config[robot] for robot in sequence]
    for j,side in enumerate(sides):
        side["bays"] = bays[sequence[j]]
    env["sides"] = sides
    carrier = one(k for k,d in x.devices.items() if d["prefab"])
    path = dst / f"device/{carrier}.json"
    instance = read(path)
    for slot in instance["prefab"]["slots"]:
        key = "magazine" if slot["category"]=="pad" else "source"
        slot["source_devices"] = [s[key] for s in sides]
    write(path, instance)
    return feeds(x)
