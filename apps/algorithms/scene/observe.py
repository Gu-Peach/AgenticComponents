"""A bounded model-facing projection; bindings and absolute coordinates stay local."""

from collections import defaultdict
from algorithms.contracts import digest, read, save, require
from .views import render

PREFIX = {
    "conveyor": "C",
    "robot_arm": "R",
    "machine_tool": "M",
    "material_source_station": "F",
    "human_operator": "H",
    "workpiece": "W",
    "workpiece_carrier": "P",
    "agv": "A",
    "lift_table": "L",
    "linear_rail": "G",
    "storage_rack": "K",
    "rotary_table": "T",
}


def mapping(scene):
    groups = defaultdict(list)
    for key, device in scene.devices.items():
        prefix = "P" if device.get("asset_kind") == "carrier_prefab" else PREFIX.get(scene.type(key), "J")
        groups[prefix].append(key)
    result = {}
    for prefix, keys in groups.items():
        ordered = sorted(keys, key=lambda k: digest([scene.sid, prefix, k]))
        for i, key in enumerate(ordered, 1):
            result[key] = prefix + str(i)
    return result


def remap(value, labels):
    if isinstance(value, str):
        if value in labels:
            return labels[value]
        base, dot, suffix = value.partition(".")
        if dot and base in labels:
            return labels[base] + "." + suffix
    if isinstance(value, list):
        return [remap(v, labels) for v in value]
    if isinstance(value, dict):
        return {remap(k, labels): remap(v, labels) for k, v in value.items()}
    return value


def observe(scene, folder):
    labels = mapping(scene)
    pairs, slots, connections, skills, instances = {}, {}, [], {}, {}
    for key, device in scene.devices.items():
        contract = device["contract"]
        label = labels[key]
        spec = scene.type(key) + "." + digest(contract)[:12]
        items = {}
        for name, action in scene.skills(key).items():
            checks = lambda rows: [p.get("label", p.get("key", "")) for p in rows if isinstance(p, dict)]
            items[name] = {
                "name": action.get("display_name", name),
                "requires": checks(action.get("condition_contract", {}).get("preconditions", [])),
                "completion": checks(action.get("completion_contract", {}).get("checks", [])),
            }
        skills[spec] = {"device_type": scene.type(key), "behaviors": items}
        instances[label] = {
            "instance_id": label,
            "device_type": scene.type(key),
            "asset_kind": device.get("asset_kind", "device"),
            "skill_ref": spec,
            "display_name": contract.get("display_name", scene.type(key)),
            "locations": remap(list(device.get("locations", {})), labels),
        }
        for slot in device.get("prefab", {}).get("slots", []):
            slots[(label, slot["id"])] = {
                "slot_id": slot["id"],
                "carrier": label,
                "category": slot.get("appearance", {}).get("semantic_category", slot.get("category")),
                "material_template": labels.get(slot.get("material_template")),
                "occupied": bool(slot.get("source_node")),
            }
    for i, edge in enumerate(scene.manifest.get("connections", []), 1):
        ident = "E" + str(i)
        result = {"id": ident}
        for side in ("a", "b"):
            ep = edge[side]
            name, port = ep["instanceId"], ep["interfaceId"]
            require(name in scene.devices, "BINDING", "连接端点不存在 · " + name)
            d = scene.devices[name]
            p = next((v for v in d["contract"].get("interfaces", []) if v["interface_id"] == port), None)
            require(
                p and (name, port) not in pairs,
                "BINDING",
                name + "." + port + " 缺少接口或已占用",
                device=name,
            )
            pairs[name, port] = p["capabilities"]["snap"]
            locs = [k for k, v in d["locations"].items() if v.get("interface_id") == port]
            result[side] = {
                "instanceId": labels[name],
                "interfaceId": port,
                "role": pairs[name, port]["role"],
                "locations": remap(locs, labels),
            }
        a, b = (pairs[edge[s]["instanceId"], edge[s]["interfaceId"]] for s in ("a", "b"))
        require(a["role"] in b["accepts"] and b["role"] in a["accepts"], "BINDING", "连接两端角色不兼容")
        connections.append(result)
    id_map = {
        "scheme": "type-index/1",
        "scene_id": scene.sid,
        "model_sha256": scene.model_hash,
        "entities": labels,
        "inverse": {v: k for k, v in labels.items()},
        "source_nodes": {k: d["node_binding"] for k, d in scene.devices.items()},
        "connections": {
            e["id"]: "E" + str(i) for i, e in enumerate(scene.manifest.get("connections", []), 1)
        },
        "drive_groups": {k: "D" + str(i) for i, k in enumerate(scene.manifest.get("drive_groups", {}), 1)},
    }
    views = render(scene, labels, folder)
    obs = {
        "scene_id": scene.sid,
        "revision": scene.revision,
        "model_sha256": scene.model_hash,
        "snapshot_sha256": scene.source_hash,
        "description": "米制、Y 轴向上的设备及物料布局",
        "instances": instances,
        "skills": skills,
        "id_namespace": {"scheme": "type-index/1", "map_sha256": digest(id_map)},
        "connections": connections,
        "slots": list(slots.values()) + remap(scene.manifest.get("slots", []), labels),
        "initial": remap(scene.manifest.get("initial", {}), labels),
        "drive_groups": {
            id_map["drive_groups"][k]: remap(v, labels)
            for k, v in scene.manifest.get("drive_groups", {}).items()
        },
        "environment": remap(scene.manifest.get("environment", []), labels),
        "views": views,
    }
    save(folder / "scene.json", obs)
    save(folder / "id-map.json", id_map)
    return load_observation(scene, folder)


def load_observation(scene, folder):
    for name in ("scene.json", "id-map.json", "top.png", "oblique.png"):
        require(
            (folder / name).is_file(),
            "MISSING_ARTIFACT",
            f"修订 v{scene.revision} 缺少观测 {name}",
            file=name,
        )
    obs = read(folder / "scene.json")
    ids = read(folder / "id-map.json")
    require(
        obs["scene_id"] == scene.sid
        and obs["snapshot_sha256"] == scene.source_hash
        and obs["model_sha256"] == ids["model_sha256"] == scene.model_hash
        and digest(ids) == obs["id_namespace"]["map_sha256"]
        and ids["scene_id"] == scene.sid
        and obs["revision"] == scene.revision
        and ids["entities"] == mapping(scene)
        and ids["inverse"] == {v: k for k, v in ids["entities"].items()}
        and set(obs["instances"]) == set(ids["inverse"]),
        "STALE",
        "场景、几何与编号映射版本不一致",
    )
    require([v["view"] for v in obs["views"]] == ["top", "oblique"], "VIEWS", "规划要求俯视与斜视两张图")
    for v in obs["views"]:
        require(
            v["image"] == v["view"] + ".png" and digest((folder / v["image"]).read_bytes()) == v["sha256"],
            "STALE",
            "观测视图摘要不一致",
        )
    return obs, ids
