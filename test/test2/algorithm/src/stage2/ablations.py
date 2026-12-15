"""补充对照。只读取已经冻结的主实验，不回写其参数、分数或执行请求。"""

from collections import Counter
from math import ceil, cos, pi

import numpy as np
from shapely.geometry import Point, box
from shapely.ops import unary_union

from artifact_io import save
from stage1.prepare_scene import read_json
from .problem import load_problem, configure
from .geometry import Budget
from .frames import decode, domains
from .solvers.carrier_storage import carrier_ledger
from .solvers.arm import arms_for, evaluate
from .solvers.agv import solve_agv


def connected(nav, a, b, radius):
    """独立连续域复核。用两种误差方向的多边形包络夹住真实圆盘，避免拿网格失败证明无路。"""
    region = unary_union([box(*r) for r in nav["regions"]])
    obstacles = unary_union([box(*r) for r in nav["obstacles"]])

    def route(r):
        space = region.buffer(-r, quad_segs=96).difference(obstacles.buffer(r, quad_segs=96))
        return any(p.covers(Point(a)) and p.covers(Point(b)) for p in getattr(space, "geoms", [space]))

    if not route(radius - 1.0e-6):
        return "blocked"
    if route(radius / cos(pi / 384) + 1.0e-6):
        return "connected"
    return "unknown"


def nav_ablation(data, cfg):
    nav = data["nav"]
    grid = nav["grid"]
    profiles = cfg["navigation_profiles"]
    runs = []
    phase_status = {}
    for factor, empty in [(1, False), (1, True), (2, False), (3, False), (4, False)]:
        if factor > 1 and runs[0]["ok"]:
            continue
        # 与工作台相同的最大网格规模，不能用超出预算的网格冒充主流程。
        limits = np.asarray(nav["regions"])
        span = limits[:, 2:].max(axis=0) - limits[:, :2].min(axis=0)
        step = grid / factor
        if ceil(span[0] / step) * ceil(span[1] / step) > 250000:
            continue
        problem = {**data, "nav": {**nav, "grid": step}}
        budget = Budget(cfg["development_limits"])
        ev = solve_agv(problem, budget, profiles, empty_only=empty)
        record = {
            "grid_m": step,
            "empty_only": empty,
            "ok": not ev.errors,
            "unplanned": sum(r["check"] == "agv_route" for r in ev.errors),
            "radius_violations": sum(r["check"] == "agv_clearance" for r in ev.errors),
            "length_m": sum(m["length_m"] for m in ev.moves) if not ev.errors else None,
            "min_gap_m": min((m["min_gap_m"] for m in ev.moves), default=None),
            "expansions": budget.counts["astar_expansions"],
            "time_s": budget.elapsed(),
            "empty_ok": not any(r["phase"] == "empty" for r in ev.errors),
            "loaded_ok": not any(r["phase"] == "loaded" for r in ev.errors),
        }
        if factor == 1 and not empty:
            k = next(t["actor"] for t in data["operations"] if t["op"] == "agv_group")
            start = np.asarray(data["devices"][k]["geometry"]["world_position"])[[0, 2]].tolist()
            tested = {}
            for p in ev.points:
                if p["role"] not in ("agv_pick", "agv_drop"):
                    continue
                goal = [p["position_m"][0], p["position_m"][2]]
                radius = p["verified_radius_m"]
                record[p["phase"] + "_radius_m"] = radius
                key = tuple(start + goal + [radius])
                if key not in tested:
                    tested[key] = connected(nav, start, goal, radius)
                phase_status.setdefault(p["phase"], []).append(tested[key])
                start = goal
        if factor > 1 and record["ok"]:
            record["paths"] = ev.moves
        runs.append(record)

    def joint(labels):
        return "blocked" if "blocked" in labels else "unknown" if "unknown" in labels else "connected"

    return {"runs": runs, "continuous": {k: joint(v) for k, v in phase_status.items()}}


