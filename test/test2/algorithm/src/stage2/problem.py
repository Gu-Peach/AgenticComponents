"""将已核验的工步归档投影成几何问题。生成侧只保留设备标定、允许的物理事实与实际选定的操作。"""

from collections import defaultdict
from copy import deepcopy
from hashlib import sha256
from math import dist

import numpy as np
from scipy.spatial.transform import Rotation

from artifact_io import fingerprint
from dataset_versions import frozen_dataset
from entity_labels import dataset_labels
from project_paths import SOURCE
from stage1.prepare_scene import read_json
from stage1.process_steps import neutral_sag
from stage1.sag.mesh_geometry import MeshGeometry


def file_sha(path):
    with path.open("rb") as f:
        return sha256(f.read()).hexdigest()


def axis(belt):
    direction = np.subtract(belt["exit"], belt["entry"])
    length = np.linalg.norm(direction)
    if length <= 1e-8:
        raise ValueError("输送面两端重合")
    return direction / length


def center(box):
    return (np.asarray(box["min"]) + box["max"]) / 2


def world_offset(device, local):
    return Rotation.from_quat(device["geometry"]["world_rotation"]).apply(local)


def footprint(device):
    """初始世界系外廓相对物体原点的八角，后续运动施加增量旋转。"""
    from itertools import product

    bounds = device["geometry"]["bounds"]
    return np.array(list(product(*zip(bounds["min"], bounds["max"])))) - device["geometry"]["world_position"]


def rotated_support(geom, indices, body, quaternion):
    """按目标姿态旋转相对初始包围盒中心的原网格，求新底面及实际外廓。"""
    from stage1.capture_views import accessor

    geo = geom.load()
    points = []
    for i in indices:
        node = geo.nodes[i]
        if "mesh" not in node:
            continue
        matrix = np.asarray(geo.world(i)).reshape(4, 4).T
        for primitive in geo.gltf["meshes"][node["mesh"]]["primitives"]:
            if primitive.get("mode", 4) != 4:
                continue
            raw = accessor(geo.gltf, geom.binary, primitive["attributes"]["POSITION"])
            points.append(raw @ matrix[:3, :3].T + matrix[:3, 3])
    if not points:
        raise ValueError("姿态变换后的承载面缺少网格顶点")
    rotated = Rotation.from_quat(quaternion).apply(np.vstack(points) - center(body))
    return {"origin_above_surface_m": float(-rotated[:, 1].min()), "size_m": np.ptp(rotated, axis=0).tolist()}


def material_id(t):
    return t["subject"].partition("#")[0]


def operation_rows(plan, execution):
    """把模板和批次相联，保留一次性整垛、同槽循环及跨批出库的真实作用域。"""
    selected = defaultdict(list)
    for run in execution["runs"]:
        prefix = f"b{run['cycle']}_" if len(plan["cycles"]) > 1 else ""
        for name in run["steps"]:
            sid = prefix + name
            sid = plan.get("shared_intakes", {}).get(sid, sid)
            selected[sid].append(run["batch"])
    for step in plan["steps"]:
        sid = step["id"]
        for raw in step["transitions"]:
            t = {
                k: deepcopy(v)
                for k, v in raw.items()
                if k
                in (
                    "id",
                    "actor",
                    "partner",
                    "op",
                    "behavior_id",
                    "subject",
                    "units",
                    "from_loc",
                    "to_loc",
                    "carrier",
                    "requires",
                    "effects",
                    "consume",
                    "row",
                    "columns",
                    "grips",
                    "grip_size",
                    "axes",
                    "navigation",
                    "angle_deg",
                    "tool_role",
                    "grasp_regions",
                    "positioning_only",
                    "rack_pickup",
                    "process_kinds",
                )
            }
            t["step"] = sid
            t["after"] = step["after"]
            t["repeat"] = step["repeat"]
            batches = list(dict.fromkeys(selected[sid]))
            t["batches"] = batches[:1] if step["repeat"] == "once_per_order" else batches
            t["support_corridor"] = raw.get("evidence") == "support_corridor"
            t["alignment"] = next((f[2] for f in t["effects"] if f[0] == "aligned"), None)
            yield t


