"""Assemble versioned layout kits without publishing any process or reusing generated answers."""

from pathlib import Path
import hashlib, json, math, struct, sys
from importlib.util import spec_from_file_location, module_from_spec
from copy import deepcopy

APPS = Path(__file__).resolve().parents[1]
PUBLIC = APPS / "public"
spec = spec_from_file_location("workbench_scene", APPS / "scripts/build-scene-catalog.py")
compiler = module_from_spec(spec)
spec.loader.exec_module(compiler)
from scene_geometry import SceneGeometry
from scene_devices import load_scene_devices
from scene_layout import bind_position_targets

read = compiler.read


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        if not path.exists() or path.read_bytes() != data:
            path.write_bytes(data)
    else:
        compiler.write_generated(path, data)


def build_assembly(layout):
    catalog = {d["specId"]: d for d in read(PUBLIC / "modles/index.json")["entries"]}
    for model in read(PUBLIC / "modles/scene-models.json")["entries"]:
        catalog[model["specId"]] = {**model, "modelSha256": model["sha256"]}
    definitions = {}
    instances = []
    for item in layout["devices"]:
        ref = item["model"]
        spec = catalog[ref]
        definitions[ref] = {
            "specId": ref,
            "deviceType": spec["deviceType"],
            "revision": spec["revision"],
            "asset": {
                "assetId": "sha256-" + spec["modelSha256"],
                "sha256": spec["modelSha256"],
                "sourceUrl": spec["modelUrl"],
            },
        }
        instances.append(
            {
                "instanceId": item["id"],
                "specId": ref,
                "specRevision": spec["revision"],
                "name": item["name"],
                "paramOverrides": item.get("parameters", {}),
                "visible": True,
                "bindings": {},
                "transform": {
                    "position": item["position"],
                    "rotation": [0, math.radians(item.get("yaw_deg", 0)), 0],
                    "scale": [1, 1, 1],
                },
            }
        )
    return {
        "sceneId": layout["id"],
        "name": layout["name"],
        "revision": layout["revision"],
        "definitions": list(definitions.values()),
        "instances": instances,
        "connections": layout["connections"],
        "coordinate_system": {"frame": "scene_world_m", "length_unit": "m", "up_axis": "Y"},
        "initial": {},
        "locations": {},
        "drive_groups": {},
        "environment": [],
        "slots": [],
    }


def shift(geom, node, delta):
    parent = geom.parents.get(node)
    if parent is None:
        local = delta
    else:
        m = geom.world(parent)
        basis = [m[j : j + 3] for j in (0, 4, 8)]
        local = [sum(a * b for a, b in zip(col, delta)) / sum(a * a for a in col) for col in basis]
        if max(abs(sum(basis[j][i] * local[j] for j in range(3)) - delta[i]) for i in range(3)) > 1e-7:
            raise ValueError("Imported frame contains shear")
    n = geom.nodes[node]
    xyz = n["matrix"][12:15] if "matrix" in n else n.get("translation", [0, 0, 0])
    dest = [a + b for a, b in zip(xyz, local)]
    if "matrix" in n:
        n["matrix"][12:15] = dest
    else:
        n["translation"] = dest


