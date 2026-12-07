"""Resolve route-specific point requests against published metric geometry (S02–S18)."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation
from capture_views import accessor
from prepare_scene import SceneGeometry, read_json, read_model
from stage1 import fingerprint, validate
from project_paths import DATASET, SOURCE, RESULTS


SYSTEM = """根据订单和已选路线推导每段的工艺点需求。你可以选择已有具名点、抓取/加工接口、槽位组，以及目录里的几何派生点。返回纯 JSON：
{"segments":[{"route":"原路线ID","uses":[{"purpose":"载荷、使用者、用途及约束","refs":["目录中的精确键"]}],"unresolved":["仍缺的位姿、路线冲突或几何约束"]}]}。
每个原路线 ID 恰好一段。按生产顺序为每段选择实际需要的来源、途中交接、支承、停靠和目的点。有料盘要选择本工段对应类别的全部槽位组，group@点表示按该停位把该组变换到世界系，静止料箱用 @initial；没有已知托盘位姿时用局部组。交接点要考虑双方，使用工件接口、机床、工具和分度位时引用适用的目录键。相同模板用于多个订单件。覆盖订单明确列出的工位和终点。
只返回目录中存在的键；目标用途、支承或姿态不相容时写入 unresolved。无已标定点的纯输送可以只说明缺口，不得用设备原点代替抓取点。自由运动、避障或协同可达性仍需求解时说明。不要输出坐标、代码或新的设备路线。"""


def cutting_contours(env, source, manifest, devices, points, groups):
    """Nominal laser-tip coordinates on the registered bed, with the sheet in its rest orientation."""
    gltf, binary = read_model(source / manifest["model"], manifest["model_sha256"])
    geo = SceneGeometry(gltf)
    cut = env["gauges"]["cut"]
    parts = {b["category"] for b in env["bins"]}
    sheet_template, = [k for k, d in devices.items()
                       if d["contract"]["device_type"] == "workpiece" and k not in parts]
    bounds = devices[sheet_template]["geometry"]["bounds"]
    sheet_base = (np.array(bounds["min"]) + bounds["max"]) / 2
    sheet_base[1] = bounds["min"][1]
    motion = devices[env["laser"]]["contract"]["type_specific_contract"]["cutting"]
    for bin_spec in env["bins"]:
        part = bin_spec["category"]
        d = devices[part]
        top = d["geometry"]["bounds"]["max"][1]
        corners = []
        for idx in d["node_binding"]["owned_mesh_indices"]:
            world = np.array(geo.world(idx)).reshape(4, 4).T
            for prim in gltf["meshes"][geo.nodes[idx]["mesh"]]["primitives"]:
                vertices = accessor(gltf, binary, prim["attributes"]["POSITION"])
                xyz = vertices @ world[:3,:3].T + world[:3,3]
                for v in xyz[np.abs(xyz[:,1] - top) < 1e-4]:
                    if all(np.linalg.norm(v - other) >= 1e-4 for other in corners):
                        corners.append(v)
        if len(corners) != 4:
            raise ValueError(f"Expected four distinct top corners for {part}")
        center = np.mean(corners, axis=0)
        corners.sort(key=lambda p: np.arctan2(p[2]-center[2], p[0]-center[0]))
        group = f"{part}:cut_contour@{cut}"
        for i, corner in enumerate(corners):
            ref = f"{part}.corner{i+1}@{cut}"
            pos = points[cut]["position_m"] + (corner - sheet_base) + [0, motion["stand_off_m"], 0]
            points[ref] = {"owner": part, "frame": "scene_world_m", "source": f"{part}/owned_mesh_indices",
                           "anchor": cut, "method": "upper_face_contour", "position_m": pos.tolist(),
                           "reference": "laser_tip", "stand_off_m": motion["stand_off_m"]}
            groups[group].append(ref)
        groups[group].append(groups[group][0])  # Return to the first corner to close the cut.


def geometry_catalog(scene, source):
    manifest = read_json(source / "scene.json")
    bundle = read_json(source / ".generated/scene.bundle.json")
    model_hash = hashlib.sha256((source / manifest["model"]).read_bytes()).hexdigest()
    if not (scene["scene_id"] == manifest["id"] == bundle["id"] and
            model_hash == scene["model_sha256"] == manifest["model_sha256"] == bundle["model_sha256"]):
        raise ValueError("Source scene or model differs from dataset")
    for path, h in bundle["source_hashes"].items():
        if hashlib.sha256((source / path).read_bytes()).hexdigest() != h:
            raise ValueError(f"Stale compiled geometry: {path}")
    devices = {d["instance_id"]: d for d in bundle["devices"] if d["instance_id"] in scene["instances"]}
    points, groups = {}, defaultdict(list)
    for name, d in devices.items():
        for ref, loc in d["locations"].items():
            meta = {k: v for k, v in loc.items() if k not in ("position", "status")}
            points[ref] = {**meta, "position_m": loc["position"], "source": f"{name}/locations/{ref}",
                           "method": "registered", "calibration": loc.get("status", "declared")}
        contract = d["contract"]
        for port in contract.get("interfaces", []):
            key, frame = port["interface_id"], port.get("local_frame")
            if frame and key not in ("mount_base", "carriage_mount") and "position" in frame:
                points[f"{name}/interface/{key}"] = {
                    "owner": name, "frame": "interface_local_to_owner_m", "position_m": frame["position"],
                    "forward": frame["forward"], "up": frame["up"], "method": "local_interface",
                    "source": f"{name}/contract/interfaces/{key}"}
        types = contract["type_specific_contract"]
        for kind in ("grasping", "process_points"):
            spec = types.get(kind, {})
            for key, frame in spec.get("frames", {}).items():
                if spec.get("frame_source") == "material_local_m" and "position_m" in frame:
                    points[f"{name}/{kind}/{key}"] = {
                        **frame, "owner": name, "frame": "material_local_m", "method": "material_frame",
                        "source": f"{name}/contract/type_specific_contract/{kind}/frames/{key}"}
        # Indexed workpoints refer to the moving fixture, relative to its home angle.
        policy = types.get("indexing_policy", {})
        for ref, loc in d["locations"].items():
            if loc.get("reference") != "fixture_top_center_at_home" or "stations_deg" not in policy:
                continue
            origin = np.array(d["geometry"]["world_position"])
            delta = np.array(loc["position"]) - origin
            axis = np.array(types["simulation"]["axis_world"], dtype=float)
            axis /= np.linalg.norm(axis)
            for angle in policy["stations_deg"]:
                q = Rotation.from_rotvec(axis * np.deg2rad(angle - policy["home_deg"]))
                points[f"{ref}@{angle}deg"] = {"owner": name, "frame": "scene_world_m",
                    "position_m": (origin + q.apply(delta)).tolist(), "reference": "fixture_top_center",
                    "angle_deg": angle, "method": "indexed_fixture", "source": ref}
    # Convert local slot references only when a carrier origin can be identified.
    stops = {key: p["position_m"] for key, p in points.items()
             if p.get("reference") == "carrier_origin" and p.get("support_device") and p["frame"] == "scene_world_m"}
    for slot in scene["slots"]:
        name = slot["carrier"]
        key = name + "." + slot["slot_id"]
        local = points[key]
        if local["frame"] != "carrier_local_m":
            raise ValueError(f"Expected a carrier-local slot: {key}")
        tag = name + ":" + slot["category"]
        groups[tag].append(key)
        centers = dict(stops)
        if any(e["kind"] == "stationary_loaded_bin" for e in scene["environment"]):
            centers["initial"] = devices[name]["geometry"]["world_position"]
        rot = Rotation.from_quat(devices[name]["geometry"]["world_rotation"])
        for at, center in centers.items():
            ref = f"{key}@{at}"
            points[ref] = {**local, "frame": "scene_world_m", "position_m":
                (np.asarray(center) + rot.apply(local["position_m"])).tolist(), "method": "carrier_at_stop",
                "reference": local.get("reference", "slot_anchor"), "source": key, "anchor": at}
            groups[f"{tag}@{at}"].append(ref)
    # A two-ended handoff registers the midpoint and the material orientation.
    for ref, point in list(points.items()):
        pose = point.get("material_pose", {})
        if pose.get("reference") != "grasp_frame_midpoint":
            continue
        for name in devices:
            pair = [k for k, p in points.items() if k.startswith(name + "/grasping/")
                    and p["method"] == "material_frame"]
            if len(pair) != 2:
                continue
            coords = np.array([points[k]["position_m"] for k in pair])
            offsets = Rotation.from_quat(pose["orientation_quaternion"]).apply(coords - coords.mean(axis=0))
            for key, offset in zip(pair, offsets):
                points[f"{key}@{ref}"] = {"owner": name, "frame": "scene_world_m", "source": key,
                    "anchor": ref, "method": "oriented_grasp_pair", "position_m":
                    (point["position_m"] + offset).tolist(), "reference": "material_grasp_anchor"}
    for env in manifest["environment"]:
        if env["kind"] == "sheet_cutting":
            cutting_contours(env, source, manifest, devices, points, groups)
    return points, dict(groups), bundle


def make_experiment(dataset, source, task, folder):
    scene = read_json(dataset / "scene.json")
    plan = read_json(folder / "stage1" / f'{scene["scene_id"]}-route.json')
    if task["scene_id"] != scene["scene_id"]:
        raise ValueError("Order belongs to another observation")
    validate(plan, scene)
    points, groups, bundle = geometry_catalog(scene, source)
    # Expose references and purposes only. Coordinates are resolved by Python.
    menu = {k: {f: row[f] for f in ("frame", "reference", "support_device", "anchor") if f in row}
            for k, row in points.items() if row["method"] != "carrier_at_stop"}
    observation = {"task": task, "route": plan, "point_catalog": menu,
                   "groups": {k: len(v) for k, v in groups.items()}}
    signature = fingerprint([task, plan, scene, bundle["source_hashes"]])
    return scene, plan, points, groups, bundle, observation, signature


def resolve(plan, points, groups, intent):
    segments = intent["segments"]
    if sorted(s["route"] for s in segments) != sorted(r["id"] for r in plan["routes"]):
        raise ValueError("Expected one point request per route ID")
    selected, bindings = {}, []
    for seg in segments:
        issues = seg["unresolved"]
        if not isinstance(issues, list) or not all(isinstance(i, str) for i in issues):
            raise ValueError("unresolved must be a list of explanations")
        uses = []
        for use in seg["uses"]:
            refs = use["refs"]
            if not isinstance(refs, list) or not refs or not isinstance(use["purpose"], str) or not use["purpose"].strip():
                raise ValueError("A point use requires a purpose and references")
            ids = []
            for key in refs:
                for ref in groups.get(key, [key]):
                    if ref not in points:
                        raise ValueError(f"Unknown point or group: {key}")
                    ids.append(ref)
                    selected[ref] = {"id": ref, **points[ref]}
            uses.append({"purpose": use["purpose"], "point_ids": ids})
        if not uses and not issues:
            raise ValueError("Empty route needs an explanation")
        bindings.append({"route": seg["route"], "uses": uses, "unresolved": issues})
    return list(selected.values()), bindings


def warehouse_targets(scene, bundle, plan, bindings, points):
    """Project selected docks onto the rail axis and measure lift heights above the base."""
    if bundle.get("runtime_profile") != "warehouse.virtual-linear@1":
        return []
    devices = {d["instance_id"]: d for d in bundle["devices"]}
    routes = {s["id"]: s["devices"] for s in plan["routes"]}
    targets = []
    for link in scene["connections"]:
        ends = {link[k]["role"]: link[k]["instanceId"] for k in ("a", "b")}
        rail, lift = (next((k for k in ends.values() if devices[k]["contract"]["device_type"] == kind), None)
                      for kind in ("linear_rail", "lift_table"))
        if not (rail and lift):
            continue
        rail_sim, lift_sim = [devices[k]["contract"]["type_specific_contract"]["simulation"] for k in (rail, lift)]
        axis = Rotation.from_quat(rail_sim["root_rotation"]).apply(rail_sim["axis_local"])
        axis /= np.linalg.norm(axis)
        platform = lift_sim["platform_geometry"]
        anchor = platform["world_position"] + Rotation.from_quat(platform["world_rotation"]).apply(lift_sim["anchor_local_m"])
        docks = {key for transfer in devices[lift]["transfer_routes"] for side in ("sources", "targets")
                 for key in transfer[side] if points[key]["owner"] != lift}
        for seg in bindings:
            if not {rail, lift}.issubset(routes[seg["route"]]):
                continue
            names = dict.fromkeys(k for use in seg["uses"] for k in use["point_ids"])
            for key in names:
                point = points[key]
                if key not in docks:
                    continue
                delta = np.asarray(point["position_m"]) - anchor
                s = float(delta @ axis)
                h = point["position_m"][1] - devices[lift]["geometry"]["world_position"][1]
                targets.append({"route": seg["route"], "point": key, "rail": rail, "lift": lift,
                    "rail_position_m": s, "lift_height_from_base_m": h, "lift_displacement_m": delta[1],
                    "within_axis_limits": bool(rail_sim["limits_m"][0] <= s <= rail_sim["limits_m"][1] and
                                               lift_sim["limits_m"][0] <= delta[1] <= lift_sim["limits_m"][1])})
    return targets


def plan_points(dataset, source, task, folder, model, ask, save, recorded=None):
    scene, plan, points, groups, bundle, observation, signature = make_experiment(dataset, source, task, folder)
    if recorded is None:
        payload = {"model": model, "stream": True, "messages": [{"role": "system", "content": SYSTEM},
                   {"role": "user", "content": json.dumps(observation, ensure_ascii=False)}]}
        intent, attempts = ask(payload, lambda obj: resolve(plan, points, groups, obj))
        record = {"model": model, "attempts": attempts, "input_sha256": signature, "intent": intent}
    else:
        record = read_json(recorded)
        if record["input_sha256"] != signature:
            raise ValueError("Recorded intent does not match the scene, order, route and geometry")
    selected, bindings = resolve(plan, points, groups, record["intent"])
    result = {"scene_id": scene["scene_id"], "task_id": task["task_id"], "input_sha256": signature,
              "model_sha256": bundle["model_sha256"], "source_hashes": bundle["source_hashes"], "unit": "m",
              "scope": "Route-specific nominal geometry. Local points require the owner's operation-time pose.",
              "points": selected, "segments": bindings, "stage1_unresolved": plan.get("unresolved", [])}
    targets = warehouse_targets(scene, bundle, plan, bindings, points)
    if targets:
        result["axis_targets"] = targets
    save(folder / "stage2" / "intent.json", record)
    save(folder / "stage2" / "result.json", result)


if __name__ == "__main__":
    from run_catalog import save
    parser = argparse.ArgumentParser(description="Repeat geometry resolution from a saved model intent.")
    parser.add_argument("scene", choices=[f"S{i:02}" for i in range(2,19)])
    parser.add_argument("--results", type=Path, default=RESULTS)
    args = parser.parse_args()
    ds, folder = DATASET.parent / args.scene, args.results / args.scene
    task, = read_json(ds / "tasks.json")
    plan_points(ds, SOURCE.parent / args.scene, task, folder, None, None, save, folder / "stage2/intent.json")
