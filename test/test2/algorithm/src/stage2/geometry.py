"""统一记录工艺点、几何见证及求解预算。点位、约束和实际回放三类状态独立记录。"""

from collections import Counter
from math import isfinite
from time import perf_counter

import numpy as np


def xyz(values):
    coordinates = np.asarray(values, dtype=float)
    if coordinates.shape != (3,) or not np.isfinite(coordinates).all():
        raise ValueError(f"无效世界坐标 {values}")
    return np.round(coordinates, 9).tolist()


class Exhausted(RuntimeError):
    """达到已登记的时间或查询上限，允许提交之前的完整候选。"""


class Budget:
    def __init__(self, limits):
        self.limits = limits
        self.started = perf_counter()
        self.counts = Counter()
        self.first = None
        self.limit = None

    def elapsed(self):
        return perf_counter() - self.started

    def use(self, name, amount=1):
        if self.elapsed() >= self.limits["wall_seconds"]:
            self.limit = "wall_seconds"
        elif self.counts[name] + amount > self.limits[name]:
            self.limit = name
        if self.limit:
            raise Exhausted(self.limit)
        self.counts[name] += amount

    def report(self):
        return {
            "used": dict(self.counts),
            "elapsed_s": self.elapsed(),
            "first_feasible_s": self.first,
            "exhausted": self.limit,
            "checkpoints": {
                str(v): self.first is not None and self.first <= v for v in self.limits["checkpoint_seconds"]
            },
        }


class Evidence:
    """一个候选或一个连通子问题的见证；缺字段和已测冲突分别报告。"""

    def __init__(self):
        self.points = []
        self.moves = []
        self.checks = []
        self.errors = []
        self.notes = []
        self.bindings = []
        self.duration = 0.0

    def add(self, t, role, position, origin="derived", **detail):
        rec = {
            "id": t["id"] + "." + role + "." + str(len(self.points) + 1),
            "step": t["step"],
            "transition": t["id"],
            "actor": t["actor"],
            "subject": t["subject"],
            "role": role,
            "frame": "scene_world_m",
            "position_m": xyz(position),
            "origin": origin,
            **detail,
        }
        self.points.append(rec)
        return rec

    def check(self, t, kind, value, scale=1.0, **detail):
        if not isfinite(value) or not isfinite(scale) or scale <= 0:
            raise ValueError("约束余量和尺度必须有效")
        rec = {
            "step": t["step"],
            "transition": t["id"],
            "check": kind,
            "margin": float(value),
            "scale": float(scale),
            "passed": bool(value >= -1e-8),
            **detail,
        }
        self.checks.append(rec)
        if not rec["passed"]:
            self.errors.append(rec)
        return rec["passed"]

    def missing(self, t, reason):
        self.errors.append(
            {"step": t["step"], "transition": t["id"], "check": "missing_input", "reason": reason}
        )

    def motion(self, t, kind, path, **detail):
        self.moves.append(
            {
                "step": t["step"],
                "transition": t["id"],
                "actor": t["actor"],
                "subject": t["subject"],
                "kind": kind,
                "path_m": [xyz(x) for x in path],
                **detail,
            }
        )

    def merge(self, part):
        for name in ("points", "moves", "checks", "errors", "notes", "bindings"):
            getattr(self, name).extend(getattr(part, name))
        self.duration += part.duration

    def margin(self):
        return min((c["margin"] / c["scale"] for c in self.checks), default=0.0)

    def record(self):
        return {
            "points": self.points,
            "checks": self.checks,
            "errors": self.errors,
            "notes": list(dict.fromkeys(self.notes)),
            "injection": self.bindings,
            "geometry_feasible": not self.errors,
            "normalized_margin": self.margin(),
            "motion_estimate_s": self.duration,
        }


def segment_box_gap(a, b, minimum, maximum):
    """线段对 AABB 的最小有符号 L∞ 间距；负值为侵入。端点之外还需比较所有相交平面的折点。"""
    a, b = np.asarray(a), np.asarray(b)
    start = np.r_[minimum - a, a - maximum]
    slope = np.r_[a - b, b - a]
    i, j = np.triu_indices(6, 1)
    good = np.abs(slope[i] - slope[j]) > 1e-12
    i, j = i[good], j[good]
    t = (start[j] - start[i]) / (slope[i] - slope[j])
    u = np.r_[0.0, 1.0, t[(t > 0) & (t < 1)]]
    distances = (start[:, None] + slope[:, None] * u).max(axis=0)
    k = distances.argmin()
    return float(distances[k]), a + (b - a) * u[k]
