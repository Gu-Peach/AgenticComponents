"""Freeze only authored devices, geometry and contracts. No task or generated IR here."""

from dataclasses import dataclass
from pathlib import Path
import re
import numpy as np
from scipy.spatial.transform import Rotation
from algorithms.contracts import PUBLIC, HASH, require, read, digest, contained, save
from .geometry import read_glb, StaticModel, SceneGeometry, matrix, xyz
from scene_devices import load_scene_devices
from scene_layout import bind_position_targets

COORD = {"frame": "scene_world_m", "length_unit": "m", "up_axis": "Y"}


@dataclass
class Assembly:
    sid: str
    revision: int
    manifest: dict
    devices: dict
    sources: dict
    model: tuple
    folder: Path | None
    source_hash: str

    @property
    def model_hash(self):
        return self.manifest["model_sha256"]

    def position(self, device):
        return np.array(self.devices[device]["geometry"]["world_position"])

    def point(self, ref):
        actor = ref.split(".")[0]
        d = self.devices.get(actor, {})
        loc = d.get("locations", {}).get(ref)
        if loc and "position" in loc:
            if loc.get("frame") == "scene_world_m":
                return xyz(loc["position"], ref).tolist()
            if loc.get("frame") == "carrier_local_m":
                return self.local_point(actor, loc["position"])
        if actor in self.devices and "." not in ref:
            return self.position(actor).tolist()
        return None

    def local_point(self, actor, position):
        geo = self.devices[actor]["geometry"]
        return (self.position(actor) + Rotation.from_quat(geo["world_rotation"]).apply(position)).tolist()

    def type(self, actor):
        return self.devices[actor]["contract"].get("device_type", "fixture")

    def of_type(self, kind):
        return [k for k in self.devices if self.type(k) == kind]

    def skills(self, key):
        contract = self.devices[key]["contract"]
        return {
            b.get("behavior_id", b.get("id")): b
            for b in contract.get("transport_behaviors", contract.get("definition", {}).get("behaviors", []))
            if b.get("schedulable", True)
        }


def builtin_snapshot(sid):
    entry = next((r for r in read(PUBLIC / "scene" / "index.json")["entries"] if r["id"] == sid), None)
    require(entry, "SCENE", "未发布的场景")
    return {"sceneId": sid, "revision": 1, "package": {"id": sid, "bundleHash": entry["bundleSha256"]}}


def builtin(snapshot):
    package = snapshot["package"]
    sid = package["id"]
    if re.fullmatch("W[0-9]{2}", sid):
        folder = contained(PUBLIC / "workcells", sid)
        expected = digest((folder / ".generated/scene.bundle.json").read_bytes())
    else:
        folder = contained(PUBLIC / "scene", sid)
        expected = builtin_snapshot(sid)["package"]["bundleHash"]
    require(expected == package["bundleHash"], "STALE", "场景版本已更新，请重新加载")
    manifest = read(folder / "scene.json")
    require(
        manifest.get("coordinate_system", COORD) == COORD and manifest["id"] == sid,
        "COORDINATES",
        "场景单位或身份不一致",
    )
    raw = contained(folder, manifest["model"]).read_bytes()
    require(digest(raw) == manifest["model_sha256"], "STALE", "场景 GLB 摘要已变化")
    model = read_glb(raw)
    devices, sources = load_scene_devices(folder, manifest, model[0])
    require(devices, "BINDING", "场景缺少设备契约")
    sources["scene.json"] = digest((folder / "scene.json").read_bytes())
    bind_position_targets(manifest, devices)
    return Assembly(
        snapshot["sceneId"], snapshot["revision"], manifest, devices, sources, model, folder, digest(snapshot)
    )


def catalog():
    folder = PUBLIC / "modles"
    index = {e["specId"]: e for e in read(folder / "index.json")["entries"]}
    for e in read(folder / "scene-models.json")["entries"]:
        spec = e["specId"]
        require(spec not in index, "DEFINITION", "重复发布的设备定义 · " + spec)
        index[spec] = {**e, "modelSha256": e["sha256"]}
    return index


