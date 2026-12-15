"""同域、同后端的四种生成策略。评分只用几何量，求解结束才允许验收器加载执行程序。"""

from collections import Counter
import numpy as np
from scipy.stats import qmc

from artifact_io import fingerprint
from .frames import decode, domains, endpoints, validate_anchors
from .geometry import Budget, Evidence, Exhausted
from .solvers.arm import arms_for, evaluate
from .solvers.contacts import tasks
from .solvers.carrier_storage import carrier_ledger, storage
from .solvers.linear_axes import solve_axes
from .solvers.agv import solve_agv

SCORE_CHECKS = {
    "domain",
    "transverse_support",
    "tcp_position",
    "tool_axis",
    "joint_clearance",
    "dual_arm_gap",
    "reach_reserve",
    "tool_sweep",
    "loaded_sweep",
    "axis_travel",
    "stroke",
    "agv_clearance",
    "fixture_pose",
    "payload_gap",
}


def margin(ev):
    """等式、计数及固定标定有自己的硬判定，不用恒为零的计数残差淹没候选之间的距离差。"""
    return min(
        (c["margin"] / c["scale"] for c in ev.checks if c["check"] in SCORE_CHECKS or not c["passed"]),
        default=1.0,
    )


def samples(space, method, seed, limit):
    """多维低差异序列只用于确定性引导。B2 独立均匀采样每个分量，随机数不参与数值求解。"""
    if not space:
        return [{}]
    low = np.concatenate([item["low"] for item in space.values()])
    high = np.concatenate([item["high"] for item in space.values()])
    n = len(low)

    def unpack(row):
        pos = 0
        values = {}
        for k, d in space.items():
            length = len(d["low"])
            values[k] = row[pos : pos + length].tolist()
            pos += length
        return values

    if method == "B2":
        unit = np.random.default_rng(seed).random((limit, n))
    else:
        mid = np.full(n, 0.5)
        if method == "B0":
            unit = [mid]
        elif n == 1:
            unit = sorted(np.linspace(0, 1, min(limit, 65))[:, None], key=lambda x: abs(x[0] - 0.5))
        else:
            seq = qmc.Halton(d=n, scramble=False).random(limit + 1)[1:]
            unit = [mid]
            # 坐标方向扰动用于定位冲突来源，再覆盖整个笛卡尔域。
            for shift in [0.125, -0.125, 0.25, -0.25, 0.375, -0.375]:
                for j in range(n):
                    if low[j] != high[j]:
                        unit.append(mid + np.eye(n)[j] * shift)
            unit.extend(seq[: limit - len(unit)])
    return [unpack(low + np.asarray(u) * (high - low)) for u in unit]


def rank(data, space, values, assignments, arms):
    """仅以能力排序，不将离散工作空间边界当作不可达的充分证据。"""
    anchors, rotations = decode(space, values)
    plans = tasks(data, data["operations"], assignments, anchors, rotations, Evidence())
    deficits = 0
    worst = 0.0
    nearest = 0.0
    n = 0
    for key, arm in arms.items():
        goals = np.array([p for t, path, _ in plans if t["actor"] == key for _, p in path])
        if not len(goals):
            continue
        hits, miss = arm.rank(goals)
        deficits += len(goals) - hits
        worst = max(worst, float(np.linalg.norm(goals - arm.shoulder, axis=1).max() / arm.max_reach))
        nearest = max(nearest, miss / arm.max_reach)
        n += len(goals)
    return (deficits / max(n, 1), worst + nearest)


def proposal(data, space, values, assignments, arms, base, budget, cache=None):
    budget.use("full_candidates")
    anchors, rotations = decode(space, values)
    ev = Evidence()
    ev.merge(base)
    validate_anchors(data, space, values, anchors, rotations, ev)
    ev.merge(endpoints(data, anchors))
    if cache is not None:
        # 仅互不共享机械臂的支撑变量可以分解；多臂共同停位或共同交接作为一个块检查。
        for group, operations in cache["groups"]:
            code = tuple((k, *values[k]) for k in group)
            if code not in cache["solved"]:
                cache["solved"][code] = evaluate(
                    data, operations, assignments, arms, anchors, rotations, budget
                )
            ev.merge(cache["solved"][code])
    else:
        ev.merge(evaluate(data, data["operations"], assignments, arms, anchors, rotations, budget))
    seen = {p["transition"] for p in ev.points}
    for t in data["operations"]:
        if t["id"] not in seen:
            ev.missing(t, "工步没有对应的落点")
    if not ev.errors and budget.first is None:
        budget.first = budget.elapsed()
    return ev


def partition(data, space):
    """按共享执行器合并变量。所有相关工步都留在同一块内，同时检查共同停位。"""
    blocks = {}
    for t in data["operations"]:
        actor = t["actor"]
        if data["devices"][actor]["kind"] != "robot_arm":
            continue
        variables = {k for k in (t["from_loc"], t["to_loc"]) if k in space}
        entry = blocks.setdefault(actor, (set(), []))
        entry[0].update(variables)
        entry[1].append(t)
    groups = []
    for variables, ops in blocks.values():
        keep = []
        for existing, steps in groups:
            if existing & variables:
                variables.update(existing)
                ops.extend(steps)
            else:
                keep.append((existing, steps))
        groups = keep + [(variables, ops)]
    return [(sorted(keys), ops) for keys, ops in groups]


