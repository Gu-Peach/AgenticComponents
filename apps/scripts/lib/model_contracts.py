"""Index independently authored DeviceSpecs without rewriting any model contract."""

import argparse
import json
import math
import re
import struct

from device_library import LIBRARY, PUBLIC, confined, digest, read_json, validate_contract, write_snapshot


def validate_ports(ports):
    ids = set()
    for port in ports:
        key = port["interface_id"]
        if not key or key in ids or not port["name"]:
            raise ValueError(f"Invalid or duplicate interface {key}")
        ids.add(key)
        snap = port["capabilities"]["snap"]
        frame = port.get("local_frame")
        if (not snap["role"] or not snap["accepts"] or not frame
                or "local_frame_rule" in port or "local_frame_pending" in port):
            raise ValueError(f"Missing fixed snap frame for {key}")
        for field in ("position", "forward", "up"):
            v = frame[field]
            if len(v) != 3 or not all(type(x) in (int, float) and math.isfinite(x) for x in v):
                raise ValueError(f"Invalid {key}.{field}")
            if field != "position" and abs(math.hypot(*v) - 1) > 1e-5:
                raise ValueError(f"Non-unit axis for {key}")
        if abs(sum(x*y for x, y in zip(frame["forward"], frame["up"]))) > 1e-5:
            raise ValueError(f"Non-orthogonal frame for {key}")
        if key == "mount_base" and (snap["role"] != key or math.hypot(*frame["position"]) > 1e-5):
            raise ValueError("Model mount must be at the bottom-center origin")
    if "mount_base" not in ids:
        raise ValueError("Missing mount_base")


def index_model(folder, entry):
    kind, slug = entry["deviceType"], entry["id"]
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        raise ValueError("Invalid model ID")
    spec_id = f"model.{kind}.{slug}"
    path = confined(folder, f"contracts/{slug}.json")
    spec = read_json(path)
    asset = spec["asset"]
    if (spec["schema_type"] != "DeviceSpec" or spec["schema_id"] != spec_id
            or spec["device_spec_id"] != spec_id or spec["device_type"] != kind
            or spec["display_name"] != entry["name"] or not spec["version"]
            or not spec["description"] or not spec["runtime_execution_contract"]["signal_management"]):
        raise ValueError("Invalid DeviceSpec identity or missing runtime metadata")
    validate_contract(spec)
    validate_ports(spec["interfaces"])
    model = confined(folder, slug + ".glb")
    raw = model.read_bytes()
    if (entry["modelUrl"] != f"/modles/{kind}/{slug}.glb" or asset["model_format"] != "glb"
            or asset["model_key"] != f"../{slug}.glb" or asset["sha256"] != entry["sha256"]
            or digest(raw) != entry["sha256"]):
        raise ValueError("GLB path or digest does not match contract and index")
    magic, version, length, size, tag = struct.unpack_from("<4sIII4s", raw)
    if (magic, version, length, tag) != (b"glTF", 2, len(raw), b"JSON"):
        raise ValueError("Invalid GLB")
    doc = json.loads(raw[20:20 + size])
    nodes = doc["nodes"]
    model_data = spec["type_specific_contract"]
    geo = model_data["model_geometry"]
    if (asset["root_node_name"] != slug or asset["root_node_index"] != 0
            or doc["scenes"][doc.get("scene", 0)]["nodes"] != [0] or nodes[0]["name"] != slug
            or geo["size_m"] != entry["sizeM"] or geo["node_count"] != len(nodes)
            or geo["mesh_count"] != len(doc["meshes"])):
        raise ValueError("Root node or geometry metadata mismatch")
    bindings = {}
    for binding in model_data["node_bindings"]:
        role, index = binding["role"], binding["gltf_node_index"]
        if (not role or role in bindings or type(index) is not int or not 0 <= index < len(nodes)
                or nodes[index].get("name") != binding["gltf_node_name"]):
            raise ValueError(f"Invalid node binding: {role}")
        bindings[role] = index
    if bindings.get("device_root") != 0:
        raise ValueError("Unbound device root")
    if kind == "workpiece":
        grasp = model_data["grasping"]
        frames = grasp["frames"]
        if grasp["preferred_grasp"] not in frames:
            raise ValueError("Unknown preferred grasp")
        ports = {p["interface_id"]: p for p in spec["interfaces"]}
        for key, frame in frames.items():
            if ports[key]["local_frame"]["position"] != frame["position_m"]:
                raise ValueError(f"Grasp does not match snap frame: {key}")
    return dict(specId=spec_id, revision=spec["version"],
                schemaUrl=f"/modles/{kind}/contracts/{slug}.json", schemaSha256=digest(path.read_bytes()))


def publish(root=PUBLIC / "modles", check=False):
    path = root / "scene-models.json"
    catalog = read_json(path)
    kinds = read_json(LIBRARY / "catalog.json")["devices"]
    seen = set()
    for entry in catalog["entries"]:
        kind, slug = entry["deviceType"], entry["id"]
        if kind not in kinds or (kind, slug) in seen:
            raise ValueError(f"Unknown type or duplicate model: {kind}/{slug}")
        seen.add((kind, slug))
        try:
            fields = index_model(confined(root, kind), entry)
        except (KeyError, TypeError, ValueError, OSError) as error:
            raise ValueError(f"{kind}/{slug}: {error}") from error
        if check and any(entry.get(k) != v for k, v in fields.items()):
            raise ValueError(f"{kind}/{slug}: stale contract index")
        entry.update(fields)
    for pattern in ("*.glb", "contracts/*.json"):
        actual = {(kind, f.stem) for kind in kinds for f in (root / kind).glob(pattern)}
        if actual != seen:
            raise ValueError(f"Unpaired models or contracts: {sorted(actual ^ seen)}")
    if not check:
        write_snapshot(path, (json.dumps(catalog, ensure_ascii=False, indent=2) + "\n").encode())
    return len(seen)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify without updating the index")
    print(f"Verified {publish(check=parser.parse_args().check)} independent model contracts")