def diagnostics(root, out, *, refresh=False):
    path = out / "ablations.json"
    if path.exists() and not refresh:
        return read_json(path)
    proto = read_json(out / "protocol.json")
    cfg = proto["plan"]
    rows = []
    for sid in cfg["stage1"]["scenes"]:
        base = load_problem(root, sid, cfg["stage1"]["variant"])
        for job in (x for x in proto["jobs"] if x["scene"] == sid and x["method"] == "Ours"):
            folder = out / job["path"]
            main = read_json(folder / "points.json")
            data = configure(base, job["change"])
            facts = main["checks"]
            kinds = Counter(c["check"] for c in facts)
            result = {
                "scene": sid,
                "layout": job["layout"],
                "change": job["change"],
                "selected": main["geometry_feasible"],
            }

            def valid(keys):
                return all(c["passed"] for c in facts if c["check"] in keys)

            if kinds["tcp_position"]:
                trace = read_json(folder / "search.json")
                positions = [p for p in main["points"] if "q_rad" in p]
                result["arm"] = {
                    "tcp_targets": len(positions),
                    "position": valid(["tcp_position", "joint_limit"]),
                    "axis_aligned": valid(["tcp_position", "joint_limit", "tool_axis"]),
                    "swept": valid(
                        [
                            "tcp_position",
                            "joint_limit",
                            "tool_axis",
                            "dual_arm_gap",
                            "tool_sweep",
                            "joint_clearance",
                            "payload_gap",
                        ]
                    )
                    and bool(kinds["joint_clearance"]),
                    "tcp_worst_mm": max(p["residual_m"] for p in positions) * 1000,
                }
                if data["bindings"]:
                    default = read_json(folder.parent / "B0" / "points.json")
                    arms = arms_for(data)
                    _, assignments = carrier_ledger(data)
                    budget = Budget(cfg["development_limits"])
                    space = domains(data)

                    def probe(values, representative=False):
                        anchors, rotations = decode(space, values)
                        ev = evaluate(
                            data,
                            data["operations"],
                            assignments,
                            arms,
                            anchors,
                            rotations,
                            budget,
                            representative,
                        )
                        return {
                            "feasible": not ev.errors,
                            "values": values,
                            "targets": sum("q_rad" in p for p in ev.points),
                            "errors": len(ev.errors),
                        }

                    ordered = sorted(trace, key=lambda k: k.get("workspace_rank", [float("inf")]))
                    result["arm"]["representative"] = probe(default["variables"], True)
                    result["arm"]["default_full"] = default["geometry_feasible"]
                    result["arm"]["workspace_only"] = probe(ordered[0]["variables"])
                    result["arm"]["first_full"] = next((r["ordinal"] for r in trace if r["feasible"]), None)
            if kinds["slot_occupancy"] or kinds["rack_occupancy"]:
                result["carrier"] = {
                    "assignable": valid(
                        ["allocated_units", "grip_partition", "slot_occupancy", "rack_occupancy"]
                    ),
                    "supported": valid(
                        [
                            "deck_extent",
                            "vertical_support",
                            "layer_present",
                            "upper_obstruction",
                            "rack_extent",
                            "occupied_volume",
                            "park_clearance",
                            "slot_occupancy",
                            "rack_occupancy",
                        ]
                    ),
                    "slots": kinds["slot_occupancy"],
                    "storage_changes": kinds["rack_occupancy"],
                    "parked": sum(p["role"] == "park" for p in main["points"]),
                }
            if any(t["op"] in ("carry_rail", "lift") for t in data["operations"]):
                c = [
                    e
                    for e in facts
                    if e["check"]
                    in (
                        "axis_travel",
                        "platform_height",
                        "stroke",
                        "row_alignment",
                        "axis_alignment",
                        "rail_collinearity",
                        "level_alignment",
                        "cut_height",
                    )
                ]
                result["axes"] = {
                    "limits": all(e["passed"] for e in c),
                    "axis_checks": len(c),
                    "min_stroke_margin_m": min(
                        (e["margin"] for e in c if e["check"] == "stroke"), default=None
                    ),
                    "swept": valid(["loaded_sweep"]) if kinds["loaded_sweep"] else None,
                    "loaded_gap_m": min(
                        (e["physical_gap_m"] for e in facts if e["check"] == "loaded_sweep"), default=None
                    ),
                    "max_residual_m": max((e["residual_m"] for e in c if "residual_m" in e), default=None),
                }
            if data.get("nav"):
                result["agv"] = nav_ablation(data, cfg)
            rows.append(result)
    save(path, rows)
    return rows
