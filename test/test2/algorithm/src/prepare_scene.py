"""Build two initial-state observations from a published workcell and its GLB."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory

from capture_views import render_views
from project_paths import DATASET, ROOT, SOURCE

sys.path.insert(0, str(ROOT / "apps/scripts/lib"))
from scene_geometry import SceneGeometry


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def read_model(path, expected_hash):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_hash:
        raise ValueError("GLB differs from scene.model_sha256")
    magic, version, size, json_size, kind = struct.unpack_from("<4sIII4s", raw)
    if (magic, version, size, kind) != (b"glTF", 2, len(raw), b"JSON"):
        raise ValueError("Expected a glTF 2 binary scene")
    offset = 20 + json_size
    binary_size, kind = struct.unpack_from("<I4s", raw, offset)
    if kind != b"BIN\0" or offset + 8 + binary_size != len(raw):
        raise ValueError("Expected one embedded BIN chunk")
    return json.loads(raw[20:offset]), memoryview(raw)[offset + 8:]


def collect_scene(source):
    manifest = read_json(source / "scene.json")
    model, binary = read_model(source / manifest["model"], manifest["model_sha256"])
    geometry = SceneGeometry(model)
    instances, owner_roots, skills = {}, {}, {}
    ports = {}
    slots = []
    for filename in manifest["devices"]:
        path = source / filename
        device = read_json(path)
        name = device["instance_id"]
        contract = read_json(path.parent / device["contract_ref"])
        kind = contract["device_type"]
        binding = device["node_binding"]
        if binding["model_sha256"] != manifest["model_sha256"] or binding["status"] != "bound":
            raise ValueError(f"Unresolved or stale node binding for {name}")
        index = geometry.resolve(binding["node"])
        selected = geometry.selector(index)
        for port in contract.get("interfaces", []):
            ports[name, port["interface_id"]] = {"snap": port["capabilities"]["snap"]}
        for location_id, location in device.get("locations", {}).items():
            if "interface_id" in location:
                key = (name, location["interface_id"])
                if key not in ports:
                    raise ValueError(f"{location_id} references unknown physical interface {key}")
                ports[key].setdefault("locations", []).append(location_id)
        instances[name] = {
            "instance_id": name, "device_type": kind,
            "node_name": selected["name"], "binding_name": binding["node"],
            "asset_kind": device.get("asset_kind", "device"),
            "locations": list(device.get("locations", {})),
            "skill_ref": contract["device_spec_id"],
        }
        access = device.get("model", {}).get("access", {})
        if access.get("inbound") and access.get("outbound"):
            instances[name]["access"] = {k: access[k] for k in ("inbound", "outbound")}
        skills[contract["device_spec_id"]] = {
            "device_type": kind,
            "behaviors": {
                a["behavior_id"]: {
                    "name": a["display_name"],
                    "requires": list(dict.fromkeys(c["label"] for c in
                                                   a["condition_contract"]["preconditions"])),
                    "completion": list(dict.fromkeys(c["label"] for c in
                                                     a["completion_contract"].get("checks", []))),
                }
                for a in contract["transport_behaviors"] if a["schedulable"]
            },
        }
        # Only the carrier's own geometry and actual devices get device labels.
        # Slot nodes below carry the separate identities of the physical workpieces.
        if device.get("asset_kind") != "material_prefab":
            roots = [geometry.resolve(n) for n in binding.get("geometry_nodes", [binding["node"]])]
            for root in roots:
                if root in owner_roots:
                    raise ValueError(f"Ambiguous mesh ownership at node {root}")
                owner_roots[root] = name
        for slot in device.get("prefab", {}).get("slots", []):
            row = {k: v for k, v in slot.items() if k not in ("node", "id")}
            if "node" in slot:
                row["node_name"] = geometry.selector(geometry.resolve(slot["node"]))["name"]
                row["binding_name"] = slot["node"]
            row["material_template"] = slot.get("material_template") or device["prefab"]["material_template"]
            slots.append({**row, "slot_id": slot["id"], "carrier": name})
    owners = {}
    # A mounted child has its own identity even when its parent owns the assembly.
    for mesh in geometry.meshes(model["scenes"][model["scene"]]["nodes"]):
        node = mesh
        while node not in owner_roots and node in geometry.parents:
            node = geometry.parents[node]
        if node in owner_roots:
            owners[mesh] = owner_roots[node]
    environment = [{k: v for k, v in row.items() if k in
                    ("kind", "source_device", "target", "source", "sources", "carrier_template",
                     "material_template", "entry", "exit", "stock", "bin", "carton_source",
                     "pallet_source", "ramp", "infeed", "outfeed")}
                   for row in manifest["environment"]]
    description = {
        "scene_id": manifest["id"], "model_sha256": manifest["model_sha256"],
        "description": "S01 初始车间包括四段输送设备、两台机械臂和一个供料设备。"
                       "初始托盘已装料，槽位表给出各工件节点以及对应的类别和外观。"
                       "两个视角拍摄同一时刻，图中标签与实例表使用同一 ID。",
        "instances": instances, "skills": skills, "slots": slots,
        "initial": manifest.get("initial", {}), "environment": environment,
        "connections": describe_connections(manifest.get("connections", []), ports),
        "drive_groups": {k: {"members": v["members"], "mode": v["mode"]}
                         for k, v in manifest.get("drive_groups", {}).items()},
    }
    if manifest["id"] != "S01":
        description["description"] = f'{manifest["id"]} 初态模型，双视角标签对应同一组实例。'
    return description, geometry, binary, owners


def describe_connections(links, ports):
    """Resolve authored physical links; a/b order does not imply a flow direction."""
    connections = []
    for link in links:
        connection = {"id": link["id"]}
        endpoints = []
        for side in ("a", "b"):
            end = link[side]
            key = (end["instanceId"], end["interfaceId"])
            if key not in ports:
                raise ValueError(f"Unknown physical interface in {link['id']}: {key}")
            port = ports[key]
            endpoints.append(port["snap"])
            connection[side] = {**end, "role": port["snap"]["role"],
                                "locations": port.get("locations", [])}
        a, b = endpoints
        if a["role"] not in b["accepts"] or b["role"] not in a["accepts"]:
            raise ValueError(f"Incompatible physical interfaces in {link['id']}")
        connections.append(connection)
    return connections


def prepare(output, source=SOURCE):
    scene, geometry, binary, owners = collect_scene(source)
    scene_id = scene["scene_id"]
    task_path = output / "tasks.json"
    authored = DATASET.parent / scene_id / "tasks.json"
    if task_path.is_file() or authored.is_file():
        tasks = read_json(task_path if task_path.is_file() else authored)
        if not tasks or any(task["scene_id"] != scene_id for task in tasks):
            raise ValueError("Order and layout belong to different scenes")
    else:
        manifest = read_json(source / "scene.json")
        goal = read_json(source / manifest["goal"])
        if goal["scene_id"] != scene_id:
            raise ValueError("Order and layout belong to different scenes")
        tasks = [{"task_id": f"{scene_id}-order-001", "scene_id": scene_id,
                  "instruction": goal.get("description", manifest["name"]),
                  "requirements": {"expected": goal["expected"], "all": goal["all"]}}]
    output.mkdir(parents=True, exist_ok=True)
    # Finish rendering both views before publishing any output.
    with TemporaryDirectory(dir=output) as tmp:
        stage = Path(tmp)
        scene["views"] = render_views(stage, scene["instances"], geometry, binary, owners, scene["scene_id"])
        if not task_path.is_file():
            (stage / "tasks.json").write_text(json.dumps(tasks, ensure_ascii=False, indent=2)
                                              + "\n", encoding="utf-8")
        (stage / "scene.json").write_text(
            json.dumps(scene, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for view in scene["views"]:
            (stage / view["image"]).replace(output / view["image"])
        if (stage / "tasks.json").exists():
            (stage / "tasks.json").replace(task_path)
        (stage / "scene.json").replace(output / "scene.json")
    print(f"{scene['scene_id']}: {len(scene['instances'])} authored instances/templates, "
          f"{len(scene['slots'])} slots, {len(scene['views'])} views -> {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene", default="S01", choices=[f"S{i:02}" for i in range(1, 19)])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    prepare(args.output or DATASET.parent / args.scene, SOURCE.parent / args.scene)
