"""批量位置与工具轴逆解。保留多组分支，按关节连续代价选路径，不依赖场景编号。"""

import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from ..rules.motion.arm_workspace import SampledArm


class CalibratedArm(SampledArm):
    """共用已有的关节标定和 FK。定向工具在最近邻初始化时同时考虑工具轴。"""

    def __init__(self, d):
        super().__init__({**d, "contract": {"type_specific_contract": d["spec"]}})
        self.device = d
        self.tool_axis = d["spec"]["tooling"].get("approach_axis_local")
        self.angular_tol = np.arccos(0.985)
        self.speed = d["parameters"]["joint_speed_rad_s"]
        self.iterations = min(d["parameters"]["ik_max_iterations"], 55)
        self.span = len(self.axes)
        self.oriented = None
        self.scale = 0.24
        if self.tool_axis is not None:
            self.tool_axis = np.array(self.tool_axis) / np.linalg.norm(self.tool_axis)
            xyz, normal, *_ = self.states(self.samples)
            self.oriented = cKDTree(np.c_[xyz, self.scale * normal])
        self.max_reach = sum(np.linalg.norm(j[:3, 3]) for j in self.rest[1:]) + np.linalg.norm(
            self.tool[:3, 3]
        )
        self.shoulder = (self.base @ self.rest[0])[:3, 3]
        _, _, piv, ax, _ = self.states(np.zeros((1, self.span)))
        self.pivots = piv[0]
        self.rest_axes = ax[0]
        self.serial_level = (
            self.span == 6
            and abs(ax[0, 4, 1]) > 0.999
            and np.linalg.norm(piv[0, 4] - piv[0, 5]) < 1e-5
            and abs(ax[0, 0, 1]) > 0.999
            and np.all(np.abs(ax[0, 1:4] @ ax[0, 1]) > 0.999)
        )
        self.counter_level = (
            self.span == 6
            and abs(ax[0, 5, 1]) > 0.999
            and np.all(np.abs(ax[0, 1:5] @ ax[0, 1]) > 0.999)
            and abs(ax[0, 1, 1]) < 1e-4
        )
        self.cache = {}
        self.hits = 0

    def states(self, angles):
        """返回工具世界位置、接近方向、关节枢轴、瞬时转轴和 TCP 旋转矩阵。"""
        n = len(angles)
        rot = np.broadcast_to(self.base[:3, :3], (n, 3, 3))
        pos = np.broadcast_to(self.base[:3, 3], (n, 3))
        pivots = []
        axes = []
        for j, (rest, axis) in enumerate(zip(self.rest, self.axes)):
            pos = pos + rot @ rest[:3, 3]
            rot = rot @ rest[:3, :3]
            pivots.append(pos)
            axes.append(rot @ axis)
            rot = rot @ Rotation.from_rotvec(angles[:, j, None] * axis).as_matrix()
        p = pos + rot @ self.tool[:3, 3]
        r = rot @ self.tool[:3, :3]
        normal = r @ self.tool_axis if self.tool_axis is not None else None
        return p, normal, np.stack(pivots, axis=1), np.stack(axes, axis=1), r

    def solutions(self, targets, axes, budget):
        # 缓存键包含目标法向。相同工具点跨槽复用，不跨方法、布局或种子复用。
        known = []
        missing = {}
        for p, axis in zip(targets, axes):
            key = tuple(np.round(p if self.tool_axis is None else np.r_[p, axis], 9))
            known.append(key)
            if key not in self.cache:
                missing[key] = True
        self.hits += len(known) - len(missing)
        if missing:
            q = np.asarray(list(missing))
            points = q[:, :3]
            normals = q[:, 3:] if self.oriented is not None else None
            values = self._inverse(points, normals, budget)
            self.cache.update(zip(missing, values))
        return [self.cache[k] for k in known]

    def level_seeds(self, points):
        """平面码垛机构的肘上和肘下两解。根据实测枢轴识别两类保持夹具水平的补偿链。"""
        base, shoulder, p2, p3, p4, _ = self.pivots
        tcp = self.fk(np.zeros(self.span))[0]
        radial = (shoulder - base) * [1, 0, 1]
        radial /= np.linalg.norm(radial)
        lower = p2 - shoulder
        upper = p4 - p3 if self.counter_level else p3 - p2
        tool = tcp - (p4 if self.counter_level else p3)
        toward = (points - base) * [1, 0, 1]
        yaw = np.arctan2(radial[2] * toward[:, 0] - radial[0] * toward[:, 2], toward @ radial)
        reach = np.linalg.norm(toward, axis=1) - (shoulder - base) @ radial - tool @ radial
        height = points[:, 1] - shoulder[1] - tool[1] - ((p3 - p2)[1] if self.counter_level else 0.0)
        a, b = np.linalg.norm(lower), np.linalg.norm(upper)
        span = np.maximum(np.hypot(reach, height), 1e-8)
        bend = np.arccos(np.clip((a * a + span * span - b * b) / (2 * a * span), -1, 1))
        out = []
        for sign in (1, -1):
            first = np.arctan2(height, reach) + sign * bend
            second = np.arctan2(height - a * np.sin(first), reach - a * np.cos(first))
            q2 = np.arctan2(lower[1], lower @ radial) - first
            q3 = np.arctan2(upper[1], upper @ radial) - second
            out.append(
                np.c_[yaw, q2, -q2, q3, -q3, -yaw]
                if self.counter_level
                else np.c_[yaw, q2, q3 - q2, -q3, yaw, yaw * 0]
            )
        return np.stack(out, axis=1)

    def _inverse(self, points, normals, budget):
        """四个近邻初值。绕真实工具轴的滚转自由，定向操作另验法向角度。"""
        seeds = 6
        budget.use("ik_targets", len(points) * seeds)
        if normals is None:
            _, idx = self.tree.query(points, k=seeds)
        else:
            _, idx = self.oriented.query(np.c_[points, self.scale * normals], k=seeds)
        candidates = self.samples[idx].copy()
        # 近邻容易给出相同肘向。补充零位和相反肘向，避免绕经肩部或在相邻槽间换支。
        candidates[:, 0] = 0.0
        candidates[:, 1] = self.samples[idx[:, 0]]
        candidates[:, 1, 2] += np.pi
        if self.serial_level or self.counter_level:
            candidates[:, :2] = self.level_seeds(points)
        q = np.clip(candidates.reshape(-1, self.span), self.limits[:, 0], self.limits[:, 1])
        goal = np.repeat(points, seeds, axis=0)
        desired = np.repeat(normals, seeds, axis=0) if normals is not None else None
        best = np.full(len(q), np.inf)
        witness = q.copy()
        pending = np.arange(len(q))
        for iteration in range(self.iterations + 1):
            if not len(pending):
                break
            current = q[pending]
            p, n, piv, ax, _ = self.states(current)
            delta = goal[pending] - p
            jac = np.cross(ax, p[:, None] - piv).transpose(0, 2, 1)
            metric = np.linalg.norm(delta, axis=1) / self.tolerance
            if desired is not None:
                dot = np.sum(n * desired[pending], axis=1)
                angle = np.arccos(np.clip(dot, -1, 1))
                metric = np.maximum(metric, angle / self.angular_tol)
                delta = np.c_[delta, (desired[pending] - n) * self.scale]
                jac = np.concatenate([jac, self.scale * np.cross(ax, n[:, None]).transpose(0, 2, 1)], axis=1)
            good = metric < best[pending]
            best[pending[good]] = metric[good]
            witness[pending[good]] = current[good]
            if iteration == self.iterations:
                break
            solved = np.repeat((best.reshape(-1, seeds) <= 0.95).any(axis=1), seeds)
            active = (metric > 0.2) & (~solved[pending] if iteration >= 11 else True)
            if not active.any():
                break
            j = jac[active]
            jt = j.transpose(0, 2, 1)
            # 奇异位形附近增加阻尼；裁剪步长后重新正解，不能用未裁剪的残差作证。
            rhs = delta[active, :, None]
            change = jt @ np.linalg.solve(j @ jt + 0.0001 * np.eye(j.shape[1]), rhs)
            pending = pending[active]
            q[pending] = np.clip(
                current[active] + np.clip(change[:, :, 0], -0.32, 0.32), self.limits[:, 0], self.limits[:, 1]
            )
        p, n, _, _, rot = self.states(witness)
        residual = np.linalg.norm(goal - p, axis=1)
        theta = (
            np.zeros(len(p)) if desired is None else np.arccos(np.clip(np.sum(n * desired, axis=1), -1, 1))
        )
        quats = Rotation.from_matrix(rot).as_quat()
        return list(
            zip(
                witness.reshape(-1, seeds, self.span),
                residual.reshape(-1, seeds),
                theta.reshape(-1, seeds),
                quats.reshape(-1, seeds, 4),
            )
        )

    def choose(self, rows, initial):
        """在所有合格 IK 分支间做动态规划。优先满足容差，其次使连续关节变化较小。"""
        previous = initial[None, :]
        costs = np.zeros(1)
        back = []
        for q, res, ang, _ in rows:
            delta = q[:, None] - previous[None, :]
            wrapped = (delta + np.pi) % (2 * np.pi) - np.pi
            valid = (previous[None, :] + wrapped >= self.limits[:, 0]) & (
                previous[None, :] + wrapped <= self.limits[:, 1]
            )
            turn = np.where(valid, wrapped, delta)
            score = costs[None, :] + np.linalg.norm(turn, axis=2)
            cost = np.maximum(res / self.tolerance, ang / self.angular_tol)
            penalty = (cost > 1) * 1.0e4 + np.maximum(cost - 1, 0) * 100 + 0.02 * cost
            costs = score.min(axis=1) + penalty
            back.append(score.argmin(axis=1))
            previous = q
        ids = []
        i = int(costs.argmin())
        for parents in reversed(back):
            ids.append(i)
            i = parents[i]
        path = []
        last = initial
        for row, j in zip(rows, reversed(ids)):
            q, res, angle, quat = (x[j] for x in row)
            near = last + (q - last + np.pi) % (2 * np.pi) - np.pi
            last = np.where((near >= self.limits[:, 0]) & (near <= self.limits[:, 1]), near, q)
            path.append((last, float(res), float(angle), quat))
        return path
