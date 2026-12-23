"""Derive group and pallet movements from the planned batch assignments."""
from ac3.core import require, one
from .tree import carrier_task, seq, par, invoke, position, quantity, pick, release


def groups(x, batch):
    cursor = 0
    for op in x.ops("load_slot"):
        if batch not in op["batches"]:
            continue
        size = op["grip_size"]
        require(size > 0 and op["units"] % size == 0, "Partial grip")
        for _ in range(op["units"] // size):
            yield op, cursor, size
            cursor += size


def feeds(x):
    return [[op["source"] for op, _, _ in groups(x,i)] for i in range(1,len(x.pallets)+1)]


def synthesize(x, policy):
    head = carrier_task(x)
    slots = x.devices[head["carrier_template"]]["prefab"]["slots"]
    first = x.pallets[0]
    feed = x.ops("agv_group")[0]
    fork = feed["device"]
    dock = x.env["stack_stop"]
    actions = [position(feed,first,feed["source"],x.endpoint(feed["source"])),
               invoke(feed,group=repr("stack"),source=fork+".stack",target=fork+".main"),
               position(feed,first,dock,x.endpoint(dock))]
    pair_width = len(x.env["sides"])
    def one_batch(kind, batch):
        return one(t for t in x.ops(kind) if batch in t["batches"])
    for start in range(0,len(x.pallets),pair_width):
        lanes, finish = [], []
        for i in range(start, start+pair_width):
            pallet = x.pallets[i]
            batch = i+1
            deck = one_batch("dock",batch)
            actions.append(position(deck,pallet,deck["target"]))
            loading = []
            for op, k, size in groups(x,batch):
                slot = slots[k]
                require(slot["material_template"]==op["subject"], "Template order mismatch")
                part = x.materials[i*len(slots)+k]
                if size>1:
                    loading.append(position(op,part,op["source"],x.endpoint(op["source"])))
                loading.append(pick(op,part,op["source"],pallet+"."+slot["id"],"grip"))
            require(k+size==len(slots), "Missing grip or layer")
            lanes.append(seq(*loading))
            rotations = [t for t in x.ops("index") if batch in t["batches"]]
            first_turn, second_turn, turn = rotations
            slide = [t for t in x.ops("carry_rail") if batch in t["batches"]]
            rail = slide[0]["device"]
            take = one(t for t in x.ops("agv_group")[1:] if batch in t["batches"])
            end = one_batch("deliver_exit",batch)
            finish.extend([
                position(first_turn,pallet,first_turn["source"],x.endpoint(first_turn["source"])),
                invoke(first_turn,angleTag=quantity(first_turn["angle_deg"],"°")),
                invoke(second_turn,angleTag=quantity(second_turn["angle_deg"],"°")),
                position(turn,pallet,turn["source"],x.endpoint(turn["source"])),
                invoke(turn,angleTag=quantity(turn["angle_deg"],"°")),
                position(slide[0],pallet,slide[0]["source"],x.endpoint(slide[0]["source"])),
                invoke(turn,angleTag=quantity(0,"°"),reason="reset_index"),
                invoke(slide[1],target=slide[1]["target"]),
                position(take,pallet,take["source"],x.endpoint(take["source"])),
                invoke(slide[-1],target=rail+".receive",reason="reset_axis"),
                invoke(take,group=repr(pallet),source=fork+".full",target=fork+".end"),
                position(end,pallet,end["target"]),release(end,pallet)])
        actions.append(par(*lanes))
        actions.extend(finish)
    return head, seq(*actions)
