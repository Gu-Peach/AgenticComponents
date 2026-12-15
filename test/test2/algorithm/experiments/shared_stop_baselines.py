"""S01 停位基线的离线位置 IK 预试。只改内存中的运动学基座，不调用模型或工作台回放。"""

import copy
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from artifact_io import fingerprint, save
from dataset_versions import frozen_dataset
from entity_labels import dataset_labels
from project_paths import RESULTS, SOURCE
from stage1.prepare_scene import read_json
from stage2.rules.motion.arm_workspace import SampledArm
from stage2.rules.motion.shared_pallet_stop import SortingCell


def load_cell(root):
    """按本次阶段一已选转移恢复分工与接料位置，不读参考停位或参考工艺。"""
    base = root / "S01/deterministic/stage1"
    plan = read_json(base / "steps.json")
    if not plan["valid"] or fingerprint(plan) != read_json(base / "status.json")["steps_sha256"]:
        raise ValueError("阶段一工步无效或有变更")
    moves = [t for s in plan["steps"] for t in s["transitions"]]
    (dock,) = [t for t in moves if t["op"] == "dock"]
    picks = [t for t in moves if t["op"] == "unload_slot"]
    branches = [
        {"category": t["subject"].split("#")[1], "robot": t["actor"], "place": t["to_loc"]} for t in picks
    ]
    counts = {b["category"]: t["units"] for b, t in zip(branches, picks)}
    intent = {"inbound": {"stop_on": dock["actor"]}, "branches": branches}
    task = {"requirements": {"items_per_pallet": counts}}
    labels = dataset_labels(frozen_dataset(root, "S01"))
    cell = SortingCell(SOURCE, intent, task, labels)
    if cell.model_hash != read_json(root / "S01/sag.json")["model_sha256"]:
        raise ValueError("布局与阶段一不一致")
    return cell, labels.ref("R1"), fingerprint(plan)


def representatives(cell, center):
    """每臂以分配抓点的质心为基准选最近一槽，等距时按槽名选取。"""
    rows = cell.targets(center)
    selected = []
    for arm in cell.arms:
        items = [(slot["id"], poses["pick_tcp"]) for slot, actor, poses in rows if actor == arm]
        mean = np.mean([xyz for _, xyz in items], axis=0)
        selected.append(min((round(float(np.linalg.norm(xyz - mean)), 8), sid) for sid, xyz in items)[1])
    return selected


def measure(cell, grid, sample_ids):
    mid = len(grid) // 2
    ranks = [cell.rank_stop(s) for s in grid]

    def failed(s):
        tests = cell.test_stop(float(s))
        return sorted(slot for slot, states in tests.items() if not all(v["passed"] for v in states.values()))

    # 共用同一张离线评测表，只向每组选择器开放对应信息。此预试不比较运行时间。
    failures = [failed(s) for s in grid]
    feasible = [i for i, bad in enumerate(failures) if not bad]
    by_center = sorted(range(len(grid)), key=lambda i: (abs(i - mid), i))
    representative = next((i for i in by_center if not set(failures[i]).intersection(sample_ids)), None)

    def margin(i):
        return min([i, len(grid) - 1 - i] + [abs(i - j) - 1 for j, bad in enumerate(failures) if bad])

    choices = {
        "midpoint": mid,
        "workspace_rank": min(by_center, key=lambda i: ranks[i]),
        "one_slot_per_arm": representative,
        "all_slots_first": next((i for i in by_center if i in feasible), None),
        "all_slots_margin": min(feasible, key=lambda i: (-margin(i), ranks[i], i), default=None),
    }
    results = {}
    for method, i in choices.items():
        if i is None:
            results[method] = {"state": "no_sample_found"}
            continue
        probes = []
        for offset in (-0.025, 0.0, 0.025):
            s = float(grid[i] + offset)
            inside = bool(cell.domain[0] <= s <= cell.domain[1])
            misses = failed(s) if inside else None
            probes.append(
                {
                    "offset_m": offset,
                    "in_support_interval": inside,
                    "failed_slots": misses,
                    "passed": inside and not misses,
                }
            )
        results[method] = {
            "state": "selected",
            "s_m": float(grid[i]),
            "failed_slots": failures[i],
            "passed_probes": sum(p["passed"] for p in probes),
            "probes": probes,
        }
    return {"feasible_count": len(feasible), "failed_slots_by_grid_index": failures, "methods": results}


def main():
    root = RESULTS / "stage1-process-steps-v10"
    cell, arm, digest = load_cell(root)
    grid = np.linspace(*cell.domain, 33)
    sample_ids = representatives(cell, grid[len(grid) // 2])
    report = {
        "scope": "position_ik_and_support_only",
        "steps_sha256": digest,
        "arm": arm,
        "axis": "world_x",
        "grid_m": grid.tolist(),
        "representative_slots": sample_ids,
        "layouts": [],
    }
    for dx in (0.0, -0.6, -1.2, -1.8, -2.4, -3.0):
        device = copy.deepcopy(cell.devices[arm])
        device["geometry"]["world_position"][0] += dx
        cell.arms[arm] = SampledArm(device)
        report["layouts"].append({"dx_m": dx, **measure(cell, grid, sample_ids)})
    path = RESULTS / "stage2-baselines-s01" / "position-ik.json"
    save(path, report)
    print(path)


if __name__ == "__main__":
    main()