def bind_devices(source, graph, labels):
    """发布包仅用作关节链、接口、几何与初始物料的数据库。排除生成程序和运行时展开实例。"""
    manifest = read_json(source / "scene.json")
    bundle = read_json(source / ".generated/scene.bundle.json")
    model = source / manifest["model"]
    if file_sha(model) != graph["model_sha256"] or bundle["model_sha256"] != graph["model_sha256"]:
        raise ValueError("GLB、冻结布局与设备绑定的版本不同")
    for name, digest in graph["geometry_sources"].items():
        if file_sha(source / name) != digest or bundle["source_hashes"].get(name) != digest:
            raise ValueError(f"设备或契约已变更 {name}")
    devices = {}
    for raw in bundle["devices"]:
        ident = raw["instance_id"]
        if ident not in labels.entities:
            continue
        key = labels.ref(ident)
        d = {k: raw[k] for k in ("geometry", "contract", "parameters", "node_binding")}
        d["kind"] = graph["devices"][key]["device_type"]
        d["locations"] = {labels.ref(k): v for k, v in raw["locations"].items()}
        for v in d["locations"].values():
            if "support_device" in v:
                v["support_device"] = labels.ref(v["support_device"])
        if key in graph["carriers"]:
            d["slots"] = {item["id"]: item for item in raw["prefab"]["slots"]}
        devices[key] = d
    if set(devices) != set(graph["devices"]):
        raise ValueError("缺少静态设备标定")
    # 仅导出公共导航障碍和可行域，禁止获取环境里的工步终点、加工配方和料箱分配。
    nav = next(
        (
            {k: v["nav"][k] for k in ("regions", "obstacles", "grid")}
            for v in manifest.get("environment", [])
            if "nav" in v
        ),
        None,
    )
    return devices, nav