def greedy(data, space, assignments, initial, arms, budget):
    """局部策略不看后继工件，接受第一个通过当前动作的值。完整复核失败后不回改。"""
    choice = {}
    first = initial[0]
    for key in space:
        operations = [
            t
            for t in data["operations"]
            if data["devices"][t["actor"]]["kind"] == "robot_arm" and key in (t["from_loc"], t["to_loc"])
        ]
        tried = set()
        for trial in initial:
            if tuple(trial[key]) in tried:
                continue
            tried.add(tuple(trial[key]))
            values = {**first, **choice, key: trial[key]}
            anchors, rotations = decode(space, values)
            f = evaluate(data, operations, assignments, arms, anchors, rotations, budget, local=True)
            if not f.errors:
                choice[key] = trial[key]
                break
        choice.setdefault(key, first[key])
    return choice


def public_candidate(ev, values, space, ordinal, stamp):
    if ev is None:
        return None
    points = ev.record()
    points["normalized_margin"] = margin(ev)
    points.update({"variables": values, "domains": space, "ordinal": ordinal, "motion": ev.moves})
    points["candidate_sha256"] = fingerprint([stamp, values, ev.bindings, ev.points, ev.moves])
    return points


def solve(data, config, method="Ours", seed=None, *, fixed=None, empty_only=False):
    """每次调用独立预处理、预算和缓存。几何失败仍保留最佳诊断候选及全场图所需的数据。"""
    if method not in {m["id"] for m in config["methods"]} or (method == "B2" and seed is None):
        raise ValueError("方法或种子不符合清单")
    budget = Budget(config["development_limits"])
    space = domains(data)
    base, assignments = carrier_ledger(data)
    storage(data, base)
    first = None
    best = None
    history = []
    arms = {}
    ordered_scores = {}
    backtracks = 0
    base_time = 0.0
    try:
        base.merge(solve_axes(data, assignments, budget))
        base.merge(solve_agv(data, budget, config["navigation_profiles"], empty_only))
        arms = arms_for(data)
        stream = (
            [fixed] if fixed is not None else samples(space, method, seed, budget.limits["full_candidates"])
        )
        groups = partition(data, space)
        cache = (
            {"groups": groups, "solved": {}}
            if len(groups) > 1 and all(block for block, _ in groups)
            else None
        )
        if method == "B1" and space and fixed is None:
            stream = [greedy(data, space, assignments, stream, arms, budget)]
        if method == "Ours" and space and fixed is None:
            ranked = sorted(
                [(rank(data, space, x, assignments, arms), j, x) for j, x in enumerate(stream)],
                key=lambda x: x[:2],
            )
            ordered_scores = {fingerprint(x): r for r, _, x in ranked}
            # 与 B1 同一个首候选。发生局部冲突后，优先保留已可行块并只替换受阻块。
            stream = [stream[0]] + [x for _, j, x in ranked if j]
        base_time = budget.elapsed()
        seen = set()
        pos = 0
        while pos < len(stream):
            values = stream[pos]
            pos += 1
            token = fingerprint(values)
            if token in seen:
                continue
            seen.add(token)
            ev = proposal(data, space, values, assignments, arms, base, budget, cache)
            score = margin(ev)
            idx = len(history) + 1
            record = {
                "ordinal": idx,
                "variables": values,
                "feasible": not ev.errors,
                "margin": score,
                "failed": dict(Counter(r["check"] for r in ev.errors)),
                "elapsed_s": budget.elapsed(),
                "counts": dict(budget.counts),
            }
            if token in ordered_scores:
                record["workspace_rank"] = ordered_scores[token]
            history.append(record)
            if first is None and not ev.errors:
                first = (ev, values, idx)
            merit = (not ev.errors, score, -len(ev.errors), -ev.duration)
            if best is None or merit > best[0]:
                best = (merit, ev, values, idx)
            if method == "Ours" and cache and pos < len(stream):
                trial = stream[pos]
                child = dict(values)
                scores = []
                for group, _ in groups:
                    part = cache["solved"][tuple((k, *values[k]) for k in group)]
                    scores.append((not part.errors, margin(part), group))
                _, _, weakest = min(scores)
                for k in weakest:
                    child[k] = trial[k]
                if fingerprint(child) not in seen and child != trial and (idx % 2 == 1 or not first):
                    stream.insert(pos, child)
            if ev.errors and method == "Ours" and pos < len(stream):
                backtracks += 1
    except Exhausted:
        pass
    stamp = [data["input_hashes"], data["change"]]
    selected = public_candidate(*best[1:3], space, best[3], stamp) if best is not None else None
    first_result = public_candidate(*first[:2], space, first[2], stamp) if first else None
    return {
        "schema": "geometry-submission/1",
        "method": method,
        "seed": seed,
        "scene": data["scene_id"],
        "variant": data["variant"],
        "change": data["change"],
        "hashes": data["input_hashes"],
        "budget": budget.report(),
        "preparation_s": base_time,
        "cache_hits": sum(a.hits for a in arms.values()),
        "backtracks": backtracks,
        "search": history,
        "candidate": selected,
        "first_feasible": first_result if method == "Ours" else None,
        "reviews": data["reviews"],
        "total_operations": len(data["operations"]),
        "geometry_feasible": bool(selected and selected["geometry_feasible"]),
    }