def model_bytes(asset, entry, store):
    key = asset.get("sha256", "")
    require(HASH.fullmatch(key), "GLB", "模型缺少有效摘要")
    if entry:
        require(entry["modelSha256"] == key, "STALE", "型号与 GLB 来源不匹配")
        path = contained(PUBLIC, entry["modelUrl"].lstrip("/"))
    else:
        path = store / (key + ".glb")
    require(path.is_file(), "GLB", "模型尚未上传 · " + key[:12])
    raw = path.read_bytes()
    require(digest(raw) == key, "STALE", "模型内容摘要不匹配")
    return read_glb(raw)


def params_for(contract, overrides, owner):
    specs = contract["params_schema"]
    require(set(overrides) <= specs.keys(), "PARAMETER", owner + " 存在未声明参数")
    params = {**{key: s["default"] for key, s in specs.items() if "default" in s}, **overrides}
    for key, spec in specs.items():
        value = params.get(key)
        ok = value is not None or not spec.get("required")
        if value is not None:
            kind = spec["type"]
            if kind in {"integer", "number"}:
                ok = (
                    type(value) in (int, float)
                    and np.isfinite(value)
                    and (kind != "integer" or type(value) is int)
                    and spec.get("min", -np.inf) <= value <= spec.get("max", np.inf)
                )
            elif kind == "boolean":
                ok = type(value) is bool
            elif kind == "enum":
                ok = value in spec.get("options", [])
            elif kind == "string":
                ok = isinstance(value, str)
        require(ok, "PARAMETER", f"{owner} 请填写有效的 {key}", device=owner, field=key)
    return params