def load_problem(root, sid, variant="deterministic"):
    folder = root / sid / variant / "stage1"
    plan = read_json(folder / "steps.json")
    status = read_json(folder / "status.json")
    if (
        not plan.get("order_complete")
        or status.get("status") != "produced"
        or fingerprint(plan) != status["steps_sha256"]
    ):
        raise ValueError(f"{sid} 上游整单或指纹未通过核验")
    execution = read_json(folder / "execution.json")
    graph = read_json(root / sid / "sag.json")
    if variant == "vague":
        graph = neutral_sag(graph)
    if plan["sag_sha256"] != graph["sha256"] or plan["scene_id"] != sid:
        raise ValueError("选定工步与场景图不匹配")
    ds = frozen_dataset(root, sid)
    labels = dataset_labels(ds)
    source = SOURCE.parent / sid
    devices, nav = bind_devices(source, graph, labels)
    selected = list(operation_rows(plan, execution))
    used = set()
    for t in selected:
        if t["id"] in used or t["actor"] not in devices:
            raise ValueError(f"不唯一的转移或未知执行者 {t['id']}")
        used.add(t["id"])
        if t["behavior_id"] not in graph["devices"][t["actor"]]["behaviors"]:
            raise ValueError(f"设备未发布行为 {t['behavior_id']}")
    geom = MeshGeometry(source, graph["model_sha256"])
    data = {
        "scene_id": sid,
        "variant": variant,
        "schema": "process-geometry/1",
        "input_hashes": {
            "steps": fingerprint(plan),
            "execution": fingerprint(execution),
            "model": graph["model_sha256"],
            "id_map": file_sha(ds / "id-map.json"),
            "calibration": fingerprint(graph["geometry_sources"]),
        },
        "belts": graph["belts"],
        "groups": graph["drive_groups"],
        "materials": graph["materials"],
        "locations": graph["locations"],
        "carriers": graph["carriers"],
        "operations": selected,
        "cycles": plan["cycles"],
        "batches": plan["batches"],
        "parallel": plan["parallel_groups"],
        "execution": execution,
        "initial": graph["initial"],
        "devices": devices,
        "nav": nav,
        "bindings": {},
    }
    for key, d in devices.items():
        d["spec"] = d["contract"].pop("type_specific_contract")
        for member in d["spec"].get("assembly", {}).get("members", []):
            if "material" in member:
                member["material"] = labels.ref(member["material"])
            if "other_material" in member.get("match", {}):
                match = member["match"]
                match["other_material"] = labels.ref(match["other_material"])
        d["interfaces"] = d["contract"].get("interfaces", [])
        d.pop("contract")
        d.update(
            {
                k: v
                for k, v in graph["devices"][key].items()
                if k
                in (
                    "mounted_on",
                    "rack_capacity",
                    "axis",
                    "transfer_kind",
                    "indexing",
                    "cycle",
                    "support",
                    "equipped_process",
                )
            }
        )
        sim = d["spec"].get("simulation", {})
        spindle = d["spec"].get("spindle", {})
        if spindle.get("outward_local") and spindle.get("node"):
            geo = geom.load()
            transform = np.asarray(geo.world(geo.resolve(spindle["node"]))).reshape(4, 4).T
            normal = transform[:3, :3] @ spindle["outward_local"]
            d["spindle_axis"] = (normal / np.linalg.norm(normal)).tolist()
        if d["kind"] == "agv":
            cfg = d["spec"].get("navigation", {})
            if cfg.get("regions") and isinstance(cfg["regions"][0], str):

                def rectangles(nodes):
                    return [[b["min"][0], b["min"][2], b["max"][0], b["max"][2]] for b in geom.boxes(nodes)]

                data["nav"] = {
                    "regions": rectangles(cfg["regions"]),
                    "obstacles": rectangles(cfg["obstacles"]),
                    "grid": d["parameters"]["grid_m"],
                }
        if sim.get("blade_mesh"):
            geo = geom.load()
            blade = geo.resolve(sim["blade_mesh"])
            d["blade"] = geo.bounds([blade])
        if d.get("mounted_on") and sim.get("platform_meshes"):
            geo = geom.load()
            indices = set(d["node_binding"]["owned_mesh_indices"]) - set(sim["platform_meshes"])
            d["mast"] = [geo.bounds([i]) for i in sorted(indices) if geo.nodes[i].get("mesh") is not None]
        if d["kind"] == "machine_tool" and d["spec"].get("cutting"):
            from .solvers.linear_axes import contours

            data["contours"] = contours(geom, data, graph)
    # 自由停位只能保留所在带段及绑定关系，删除原始数值、邻接评分和由该点派生的探针。
    for t in selected:
        point = t["to_loc"]
        loc = data["locations"][point]
        owner = loc.get("declared_owner", loc["owner"])
        raw = devices[owner]["locations"].get(point, {})
        ref = raw.get("reference")
        if t["op"] == "unload_slot" and raw.get("material_pose", {}).get("orientation_quaternion"):
            # 端部标定可能要求改变工件支承面。各实物几何、原点和目标朝向单独配对。
            quat = raw["material_pose"]["orientation_quaternion"]
            targets = t["oriented_support"] = {}
            for slot in devices[t["carrier"]]["slots"].values():
                if "source_world" in slot:
                    targets[slot["id"]] = rotated_support(
                        geom, slot["source_mesh_indices"], slot["source_world"]["bounds"], quat
                    )
        if t["op"] == "dock" and (
            loc["origin"] == "belt_surface" or ref in ("carrier_origin", "sledge_origin")
        ):
            loc.pop("position", None)
            loc.pop("assembly_probe", None)
            raw.pop("position", None)
            data["bindings"][point] = {
                "type": "line",
                "support": loc["owner"],
                "payload": material_id(t),
                "controller": owner,
            }
        if t["op"] == "handoff":
            pose = raw.get("material_pose", {})
            if not pose.get("orientation_quaternion"):
                raise ValueError("双臂交接缺少工件姿态约束")
            loc.pop("position", None)
            raw.pop("position", None)
            data["bindings"][point] = {
                "type": "handoff",
                "payload": material_id(t),
                "orientation": pose["orientation_quaternion"],
                "controller": owner,
            }
    # 只有控制端名称的交付点可能实际位于同一驱动组的下游带面。
    for loc in data["locations"].values():
        loc.pop("assembly_probe", None)
    for d in devices.values():
        for location in d["locations"].values():
            for label in ("source_marker", "status", "reach_rank", "reach_cost"):
                location.pop(label, None)
    data["reviews"] = resolve_support(data)
    return data


