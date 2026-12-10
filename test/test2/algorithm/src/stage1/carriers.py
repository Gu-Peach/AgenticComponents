"""从已发布的载具、槽位与实际初态提取载荷。容量和当前占用分别核验。"""
from collections import Counter, defaultdict


LOADING = {
    "name": "装载", "slot_source": "slots", "accepts_by": "material_template",
    "confirm_behavior": "confirm_load", "effect": "实际放稳并完成交接时，建立载具槽位与物料实例的承载关系。",
    "release_condition": "取件方完成接收，原槽位的物料已移出。",
}


def template_slots(scene):
    """按载具模板和具名槽位建索引，拒绝重复槽位和未知物料模板。"""
    slots = defaultdict(dict)
    entities = scene["instances"]
    for row in scene["slots"]:
        owner, key, material = row["carrier"], row["slot_id"], row["material_template"]
        if entities[owner]["asset_kind"] != "carrier_prefab" or entities[material]["asset_kind"] != "material_prefab":
            raise ValueError(f"Invalid slot templates {owner}.{key} / {material}")
        if key in slots[owner]:
            raise ValueError(f"Duplicate slot {owner}.{key}")
        slots[owner][key] = row
    return slots


def rebuild_carriers(scene, bundle):
    """对齐实际采用的 GLB 载具、初态库存、槽内原始网格与已发布的 source，忽略未来的 target。"""
    templates = template_slots(scene)
    for owner in templates:
        skill = scene["skills"][scene["instances"][owner]["skill_ref"]]
        if "confirm_load" in skill["behaviors"]:
            skill["loading"] = dict(LOADING)
    initial = scene["initial"]
    identity = initial.get("existing_carrier")
    if not identity:
        return {}
    if bundle["id"] != scene["scene_id"] or bundle["model_sha256"] != scene["model_sha256"]:
        raise ValueError("Published carrier inventory belongs to another layout")
    devices = {row["instance_id"]: row for row in bundle["devices"]}
    carrier = devices[identity]
    proto = carrier["prototype_ref"]
    if (proto not in templates or initial.get("carrier_template", proto) != proto
            or carrier["creation_policy"] != "adopt_existing_glb"):
        raise ValueError(f"Invalid initial carrier {identity}")
    inventory = carrier.get("initial_inventory", {}).get("contents")
    declared = initial.get("contents")
    if declared is not None and inventory is not None and sorted(inventory) != sorted(declared):
        raise ValueError(f"Conflicting inventories for {identity}")
    contents = declared if inventory is None else inventory
    manifest = [row for row in bundle["process"]["task"].get("pallets", []) if row["id"] == identity]
    if len(manifest) > 1:
        raise ValueError(f"Duplicate initial inventory record for {identity}")
    items = manifest[0]["items"] if manifest else []
    bindings = []
    used = set()
    for item in items:
        if "source" not in item:
            continue
        prefix, sep, key = item["source"].partition(".")
        slot = templates[proto].get(key)
        material = devices[item["material"]]
        if (prefix != identity or not sep or key in used or not slot or not slot.get("node_name")
                or material.get("initial_support") != identity or material.get("creation_policy") != "adopt_existing_glb"
                or slot["material_template"] != material["prototype_ref"] or slot["category"] != item["category"]):
            raise ValueError(f"Invalid initial binding {item['material']} at {item['source']}")
        used.add(key)
        bindings.append({"location": item["source"], "material": item["material"],
                         "prototype_ref": material["prototype_ref"], "category": item["category"]})
    bound = [row["material"] for row in bindings]
    if len(bound) != len(set(bound)) or (contents is not None and sorted(bound) != sorted(contents)):
        raise ValueError(f"Incomplete or duplicate material identity at {identity}")
    if bound and contents is None:
        raise ValueError(f"Missing inventory for declared bindings on {identity}")
    state = "loaded" if bound else ("unknown" if contents is None else "empty")
    return {identity: {"prototype_ref": proto, "skill_ref": scene["instances"][proto]["skill_ref"],
                       "load_state": state, "bindings": bindings}}


def payload_inventory(scene, slots):
    """仅投影载具占用的白名单字段，再按容量与唯一物料身份核验。"""
    capacities = {owner: {"total": len(rows), "by_material_template":
                  dict(Counter(slot["material_template"] for slot in rows.values()))} for owner, rows in slots.items()}
    carriers, materials = {}, set()
    for identity, carrier in scene.get("carriers", {}).items():
        proto = carrier["prototype_ref"]
        occupied = set()
        bindings = []
        for item in carrier["bindings"]:
            owner, _, key = item["location"].partition(".")
            slot = slots.get(proto, {}).get(key)
            if (owner != identity or not slot or key in occupied or item["material"] in materials
                    or slot["material_template"] != item["prototype_ref"] or slot["category"] != item["category"]):
                raise ValueError(f"Conflicting observed binding {item['location']}")
            occupied.add(key)
            materials.add(item["material"])
            binding = {k: item[k] for k in ("location", "material", "prototype_ref", "category")}
            template_name = scene["instances"][item["prototype_ref"]].get("display_name")
            if template_name:
                if "material_name" in item and item["material_name"] != template_name:
                    raise ValueError(f"装载物料的名称与模板不符 {item['material']}")
                binding["material_name"] = template_name
            bindings.append(binding)
        state = carrier["load_state"]
        if (state not in ("loaded", "empty", "unknown") or bool(bindings) != (state == "loaded")
                or scene["instances"][proto]["skill_ref"] != carrier["skill_ref"]):
            raise ValueError(f"Inconsistent observed carrier {identity}")
        carriers[identity] = {**{k: carrier[k] for k in ("prototype_ref", "skill_ref", "load_state")},
                              "bindings": bindings}
    if scene.get("initial", {}).get("existing_carrier") not in (None, *carriers):
        raise ValueError("Initial carrier missing from observations; rebuild the dataset")
    return capacities, carriers
