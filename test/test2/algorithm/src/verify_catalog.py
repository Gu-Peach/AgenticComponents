"""首轮实验的只读核验脚本。按 S01–S18 检查观测、路线、几何结果和回放记录，并统计订单具名点的引用情况。"""
import argparse
import hashlib
import math
from pathlib import Path

import numpy as np
from PIL import Image
from stage2.catalog_points import plan_points
from stage1.prepare_scene import read_json
from project_paths import SOURCE, RESULTS
from dataset_versions import historical_dataset
from artifact_io import fingerprint
from stage1.legacy import make_request, strings_in
from stage1.route_schema import validate
from stage2.intent import check_intent


def require(condition, message):
    if not condition:
        raise ValueError(message)


def same_value(saved, computed):
    """递归比较 JSON 结构，浮点数使用绝对误差容限比较。"""
    if isinstance(saved, dict) and isinstance(computed, dict):
        return saved.keys() == computed.keys() and all(same_value(saved[k], computed[k]) for k in saved)
    if isinstance(saved, list) and isinstance(computed, list):
        return len(saved) == len(computed) and all(same_value(a, b) for a, b in zip(saved, computed))
    if isinstance(saved, float) and isinstance(computed, float):
        return math.isclose(saved, computed, rel_tol=0, abs_tol=1e-9)
    return saved == computed


def order_point_coverage(requirements, devices, points):
    """从订单中找出已登记位置名，检查点表是否通过点 ID、来源或锚点引用它们。运行实例允许匹配模板位置。"""
    locations = {}
    for device in devices:
        for key in device["locations"]:
            prototype = device.get("prototype_ref")
            locations[key] = f"{prototype}.{key.split('.', 1)[1]}" if prototype else key
    expected = locations.keys() & set(strings_in(requirements))
    selected = {p.get(k) for p in points for k in ("id", "source", "anchor") if isinstance(p.get(k), str)}
    missing = sorted(k for k in expected if k not in selected and locations[k] not in selected)
    return len(expected), missing


def verify(scene_id, root):
    """核验一个场景，返回路线段数、点数、参考程序终态，以及订单具名点的总数与缺项。"""
    dataset, source = historical_dataset(scene_id), SOURCE.parent / scene_id
    folder = root / scene_id
    task, = read_json(dataset / "tasks.json")
    run = read_json(folder / "stage1/run.json")
    scene, request = make_request(dataset, task["task_id"], run["model"])
    plan = read_json(folder / "stage1" / f"{scene_id}-route.json")
    validate(plan, scene)
    require(run["scene_id"] == scene_id == scene["scene_id"] and run["task_id"] == task["task_id"]
            and run["messages_sha256"] == fingerprint(request["messages"])
            and run["plan_sha256"] == fingerprint(plan), "Stage-one inputs or route changed")
    for v in scene["views"]:
        path = dataset / v["image"]
        with Image.open(path) as image:
            require(image.size == (v["width"], v["height"]) and image.format == "PNG", "Invalid view")
            image.verify()
        require(hashlib.sha256(path.read_bytes()).hexdigest() == run["views_sha256"][v["image"]],
                "Observation hash mismatch")
        require(all(a["instance_id"] in scene["instances"] and a["visible_pixels"] > 0 and
                    0 <= a["anchor_px"][0] < v["width"] and 0 <= a["anchor_px"][1] < v["height"]
                    for a in v["visible"]), "Invalid visible instance/anchor")
    path = folder / "stage2/result.json"
    result = read_json(path)
    record = read_json(folder / "stage2/intent.json")
    require(result["scene_id"] == scene_id and result["task_id"] == task["task_id"], "Wrong point table")
    require(all(np.asarray(p["position_m"]).shape == (3,) and np.isfinite(p["position_m"]).all()
                for p in result["points"]), "Invalid point coordinates")
    if scene_id == "S01":
        check_intent(record["intent"], scene, task, plan)
        require(record["input_sha256"] == result["input_sha256"] == fingerprint([task, plan, scene]),
                "Stale sorting intent")
        for name, h in result["source_hashes"].items():
            require(hashlib.sha256((source / name).read_bytes()).hexdigest() == h, "Stale S01 geometry")
        manifest = read_json(source / "scene.json")
        require(hashlib.sha256((source / manifest["model"]).read_bytes()).hexdigest() ==
                result["model_sha256"] == scene["model_sha256"], "Stale S01 model")
        replay = read_json(folder / "stage2/replays.json")[-1]
        require(replay["passed"] and np.allclose(replay["world_target_m"], result["position_m"]),
                "Selected sorting stop lacks a successful replay")
        if result["tested_replay_offsets"]:
            probes = read_json(folder / "stage2/offset-replays.json")
            require([{k: probe[k] for k in ("offset_m", "passed")} for probe in probes] ==
                    result["tested_replay_offsets"], "Offset replay evidence differs from result")
        status = replay["status"]
    else:
        goal = read_json(source / "task-spec.json")
        require(all(task["requirements"][k] == goal[k] for k in ("all", "expected")), "Order differs from goal")
        def compare(target, data):
            require(same_value(read_json(target), data), f"Offline resolution differs: {target.name}")
        plan_points(dataset, source, task, folder, None, None, compare, folder / "stage2/intent.json")
        replay = read_json(folder / "stage2/reference-replay.json")
        require(replay["scene_id"] == scene_id and replay["source_hashes"] == result["source_hashes"]
                and replay["model_sha256"] == result["model_sha256"], "Stale reference replay")
        status = replay["status"]
    bundle = read_json(source / ".generated/scene.bundle.json")
    total, missing = order_point_coverage(task["requirements"], bundle["devices"], result["points"])
    return len(plan["routes"]), len(result["points"]), status, total, missing


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=RESULTS)
    args = parser.parse_args()
    for i in range(1, 19):
        scene_id = f"S{i:02}"
        routes, points, status, total, missing = verify(scene_id, args.results)
        coverage = f"{total-len(missing)}/{total}" if total else "n/a"
        gap = f" (missing {', '.join(missing)})" if missing else ""
        print(f"{scene_id}  {routes:2} route segments  {points:2} points  "
              f"order locations: {coverage}{gap}  reference: {status}")