def resolve_support(data):
    """保留订单的出口含义，并将联动输送接缝恢复到实际带面，避免先走到全线终点再回跳。"""
    locations = data["locations"]
    belts = data["belts"]
    reviews = []
    for key, loc in locations.items():
        owner = loc["owner"]
        if owner not in belts or loc["role"] != "exit":
            continue
        belt = belts[owner]
        delta = np.asarray(loc["position"]) - belt["exit"]
        if delta @ axis(belt) < 1e-6:
            continue
        candidates = next(
            (group["members"] for group in data["groups"].values() if owner in group["members"]), []
        )
        declared = data["devices"][owner]["locations"].get(key, {}).get("support_device")
        if declared:
            candidates = [declared]
        for cand in candidates:
            if cand == owner or cand not in belts:
                continue
            surface = belts[cand]
            line = axis(surface)
            distance = np.subtract(loc["position"], surface["entry"])
            s = distance @ line
            if (
                0 <= s <= dist(surface["entry"], surface["exit"])
                and np.linalg.norm(distance - line * s) <= surface["width"] / 2
            ):
                loc["support"] = cand
                reviews.append(
                    {
                        "point": key,
                        "controller": owner,
                        "actual_support": cand,
                        "surface_exit": belt["exit"],
                        "delivery_position": loc["position"],
                    }
                )
                break
    return reviews


def configure(base, change=None):
    """每个扰动相对于原始几何独立施加。求解、图示和回放消费同一差分。"""
    obj = deepcopy(base)
    obj["change"] = change
    if not change:
        return obj
    key, prop, value = change["target"], change["parameter"], change["value"]
    d = obj["devices"].get(key)
    if prop == "base_world_x_delta_m":
        d["geometry"]["world_position"][0] += value
        for ref, loc in d["locations"].items():
            if loc.get("reference") == "robot_rest_pose" or ref == key + ".home":
                loc["position"][0] += value
                if ref in obj["locations"]:
                    obj["locations"][ref]["position"][0] += value
        for field in ("min", "max"):
            d["geometry"]["bounds"][field][0] += value
    elif prop == "body_height_m":
        box = d["geometry"]["bounds"]
        box["max"][1] = box["min"][1] + value
        box["size"][1] = value
        d["parameters"]["height_m"] = value
    elif prop == "stroke_upper_limit_m":
        d["axis"]["limits_m"][1] = value
        for field in ("simulation", "rail_motion"):
            if "limits_m" in d["spec"].get(field, {}):
                d["spec"][field]["limits_m"][1] = value
    elif prop == "handoff_world_y_yaw_center_delta_deg":
        variable = obj["bindings"][key]
        variable["yaw_deg"] = value
        variable["half_width_deg"] = change["half_width_deg"]
    elif prop == "passage_width_m":
        gate = change["gate"]
        lo, hi = gate["bounds_m"]
        start, end = gate["center_m"] - value / 2, gate["center_m"] + value / 2
        if not lo < start < end < hi:
            raise ValueError("限宽挡块超出通道")
        if gate["span_axis"] == "x":
            a, b = gate["slab_z_m"]
            blocks = [[lo, a, start, b], [end, a, hi, b]]
        else:
            a, b = gate["slab_x_m"]
            blocks = [[a, lo, b, start], [a, end, b, hi]]
        obj["nav"]["obstacles"].extend(blocks)
        obj["change"] = {**change, "blocks": blocks}
    else:
        raise ValueError(f"未知变体 {prop}")
    return obj
