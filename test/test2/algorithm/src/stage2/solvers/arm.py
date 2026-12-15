"""机械臂共享目标、逆解、连续关节轨迹与运动中的接近检查。"""

from collections import defaultdict
from itertools import combinations
import numpy as np
from scipy.spatial.distance import cdist

from ..collision import steer
from ..geometry import Evidence
from ..problem import axis
from .kinematics import CalibratedArm
from .contacts import tasks, UP


def arms_for(data):
    return {
        name: CalibratedArm(d)
        for name, d in data["devices"].items()
        if d["kind"] == "robot_arm" and any(t["actor"] == name for t in data["operations"])
    }


def goal_axes(path, meta):
    before = meta.get("start_axis", -UP)
    after = meta.get("end_axis", -UP)
    return np.array([before if tag in ("approach", "pick", "receive", "raise") else after for tag, _ in path])


def endpoints(data, arms, plans, budget, ev, representative=False):
    batches = defaultdict(list)
    for t, path, meta in plans:
        if representative and batches[t["actor"]]:
            continue
        batches[t["actor"]].append((t, path, meta))
    solved = []
    for key, items in batches.items():
        arm = arms[key]
        points = np.array([p for _, path, _ in items for tag, p in path])
        normals = np.concatenate([goal_axes(path, meta) for _, path, meta in items])
        rows = arm.solutions(points, normals, budget)
        paths = arm.choose(rows, np.zeros(arm.span))
        start = 0
        for t, path, meta in items:
            witness = paths[start : start + len(path)]
            start += len(path)
            q = np.array([item[0] for item in witness])
            # 第一关节旋转时第二关节的枢轴沿圆周运动。取距圆周最近的点，得到后续连杆
            # 即使完全伸直也不能突破的球壳上界。残差很小仍可能处于伸直的脆弱姿态。
            normal = arm.rest_axes[0]
            offset = arm.pivots[1] - arm.pivots[0]
            origin = arm.pivots[0] + normal * (normal @ offset)
            radius = np.linalg.norm(np.cross(normal, offset))
            reach = arm.max_reach - np.linalg.norm(offset)
            delta = np.array([p for _, p in path]) - origin
            distance = np.hypot(delta @ normal, np.linalg.norm(np.cross(delta, normal), axis=1) - radius)
            ev.check(
                t,
                "reach_reserve",
                float(reach - distance.max() + arm.tolerance),
                max(0.001, reach),
                actor=key,
                slots=meta.get("slots", []),
                max_span_m=float(reach),
            )
            for (role, pos), (angles, error, theta, rotation) in zip(path, witness):
                point = ev.add(
                    t,
                    role,
                    pos,
                    "ik",
                    q_rad=np.round(angles, 8).tolist(),
                    orientation_xyzw=np.round(rotation, 9).tolist(),
                    residual_m=error,
                    axis_error_rad=theta if arm.tool_axis is not None else None,
                    **meta
                )
                ev.check(
                    t,
                    "tcp_position",
                    arm.tolerance - error,
                    arm.tolerance,
                    point=point["id"],
                    role=role,
                    actor=key,
                    residual_m=error,
                    slots=meta.get("slots", []),
                )
                if arm.tool_axis is not None:
                    ev.check(
                        t,
                        "tool_axis",
                        arm.angular_tol - theta,
                        arm.angular_tol,
                        point=point["id"],
                        role=role,
                        actor=key,
                        angular_error_rad=theta,
                    )
            bounds = np.minimum(q - arm.limits[:, 0], arm.limits[:, 1] - q)
            if np.isfinite(bounds).any():
                ev.check(t, "joint_limit", bounds.min(), 1.0, actor=key)
            solved.append((t, path, meta, arm, q))
    return solved


def deck_envelopes(data):
    boxes = []
    for key, s in data["belts"].items():
        a, b = np.asarray(s["entry"]), np.asarray(s["exit"])
        tangent = axis(s)
        side = np.cross(UP, tangent)
        if abs(tangent[1]) > 0.02 or not np.isfinite(side).all():
            continue
        boxes.append(
            (
                key,
                (a + b) / 2,
                np.array([tangent, side, UP]),
                np.array([np.linalg.norm(b - a) / 2, s["width"] / 2, 0.035]),
            )
        )
    return boxes


def sweep(data, solved, budget, ev):
    boxes = deck_envelopes(data)
    parallel = defaultdict(list)
    previous = {}
    for t, path, meta, arm, q in solved:
        actor = t["actor"]
        q0 = previous.get(actor, np.zeros(arm.span))
        labels = ["previous"] + [name for name, _ in path]
        load = None
        if (
            "size_m" in meta
            and t["op"] in ("load_slot", "unload_slot", "transfer")
            and np.allclose(meta["start_axis"], -UP)
            and np.allclose(meta["end_axis"], -UP)
        ):
            size = np.array(meta["size_m"])
            offset = UP * (size[1] / 2 + (0.0 if t.get("grips") else 0.025))
            allowed = {data["locations"][r]["owner"] for r in (t["from_loc"], t["to_loc"])}
            load = (size, offset, allowed)
        joints, labels, checked = steer(arm, np.vstack((q0, q)), labels, boxes, budget, load)
        previous[actor] = joints[-1]
        p, ticks, nodes, radius, hits = [checked[k] for k in ("p", "ticks", "nodes", "radius", "hits")]
        if np.isfinite(checked["self_gap"]):
            ev.check(t, "joint_clearance", checked["self_gap"], 0.05, actor=actor)
        if hits:
            worst, obstacle, where = min(hits)
            ev.check(t, "tool_sweep", worst, 0.01, obstacle=obstacle, witness_m=where, actor=actor)
        if checked["cargo"]:
            worst, obstacle, where = checked["cargo"]
            ev.check(t, "payload_gap", worst, 0.01, obstacle=obstacle, witness_m=where, actor=actor)
        if meta.get("handoff") or t["op"] == "process_tool":
            for j, role in enumerate(labels[1:]):
                if role in ("give", "receive", "process"):
                    k = t["subject"], "handoff" if role != "process" else t["from_loc"]
                    parallel[k].append((actor, nodes[ticks[j + 1]], radius, t))
        duration = float(np.sum(np.abs(np.diff(joints, axis=0)).max(axis=1)) / arm.speed)
        ev.duration += duration
        ev.motion(
            t,
            "joint_path",
            p[ticks],
            joint_targets_rad=np.round(joints, 8).tolist(),
            phase=labels,
            duration_lower_bound_s=duration,
            max_joint_step_rad=0.09,
            samples=len(p),
            **meta
        )
    for peers in parallel.values():
        for (first, a, r, t), (second, b, s, _) in combinations(peers, 2):
            if first == second:
                continue
            budget.use("sweep_queries")
            gap = cdist(a, b).min() - r - s
            ev.check(t, "dual_arm_gap", gap, 0.02, actors=[first, second])
    if solved:
        ev.notes.append(
            "关节轨迹按每轴最多 0.09 rad 采样。检查非相邻关节代理、工具与带面以及共同操作时的臂间距离。完整网格、动力学和控制器轨迹需另行验证。"
        )


def evaluate(
    data, operations, assignments, arms, anchors, rotations, budget, representative=False, local=False
):
    ev = Evidence()
    plans = tasks(data, operations, assignments, anchors, rotations, ev)
    if not plans:
        return ev
    if local:
        plans = [p for p in plans if p[0]["id"] == plans[0][0]["id"]][:1]
    solved = endpoints(data, arms, plans, budget, ev, representative)
    if not ev.errors:
        sweep(data, solved, budget, ev)
    return ev
