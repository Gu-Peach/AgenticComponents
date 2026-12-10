"""从发布的场景清单、设备契约和 GLB 构建初态观测。输出场景描述和带标签的双视图，导出到新目录时一并带上已有订单。"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory

from artifact_io import save
from entity_labels import MAP_FILE, LabelMap, dataset_labels, make_label_map
from stage1.capture_views import render_views
from stage1.carriers import rebuild_carriers
from project_paths import DATASET, ROOT, SOURCE

sys.path.insert(0, str(ROOT / "apps/scripts/lib"))
from scene_geometry import SceneGeometry


def read_json(path):
    """读取场景包的 JSON，兼容带 UTF-8 字节序标记的发布文件。"""
    return json.loads(path.read_text(encoding="utf-8-sig"))


def read_model(path, expected_hash):
    """核对模型 SHA-256 和 GLB 2 的块结构，返回场景元数据与内嵌二进制缓冲区。"""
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


def bind_roots(owners, roots, identity):
    """一个几何根只属于一个物体；嵌套设备在遍历时由最近的根决定归属。"""
    for root in roots:
        if root in owners and owners[root] != identity:
            raise ValueError(f"Ambiguous mesh ownership at node {root}")
        owners[root] = identity


def bind_material_samples(scene, geometry, prefab_roots, owner_roots):
    """已装料模板采用实际槽内每件的独立网格，其余模板使用发布者绑定的 GLB 样件。"""
    slots = {(s["carrier"], s["slot_id"]): s for s in scene["slots"]}
    stocked = set()
    for carrier in scene.get("carriers", {}).values():
        for binding in carrier["bindings"]:
            slot_id = binding["location"].split(".", 1)[1]
            slot = slots[carrier["prototype_ref"], slot_id]
            bind_roots(owner_roots, [geometry.resolve(slot["binding_name"])], binding["material"])
            stocked.add(binding["prototype_ref"])
    for template, roots in prefab_roots.items():
        if template not in stocked:
            bind_roots(owner_roots, roots, template)


def collect_scene(source, *, material_samples=False):
    """解析实例、可调度行为、槽位、驱动组和物理接口，并建立可渲染网格到所属实例的映射。"""
    manifest = read_json(source / "scene.json")
    model, binary = read_model(source / manifest["model"], manifest["model_sha256"])
    geometry = SceneGeometry(model)
    instances, owner_roots, prefab_roots, skills = {}, {}, {}, {}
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
        if device.get("display_name"):
            instances[name]["display_name"] = device["display_name"]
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
        is_template = device.get("asset_kind") == "material_prefab"
        if material_samples or not is_template:
            roots = [geometry.resolve(n) for n in binding.get("geometry_nodes", [binding["node"]])]
            if is_template:
                prefab_roots[name] = roots
            else:
                bind_roots(owner_roots, roots, name)
        for slot in device.get("prefab", {}).get("slots", []):
            row = {k: v for k, v in slot.items() if k not in ("node", "id")}
            if "node" in slot:
                row["node_name"] = geometry.selector(geometry.resolve(slot["node"]))["name"]
                row["binding_name"] = slot["node"]
            row["material_template"] = slot.get("material_template") or device["prefab"]["material_template"]
            slots.append({**row, "slot_id": slot["id"], "carrier": name})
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
    if any(item["asset_kind"] == "carrier_prefab" for item in instances.values()):
        bundle = read_json(source / ".generated/scene.bundle.json")
        for name, digest in bundle["source_hashes"].items():
            if hashlib.sha256((source / name).read_bytes()).hexdigest() != digest:
                raise ValueError(f"Stale published carrier source: {name}")
        description["carriers"] = rebuild_carriers(description, bundle)
    if material_samples:
        bind_material_samples(description, geometry, prefab_roots, owner_roots)
    owners = {}
    for mesh in geometry.meshes(model["scenes"][model["scene"]]["nodes"]):
        node = mesh
        while node not in owner_roots and node in geometry.parents:
            node = geometry.parents[node]
        if node in owner_roots:
            owners[mesh] = owner_roots[node]
    return description, geometry, binary, owners


def describe_connections(links, ports):
    """按端口角色核对两端兼容性，将端口对应的位置名附到连接上。连接的 a、b 仅表示两端。"""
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


def prepare(output, source=SOURCE, *, typed=True):
    """从源场景一次性生成编号、双图和两组订单。重建时先识别已有订单的命名版本。"""
    scene, geometry, binary, owners = collect_scene(source, material_samples=typed)
    scene_id = scene["scene_id"]
    labels = LabelMap(make_label_map(scene)) if typed else None
    orders = {}
    for name in ("tasks.json","tasks.vague.json"):
        path = output/name
        if not path.is_file():
            path = DATASET.parent/scene_id/name
        if path.is_file():
            rows = read_json(path)
            previous = dataset_labels(path.parent) if (path.parent/"scene.json").is_file() else None
            if previous:
                rows = previous.reversed().record_refs(rows)
        elif name=="tasks.json":
            manifest=read_json(source/"scene.json")
            goal=read_json(source/manifest["goal"])
            rows=[{"task_id":f"{scene_id}-order-001","scene_id":goal["scene_id"],
                   "instruction":goal.get("description",manifest["name"]),
                   "requirements":{"expected":goal["expected"],"all":goal["all"]}}]
        else:
            continue
        if not rows or any(t["scene_id"] != scene_id for t in rows):
            raise ValueError("Order and layout belong to different scenes")
        orders[name]=labels.record_refs(rows) if labels else rows
    sample_entities = {}
    if labels:
        scene=labels.scene(scene)
        sample_entities = {b["material"]: b["prototype_ref"] for c in scene.get("carriers", {}).values()
                           for b in c["bindings"]}
        owners={mesh:labels.entities.get(name,name) for mesh,name in owners.items()}
    output.mkdir(parents=True, exist_ok=True)
    # 两个视角先在同一临时目录中生成，再将 PNG 和引用它们的场景信息写回。
    with TemporaryDirectory(dir=output) as tmp:
        stage = Path(tmp)
        scene["views"] = render_views(stage,scene["instances"],geometry,binary,owners,scene_id,
                                      source_names=not typed,sample_entities=sample_entities)
        names=[v["image"] for v in scene["views"]]
        if labels:
            for view in scene["views"]:
                view["sha256"]=hashlib.sha256((stage/view["image"]).read_bytes()).hexdigest()
            save(stage/MAP_FILE,labels.record)
            names.append(MAP_FILE)
        for name,rows in orders.items():
            save(stage/name,rows)
            names.append(name)
        save(stage/"scene.json",scene)
        names.append("scene.json")
        originals={n:(output/n).read_bytes() if (output/n).exists() else None for n in names}
        installed=[]
        try:
            for n in names:
                (stage/n).replace(output/n)
                installed.append(n)
        except OSError:
            for n in reversed(installed):
                if originals[n] is None:
                    (output/n).unlink(missing_ok=True)
                else:
                    (output/n).write_bytes(originals[n])
            raise
    print(f"{scene['scene_id']}: {len(scene['instances'])} authored instances/templates, "
          f"{len(scene['slots'])} slots, {len(scene['views'])} views -> {output}")


def main(argv=None):
    """按场景 ID 选择工作台源目录，可指定独立目录导出观测与订单。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene", default="S01", choices=[f"S{i:02}" for i in range(1, 19)])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    prepare(args.output or DATASET.parent / args.scene, SOURCE.parent / args.scene)


def prepare_all(output):
    """逐场发布，限制同时解码的大模型数量；两种订单共用每场的同一份编号。"""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs=[pool.submit(prepare,output/sid,SOURCE.parent/sid) for sid in (f"S{i:02}" for i in range(1,19))]
        for job in jobs:
            job.result()


if __name__ == "__main__":
    main()
