"""只用于独立的栅格敏感性复核。根据相邻障碍和载荷半径对齐狭窄通道中的采样中心。"""

from itertools import combinations
from math import ceil
import numpy as np

from artifact_io import save
from stage1.prepare_scene import read_json
from .geometry import Budget, Exhausted
from .problem import configure, load_problem
from .solvers.agv import solve_agv


def align_grid(nav, radius):
    """按可行弦中点选择较原网格略密的步长，保持导航区域、原点、外廓与碰撞规则不变。"""
    regions = np.asarray(nav["regions"])
    lower = np.min(regions[:, :2], axis=0)
    span = np.max(regions[:, 2:], axis=0) - lower
    grid = nav["grid"]
    narrow = set()
    for a, b in combinations(nav["obstacles"], 2):
        for index in (0, 1):
            x, y = sorted([a, b], key=lambda v: v[index])
            separation = y[index] - x[index + 2] - 2 * radius
            overlap = min(x[3 - index], y[3 - index]) - max(x[1 - index], y[1 - index])
            if 0 < separation < grid and overlap >= -1.0e-9:
                narrow.add((float(separation), index, float((y[index] + x[index + 2]) / 2 - lower[index])))
    if not narrow:
        return None
    gap, k, center = min(narrow)
    start = ceil(center / grid - 0.5)
    for i in range(max(0, start), max(0, start) + 128):
        step = center / (i + 0.5)
        if step <= 0 or ceil(span[0] / step) * ceil(span[1] / step) > 250000:
            break
        if all(abs((round(p / step - 0.5) + 0.5) * step - p) <= w / 2 for w, _, p in narrow):
            return {
                "grid_m": step,
                "bottleneck_axis": "xz"[k],
                "center_m": float(center + lower[k]),
                "bottleneck_free_m": gap,
                "reference_radius_m": radius,
                "checked_pairs": len(narrow),
            }
    return None


def run(root, out, ablations):
    output = out / "navigation-sensitivity.json"
    if output.is_file():
        return read_json(output)
    cfg = read_json(out / "protocol.json")["plan"]
    records = []
    for x in ablations:
        if "agv" not in x or x["agv"]["runs"][0]["ok"]:
            continue
        data = configure(load_problem(root, x["scene"], cfg["stage1"]["variant"]), x["change"])
        b = Budget(cfg["development_limits"])
        radius = x["agv"]["runs"][0]["loaded_radius_m"]
        step = align_grid(data["nav"], radius)
        record = {
            "scene": x["scene"],
            "layout": x["layout"],
            "value": x["change"]["value"],
            "base_grid": data["nav"]["grid"],
            "proposal": step,
            "evidence": "E0",
            "ok": False,
        }
        if step:
            data["nav"]["grid"] = step["grid_m"]
            try:
                ev = solve_agv(data, b, cfg["navigation_profiles"])
                record.update(
                    ok=not ev.errors,
                    expanded=b.counts["astar_expansions"],
                    errors=ev.errors[:2],
                    length_m=sum(m["length_m"] for m in ev.moves) if not ev.errors else None,
                    minimum_clearance_m=min((m["min_gap_m"] for m in ev.moves), default=None),
                    paths=ev.moves if not ev.errors else [],
                )
            except Exhausted:
                record.update(budget=b.report())
        records.append(record)
    save(output, records)
    return records