def composed(snapshot, store, folder):
    index = catalog()
    previews = {d["modelSha256"]: d for d in index.values()}
    defs = {d["specId"]: d for d in snapshot["definitions"]}
    require(len(defs) == len(snapshot["definitions"]), "DEFINITION", "重复设备定义")
    scene = StaticModel()
    sources, devices, raws = {}, {}, {}
    instances = snapshot["instances"]
    require(0 < len(instances) <= 256, "BINDING", "请放置设备，单个组合现场最多 256 个实例")
    for item in instances:
        owner = item["instanceId"]
        require(owner and owner not in devices and len(owner) <= 160, "BINDING", "实例编号为空或重复")
        spec = item["specId"]
        definition = defs.get(spec)
        require(
            definition and definition["revision"] == item["specRevision"],
            "BINDING",
            owner + " · 型号版本不存在",
            device=owner,
        )
        asset = definition["asset"]
        entry = index.get(spec)
        if spec.startswith("model."):
            require(entry, "STALE", owner + " · 型号已下架，请重新选择设备", device=owner)
        if entry:
            file = contained(PUBLIC, entry["schemaUrl"].lstrip("/"))
            contract = read(file)
            require(
                digest(file.read_bytes()) == entry["schemaSha256"]
                and asset.get("schemaSha256", entry["schemaSha256"]) == entry["schemaSha256"]
                and entry["revision"] == item["specRevision"] == contract["version"]
                and contract["device_spec_id"] == spec
                and asset.get("sha256") == entry["modelSha256"]
                and contract["asset"].get("sha256", entry["modelSha256"]) == entry["modelSha256"],
                "STALE",
                owner + " · 设备契约版本变化",
            )
            require(
                definition["deviceType"] == contract["device_type"], "BINDING", owner + " · 设备类型不匹配"
            )
            if "reference" in entry:
                require(
                    definition.get("spatialInterfaces", contract["interfaces"]) == contract["interfaces"],
                    "STALE", owner + " · 设备接口与发布版本不一致", device=owner,
                )
            expected = matrix(contract.get("asset", {}).get("import_transform", {}), owner)
            require(
                np.allclose(expected, matrix(asset.get("importTransform", {}), owner)),
                "BINDING",
                owner + " · 导入变换偏离标定",
            )
            params = params_for(contract, item.get("paramOverrides", {}), owner)
        else:
            # Measure uploaded GLBs, but never promote a template into an executable contract.
            expected = matrix(asset.get("importTransform", {}), owner)
            view = previews.get(asset.get("sha256"))
            contract = {
                "device_type": definition["deviceType"],
                "display_name": view["name"] if view else definition["deviceType"],
                "interfaces": definition.get("spatialInterfaces", []),
                "simulation_blocker": "NO_REGISTERED_SIGNATURE",
            }
            if view:
                entry = view
            params = item.get("paramOverrides", {})
        pose = matrix(item["transform"], owner) @ expected
        require(
            np.allclose(np.linalg.norm(pose[:3, :3], axis=0), 1),
            "SCALE",
            owner + " · 物理仿真要求单位缩放",
            device=owner,
        )
        require(
            asset.get("assetId") and item.get("visible", True),
            "BINDING",
            owner + " · 资源未绑定或实例被隐藏",
            device=owner,
        )
        if spec not in raws:
            raws[spec] = model_bytes(asset, entry, store)
        binding = scene.add(owner, raws[spec], pose, spec)
        locations = {}
        # Fixed frames are authored against the independent GLB, never the source scene.
        for port in contract.get("interfaces", []):
            frame = port.get("local_frame")
            if frame:
                name = port["interface_id"]
                locations[owner + "." + name] = {
                    "position": (pose @ np.array([*frame["position"], 1]))[:3].tolist(),
                    "interface_id": name,
                    "frame": "scene_world_m",
                }
        if contract["device_type"] == "conveyor" and not contract.get("simulation_blocker"):
            for suffix, port in [("entry", "end_negative_x"), ("exit", "end_positive_x")]:
                locations[owner + "." + suffix] = locations[owner + "." + port]
            if contract["contract_version"] == "1.3":
                bodies = contract["type_specific_contract"]["physics"]["bodies"]
                support = next(b for b in bodies if b["role"] == "conveying_support")
                x, _, z = support["local_pose"]["position"]
                locations[owner + ".center"] = {
                    "position": (pose @ np.array([x, params["surface_height_m"], z, 1]))[:3].tolist(),
                    "frame": "scene_world_m",
                }
        locations.update(
            {
                k: v
                for k, v in snapshot.get("locations", {}).items()
                if k.startswith(owner + ".") and k not in locations
            }
        )
        devices[owner] = {
            "instance_id": owner,
            "parameters": params,
            "contract": contract,
            "node_binding": binding,
            "locations": locations,
            "asset_kind": "instance",
            "source_sha256": asset["sha256"],
        }
        sources[owner] = digest(
            {
                "model": asset["sha256"],
                "contract": contract,
                "overrides": item.get("paramOverrides", {}),
                "transform": item["transform"],
            }
        )
    raw = scene.pack()
    model = read_glb(raw)
    geom = SceneGeometry(model[0])
    for item in devices.values():
        binding = item["node_binding"]
        item["geometry"] = geom.geometry(binding["node_indices"][0])
    manifest = {
        "id": snapshot["sceneId"],
        "name": snapshot.get("name", "组合现场"),
        "coordinate_system": COORD,
        "model": "assembly.glb",
        "model_sha256": digest(raw),
        "connections": snapshot.get("connections", []),
        "initial": snapshot.get("initial", {}),
        "environment": snapshot.get("environment", []),
        "slots": snapshot.get("slots", []),
        "drive_groups": snapshot.get("drive_groups", {}),
    }
    if folder:
        save(folder / "assembly.glb", raw)
        save(folder / "scene.json", manifest)
    return Assembly(
        snapshot["sceneId"], snapshot["revision"], manifest, devices, sources, model, None, digest(snapshot)
    )


def assemble(snapshot, store, folder=None):
    sid = snapshot["sceneId"]
    require(
        isinstance(sid, str) and 0 < len(sid) <= 160 and type(snapshot["revision"]) is int,
        "IDENTITY",
        "场景标识或修订无效",
    )
    require(
        snapshot.get("coordinate_system", COORD) == COORD, "COORDINATES", "场景必须为米制、Y 轴向上的世界坐标"
    )
    if "package" in snapshot:
        require(
            not snapshot.get("instances"), "MIXED", "当前整场包与额外独立模型没有共同物理装配，请分开规划"
        )
        scene = builtin(snapshot)
    else:
        scene = composed(snapshot, store, folder)
    for key, d in scene.devices.items():
        require(
            d["node_binding"]["status"] == "bound" and d.get("geometry"),
            "BINDING",
            key + " 缺少模型节点或世界系标定",
            device=key,
        )
    return scene
