"""空车、带载和卸货逐程规划。A* 复用工作台实现，缩小包络的消融仍以带载半径验收。"""

from pathlib import Path
import json
import subprocess

import numpy as np

from ..geometry import Evidence, Exhausted
from ..problem import footprint, material_id
from .carrier_storage import world_point


def envelope(data, t, profiles):
    d = data["devices"][t["actor"]]
    nav = d["spec"]["navigation"]
    profile = profiles.get(nav.get("footprint"))
    if profile:
        return profile["empty_radius_m"], profile["loaded_radius_m"], profile["scope"]
    ext = np.abs(footprint(d)).max(axis=0)
    clearance = d["parameters"]["clearance_m"]
    empty = float(np.linalg.norm(ext[[0, 2]]) + clearance)
    cargo = data["devices"][material_id(t)]
    half = np.asarray(cargo["geometry"]["bounds"]["size"]) / 2
    return empty, max(empty, float(np.linalg.norm(half[[0, 2]]) + clearance)), "measured"


def solve_agv(data, budget, profiles, empty_only=False):
    ev = Evidence()
    assignments = []
    indexed = {}
    jobs = []
    starts = {}
    for run in data["execution"]["runs"]:
        for t in data["operations"]:
            if t["op"] != "agv_group" or run["batch"] not in t["batches"]:
                continue
            k = t["actor"]
            dev = data["devices"][k]
            source, target = t.get("navigation", [t["from_loc"], t["to_loc"]])
            if data["locations"][target]["owner"] != k:
                # 车已经到卸货位，下一段是货组离车到输出设备。车辆不沿输送带行驶。
                ev.add(
                    t,
                    "agv_handover",
                    world_point(data, {}, target),
                    "calibrated",
                    reference=target,
                    batch=run["batch"],
                )
                continue
            pick = world_point(data, {}, source)[[0, 2]].tolist()
            drop = world_point(data, {}, target)[[0, 2]].tolist()
            start = starts.get(k, np.asarray(dev["geometry"]["world_position"])[[0, 2]].tolist())
            empty, loaded, scope = envelope(data, t, profiles)
            if scope == "runtime_proxy":
                ev.notes.append(
                    f"{k} 使用工作台空、载圆形代理 {empty:.2f}/{loaded:.2f} m，未证明整个叉车网格可通行。"
                )
            for name, a, b, radius, ref in [
                ("empty", start, pick, empty, source),
                ("loaded", pick, drop, loaded, target),
            ]:
                plan_r = empty if empty_only else radius
                key = (*a, *b, plan_r, radius)
                if key not in indexed:
                    indexed[key] = len(jobs)
                    jobs.append(dict(zip(["from", "to", "radius", "verifyRadius"], [a, b, plan_r, radius])))
                assignments.append((t, run["batch"], name, ref, indexed[key]))
            starts[k] = drop
    if not jobs:
        return ev
    payload = {
        "map": data["nav"],
        "requests": jobs,
        "limit": budget.limits["astar_expansions"] - budget.counts["astar_expansions"],
    }
    cmd = [
        "node",
        "--no-warnings",
        "--experimental-strip-types",
        str(Path(__file__).with_name("navigation.mjs")),
    ]
    try:
        proc = subprocess.run(
            cmd,
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=max(0.01, budget.limits["wall_seconds"] - budget.elapsed()),
        )
    except subprocess.TimeoutExpired as exc:
        budget.limit = "wall_seconds"
        raise Exhausted(budget.limit) from exc
    if proc.returncode:
        raise RuntimeError(proc.stderr[:1500])
    results = json.loads(proc.stdout)
    for r in results:
        budget.use("astar_expansions", r["expansions"])
        if r.get("error") == "BUDGET":
            budget.limit = "astar_expansions"
            raise Exhausted(budget.limit)
    seen = set()
    for t, batch, name, ref, j in assignments:
        job = jobs[j]
        r = results[j]
        end = world_point(data, {}, ref)
        ev.add(
            t,
            "agv_pick" if name == "empty" else "agv_drop",
            end,
            "calibrated",
            reference=ref,
            batch=batch,
            verified_radius_m=job["verifyRadius"],
            phase=name,
        )
        if r.get("error"):
            ev.check(
                t,
                "agv_route",
                -1,
                1,
                reason=r["error"],
                phase=name,
                batch=batch,
                reference=ref,
                radius_m=job["radius"],
                expanded=r["expansions"],
                grid_m=data["nav"]["grid"],
            )
            continue
        radius = job["verifyRadius"]
        clearance = r["clearance"]
        ev.check(
            t, "agv_clearance", clearance, radius, phase=name, batch=batch, reference=ref, radius_m=radius
        )
        ev.motion(
            t,
            "agv_" + name,
            [[x, 0, z] for x, z in r["path"]],
            reference=ref,
            batch=batch,
            length_m=r["length"],
            min_gap_m=clearance,
            radius_m=radius,
            planning_radius_m=job["radius"],
            expanded=r["expansions"] if j not in seen else 0,
            cached=j in seen,
        )
        ev.duration += r["length"] / data["devices"][t["actor"]]["parameters"]["speed_mps"]
        seen.add(j)
    return ev
