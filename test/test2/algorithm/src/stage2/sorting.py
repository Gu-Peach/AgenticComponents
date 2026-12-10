"""S01 的共享停位求解与验收流程。先解析具名点，再对单停位下所有槽位做位置逆解，按排名将候选停位送入工作台回放。"""
import argparse
from datetime import datetime
import os
from pathlib import Path
import sys

import numpy as np
from dotenv import load_dotenv
from stage1.prepare_scene import DATASET, SOURCE, read_json
from stage2.rules.motion.shared_pallet_stop import SortingCell
from stage2.point_views import render_point_views, render_search_views, write_gallery
from stage1.planner import fingerprint, validate
from stage2.intent import infer, check_intent
from stage2.replay import replay, write_json
from project_paths import ALGORITHM, RESULTS, S01_ROUTE
from dataset_versions import historical_dataset
from entity_labels import dataset_labels


def run(args, output):
    """从场景、订单和路线读取本次输入，在线推导或载入已存的点位需求，再交给分拣求解器。"""
    scene = read_json(args.dataset/"scene.json")
    task, = [t for t in read_json(args.dataset/"tasks.json") if t["task_id"] == args.task]
    route = read_json(args.route)
    manifest = read_json(args.source/"scene.json")
    if scene["scene_id"] != "S01" or manifest["id"] != task["scene_id"] or task["scene_id"] != "S01":
        raise ValueError("This implementation targets S01 carrier sorting")
    if scene["model_sha256"] != manifest["model_sha256"]:
        raise ValueError("Route dataset and source GLB version differ")
    validate(route, scene)
    signature = fingerprint([task, route, scene])
    if args.send:
        intent = infer(scene, task, route, args.use_declared_stop)
        model = os.environ["VLM_MODEL"]
    else:
        record = read_json(args.intent)
        if "input_sha256" in record and record["input_sha256"] != signature:
            raise ValueError("Recorded intent belongs to different route, observation or order")
        intent, model = record["intent"], record["model"]
    solve_sorting(args, output, scene, task, route, intent, model, labels=dataset_labels(args.dataset, scene))