def build_kit(layout, target):
    sid = layout["id"]
    source = PUBLIC / "scene" / layout["kit"]
    scene = read(source / "scene.json")
    model = (source / scene["model"]).read_bytes()
    if hashlib.sha256(model).hexdigest() != scene["model_sha256"]:
        raise ValueError("Kit model changed")
    size = struct.unpack_from("<I", model, 12)[0]
    gltf = json.loads(model[20 : 20 + size])
    geom = SceneGeometry(gltf)
    authored = {}
    for filename in scene["devices"]:
        data = read(source / filename)
        owner = data["instance_id"]
        delta = layout.get("translate_m", {}).get(owner)
        if delta:
            shift(geom, geom.resolve(data["node_binding"]["node"]), delta)
            for location in data.get("locations", {}).values():
                if location["frame"] == "scene_world_m" and "position" in location:
                    location["position"] = [a + b for a, b in zip(location["position"], delta)]
        data.setdefault("parameters", {}).update(layout.get("parameters", {}).get(owner, {}))
        data.setdefault("model", {}).update(layout.get("model", {}).get(owner, {}))
        authored[filename] = data
        contract = (source / filename).parent / data["contract_ref"]
        rel = contract.resolve().relative_to(source.resolve())
        save(target / rel, contract.read_bytes())
    data = json.dumps(gltf, ensure_ascii=False, separators=(",", ":")).encode()
    data += b" " * (-len(data) % 4)
    geometry = data + model[20 + size :]
    raw = struct.pack("<4sIIII", b"glTF", 2, len(geometry) + 20, len(data), 0x4E4F534A) + geometry
    save(target / "assembly.glb", raw)
    sha = hashlib.sha256(raw).hexdigest()
    for filename, data in authored.items():
        data["node_binding"]["model_sha256"] = sha
        save(target / filename, data)
    goal = read(source / scene["goal"])
    goal.update(id=sid + "-order", scene_id=sid, description=layout["order"])
    if "dispatch_order" in layout:
        scene["environment"][0]["dispatch_order"] = layout["dispatch_order"]
        goal["all"][0]["stations"] = layout["dispatch_order"]
    count = layout["quantity"]
    if scene.get("sorting_station"):
        cart = read(target / "device/Pallet.json")
        parts = cart["prefab"]["slots"]
        pallets = [f"P{i+1:02}" for i in range(count)]
        items = [
            {
                "material": f"M{i+1:02}_{j+1:02}",
                "category": p["category"],
                "handler": "R1" if p["category"] == "A" else "R2",
                "target": "C4.exit" if p["category"] == "A" else "C3.exit",
            }
            for i in range(count)
            for j, p in enumerate(parts)
        ]
        goal["all"][0]["items"] = items
        goal["all"][1]["ids"] = pallets
        goal["expected"].update(
            material_ids=[v["material"] for v in items],
            material_count=len(items),
            pallet_ids=pallets,
            pallet_count=count,
        )
    else:
        goal["expected"].update(material_ids=[f"M{i+1:02}" for i in range(count)], material_count=count)
        for check in goal["all"]:
            if "items" in check:
                check["items"] = check["items"][:count]
            if check["kind"] == "stored_before_retrieved":
                for row, slot in zip(check["items"], layout["requirements"]["slots"]):
                    row["slot"] = slot
    save(target / "task-spec.json", goal)
    scene.update(id=sid, name=layout["name"], model="assembly.glb", model_sha256=sha)
    save(target / "scene.json", scene)
    devices, sources = load_scene_devices(target, scene, gltf)
    bind_position_targets(scene, devices)
    sources["scene.json"] = compiler.digest(target / "scene.json")
    bundle = {
        "schema_version": "scene-bundle/0.1",
        "id": sid,
        "model_sha256": sha,
        "model_url": f"/workcells/{sid}/assembly.glb",
        "source_hashes": sources,
        "executable": False,
        "devices": list(devices.values()),
        "calls": [],
        "nodes": [
            {"index": i, "name": n.get("name", ""), "children": n.get("children", []), "mesh": n.get("mesh")}
            for i, n in enumerate(gltf["nodes"])
        ],
        "blockers": [{"code": "PROCESS_NOT_CONFIGURED"}],
        "process": {
            "scene_id": sid,
            "language": "ac-declarative/0.4",
            "task": {},
            "body": {"kind": "fail", "id": "unprogrammed", "code": "PROCESS_NOT_CONFIGURED"},
        },
    }
    for key in (
        "initial",
        "environment",
        "connections",
        "coordinate_system",
        "name",
        "sorting_station",
        "drive_groups",
        "runtime_profile",
    ):
        if key in scene:
            bundle[key] = scene[key]
    path = target / ".generated" / "scene.bundle.json"
    save(path, bundle)
    return {
        "sceneId": sid,
        "name": layout["name"],
        "revision": layout["revision"],
        "package": {"id": sid, "bundleHash": compiler.digest(path)},
    }


def main():
    rows = []
    for path in sorted((APPS / "workcells").glob("W[0-9][0-9].json")):
        config = read(path)
        sid = config["id"]
        if sid != path.stem:
            raise ValueError("Workcell ID mismatch")
        folder = PUBLIC / "workcells"
        snapshot = build_kit(config, folder / sid) if config["kind"] == "kit" else build_assembly(config)
        order = {"instruction": config["order"], "requirements": config.get("requirements", {})}
        data = {"snapshot": snapshot, "order": order, "reference": config["reference"]}
        save(folder / (sid + ".json"), data)
        rows.append(
            {
                "id": sid,
                "name": config["name"],
                "sha256": compiler.digest(folder / (sid + ".json")),
                "kind": config["kind"],
                "revision": config["revision"],
                "bundleHash": snapshot.get("package", {}).get("bundleHash"),
            }
        )
    save(PUBLIC / "workcells/index.json", {"entries": rows})
    print("Published", len(rows), "unprogrammed industrial workcells")


if __name__ == "__main__":
    main()
