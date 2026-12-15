"""候选冻结和独立验收。求解方只能把确定后的方案送给工作台，回执不参与下一次候选选择。"""

from pathlib import Path
import subprocess

from artifact_io import save
from dataset_versions import frozen_dataset
from entity_labels import dataset_labels
from project_paths import ROOT
from .problem import file_sha, material_id


def request(root, data, candidate):
    """把中立设备编号恢复为发布包实例名。只下发允许的变量、工位分配及需要回读的目标。"""
    rev = dataset_labels(frozen_dataset(root, data["scene_id"])).reversed()
    points = candidate["points"]
    injections = []
    for item in candidate["injection"]:
        bindings = {
            k: rev.ref(value) if k in ("reference", "controller", "payload") else value
            for k, value in item.items()
        }
        bindings["sorting"] = data["locations"][item["reference"]]["origin"] == "belt_surface"
        injections.append(bindings)
    axis = []
    for p in points:
        if "axis_position_m" not in p or p["role"] not in ("rail", "lift"):
            continue
        key = p["actor"]
        value = p["axis_position_m"][key]
        if p["role"] == "lift":
            value = p["position_m"][1] - data["devices"][key]["geometry"]["world_position"][1]
        axis.append(
            {
                "key": rev.ref(key),
                "reference": rev.ref(p["reference"]),
                "loaded": p["loaded"],
                "role": p["role"],
                "value": round(value, 9),
                "step": p["step"],
            }
        )
    bins = {}
    for t in data["operations"]:
        if t["op"] == "store" and data["materials"].get(material_id(t), {}).get("cut_from"):
            bins[rev.ref(material_id(t))] = rev.ref(t["actor"])
    change = data.get("change")
    if change:
        change = {**change, "target": rev.ref(change["target"])}
    moves = []
    for m in candidate["motion"]:
        if m["kind"] in ("agv_empty", "agv_loaded"):
            moves.append(
                {
                    "device": rev.ref(m["actor"]),
                    "phase": m["kind"][4:],
                    "path": [[x, z] for x, _, z in m["path_m"]],
                    "radius_m": m["radius_m"],
                    "batch": m["batch"],
                }
            )
    actions = [
        {
            "transition": t["id"],
            "device": rev.ref(t["actor"]),
            "op": t["op"],
            "behavior": t["behavior_id"],
            "source": rev.ref(t["from_loc"]),
            "target": rev.ref(t["to_loc"]),
            "subject": rev.ref(material_id(t)),
            "units": t["units"],
            "grip_size": t.get("grip_size"),
            "batches": t["batches"],
        }
        for t in data["operations"]
    ]
    return {
        "scene": data["scene_id"],
        "input_hashes": data["input_hashes"],
        "candidate_sha256": candidate["candidate_sha256"],
        "geometry_feasible": candidate["geometry_feasible"],
        "change": change,
        "bindings": injections,
        "axis": axis,
        "bins": bins,
        "agv": moves,
        "operations": actions,
        "stock": [
            {
                "batch": run["batch"],
                "ids": [rev.ref(s["instance"]) for s in run.get("stock", [])],
                "tokens": [
                    token for r in run["receipts"] for token in r["tokens"] if token.startswith("GLB/")
                ],
            }
            for run in data["execution"]["runs"]
        ],
        "push": [p["stroke_m"] for p in points if p["role"] == "push"],
        "slot_ids": [
            {"device": rev.ref(p["actor"]), "slot": p["slot"], "batches": p["batches"], "action": p["role"]}
            for p in points
            if p["role"] in ("slot_pick", "slot_place")
        ],
    }


def freeze_submission(folder, root, data, candidate):
    """先写出候选和轨迹，回放进程独立重新核验文件内容。"""
    record = {k: v for k, v in candidate.items() if k != "motion"}
    save(folder / "points.json", record)
    save(folder / "trajectory.json", candidate["motion"])
    cmd = request(root, data, candidate)
    cmd["frozen_files"] = {k: file_sha(folder / k) for k in ("points.json", "trajectory.json")}
    save(folder / "request.json", cmd)


def replay_batch(queue):
    cmd = [
        "node",
        "node_modules/vite-node/vite-node.mjs",
        "--config",
        "vitest.config.ts",
        str(Path(__file__).with_name("workbench.ts")),
        str(queue.resolve()),
    ]
    return subprocess.run(cmd, cwd=ROOT / "apps", encoding="utf-8", errors="replace", capture_output=True)