def solve_sorting(args, output, scene, task, route, intent, model, *, strict_reference=False, labels=None):
    """保存搜索证据，按回放预算试验候选。名义停位通过后生成点表、示意图和可选的沿线偏移回放记录。"""
    manifest = read_json(args.source / "scene.json")
    if manifest["id"] != scene["scene_id"] or manifest["model_sha256"] != scene["model_sha256"]:
        raise ValueError("Sorting dataset and source scene differ")
    signature = fingerprint([task, route, scene])
    check_intent(intent, scene, task, route, args.use_declared_stop)
    write_json(output/"intent.json", {"input_sha256": signature, "model": model, "intent": intent})
    cell = SortingCell(args.source, intent, task, labels)
    # 只有注入工作台的目标及回放参数使用发布场景的原名。
    native = labels.reversed() if labels else None
    replay_intent = native.record_refs(intent) if native else intent
    replay_task = native.record_refs(task) if native else task
    replay_arms = {native.ref(k): arm for k, arm in cell.arms.items()} if native else cell.arms

    def replay_target(target):
        station = native.record_refs(target) if native else target
        return replay(args.source, station, replay_intent, replay_arms, replay_task, strict_reference=strict_reference)
    named = cell.named_points()
    known_views = render_point_views(output, args.source, cell, named)
    write_json(output/"resolved-locations.json", {"frame": "scene_world_m", "points": named,
                                                  "screenshots": known_views})
    reference = None
    if intent["inbound"]["mode"] == "reuse":
        station = manifest.get("sorting_station", {})
        if labels:
            station = labels.record_refs(station)
        if (station.get("support_device") == cell.support and station.get("frame") == "scene_world_m"
                and station.get("reference") == "carrier_origin"
                and set(station.get("robots", [])) == set(cell.arms)):
            reference = np.array(station["position_m"])
    ranked, witnesses, margins, search = cell.search(reference)
    search_views = render_search_views(output, args.source, cell, search)
    write_json(output/"search.json", {"domain_m": list(cell.domain), "candidates": search,
               "arm_workspaces": {k: a.summary() for k, a in cell.arms.items()},
               "screenshots": search_views,
               "full_slot_ik_passed": len(ranked), "position_ik": "5 TCP tests per slot, 4 seeds each"})
    if not ranked:
        raise ValueError("No shared position-IK solution within the sampled budget; see search.json")
    if strict_reference:
        # 先存通过逐槽位置 IK 的候选，以便回放不兼容时仍能追溯到几何搜索结果。
        write_json(output/"candidate-points.json", {"s_m": ranked[0], "points": cell.process_points(ranked[0]),
                   "scope": "Highest ranked all-slot IK candidate, before reference-program replay."})
    attempts = []
    for s in ranked[:args.replay_budget]:
        pos = cell.start + s*cell.flow
        station = {"id": "sorting", "frame": "scene_world_m", "position_m": pos.tolist(),
                   "reference": "carrier_origin", "support_device": cell.support,
                   "carrier_template": cell.pallet["instance_id"], "robots": list(cell.arms),
                   "capacity": 1, "status": "candidate"}
        print(f"Testing all-slot IK candidate at {s:.6f} m in the three-pallet engine replay…", flush=True)
        evidence = replay_target(station)
        attempts.append({"s_m": s, **evidence})
        write_json(output/"replays.json", attempts)
        if evidence["passed"]:
            break
        trial = output/f"failed-candidate-{len(attempts):02d}"
        trial.mkdir()
        trial_points = cell.process_points(s)
        trial_views = render_point_views(trial, args.source, cell, trial_points, pos)
        write_json(trial/"candidate.json", {"passed_replay": False, "points": trial_points,
                                           "screenshots": trial_views})
    else:
        raise ValueError(f"No successful physical replay in {len(attempts)} attempts; see replays.json")
    points = cell.process_points(s)
    views = known_views + search_views + render_point_views(output, args.source, cell, points, pos, search,
                                                            main_route=True)
    write_json(output/"scene-target.json", {"sorting_station": native.record_refs(station) if native else station})
    probes = []
    for offset in (-args.probe_offset, args.probe_offset) if args.probe_offset else ():
        if cell.domain[0] <= s+offset <= cell.domain[1]:
            shifted = {**station, "position_m": (pos+offset*cell.flow).tolist()}
            print(f"Replaying stop offset {offset:+.3f} m…", flush=True)
            probes.append({"offset_m": offset, **replay_target(shifted)})
            write_json(output/"offset-replays.json", probes)
    result = {"scene_id": scene["scene_id"], "task_id": task["task_id"], "input_sha256": signature,
              "model_sha256": cell.model_hash, "source_hashes": cell.source_hashes,
              "frame": "scene_world_m", "unit": "m",
              "s_m": s, "position_m": pos.tolist(), "reference": "carrier_origin",
              "selection": "reused" if reference is not None and np.allclose(reference, pos, atol=1e-7, rtol=0) else "searched",
              "sampled_position_ik_margin_m": margins[s], "slot_ik": witnesses[s],
              "points": points, "screenshots": views, "replay": "replays.json",
              "tested_replay_offsets": [{"offset_m": p["offset_m"], "passed": p["passed"]} for p in probes],
              "scope": "Planned nominal positions; simulator uses support/contact feedback and virtual tooling."}
    if labels:
        result["id_namespace"] = scene["id_namespace"]
    write_json(output/"result.json", result)
    write_gallery(output, views)
    print(f"Saved {len(points)} process points and {len(views)} scene images to {output}")


def main():
    """运行 S01 专用求解器，检查回放预算、停位偏移量及输出目录，将失败原因写入诊断文件。"""
    load_dotenv(ALGORITHM/".env", override=False, encoding="utf-8-sig")
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--send", action="store_true", help="Infer the point request with the configured VLM")
    inputs.add_argument("--intent", type=Path, help="Repeat a saved model intent without a new VLM call")
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--dataset", type=Path)
    parser.add_argument("--task", default="S01-sort-001")
    parser.add_argument("--route", type=Path, default=S01_ROUTE)
    parser.add_argument("--out", type=Path, help="New result directory (default: timestamped)")
    parser.add_argument("--use-declared-stop", action="store_true", help="Allow testing the authored reference first")
    parser.add_argument("--replay-budget", type=int, default=5)
    parser.add_argument("--probe-offset", type=float, default=.025,
                        help="Replay offsets in metres on both sides of the selected stop (0 disables)")
    args = parser.parse_args()
    args.dataset = args.dataset or (historical_dataset("S01") if args.route.resolve() == S01_ROUTE else DATASET)
    if args.replay_budget < 1:
        parser.error("--replay-budget must be positive")
    if not np.isfinite(args.probe_offset) or args.probe_offset < 0:
        parser.error("--probe-offset must be finite and nonnegative")
    output = args.out or RESULTS/"S01"/"runs"/datetime.now().strftime("%Y%m%d-%H%M%S-%f")/"stage2"
    output = output.resolve()
    if output.exists():
        parser.error(f"Choose a new result directory: {output}")
    output.mkdir(parents=True)
    try:
        run(args, output)
    except Exception as error:
        write_json(output/"failure.json", {"error": str(error), "type": type(error).__name__})
        sys.exit(f"Stage two failed: {error}\nDiagnostics: {output}")


if __name__ == "__main__":
    main()
