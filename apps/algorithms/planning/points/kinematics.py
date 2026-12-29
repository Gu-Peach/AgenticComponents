"""Position IK over the calibrated, local hinge sequence. The runtime still verifies motion."""

import numpy as np
from scipy.spatial.transform import Rotation
from scipy.optimize import least_squares
from algorithms.contracts import require


class Workspace:
    def __init__(self, device):
        spec = device["contract"]["type_specific_contract"]
        joints = spec["urdf"]["joints"]
        self.axis = np.array([j["axis"] for j in joints])
        self.shift = np.array([j["rest_position"] for j in joints])
        self.turn = Rotation.from_quat([j["rest_quaternion"] for j in joints]).as_matrix()
        self.bounds = tuple(
            np.array([(j["limit"] or {"lower": -np.inf, "upper": np.inf})[k] for j in joints])
            for k in ("lower", "upper")
        )
        self.base = np.array(device["geometry"]["world_position"])
        self.frame = Rotation.from_quat(device["geometry"]["world_rotation"]).as_matrix()
        tool = spec["tooling"]
        self.tcp = np.array(tool["rest_position"]) + Rotation.from_quat(tool["rest_quaternion"]).apply(
            tool["tcp_local_frame"]["position"]
        )
        self.radius = sum(np.linalg.norm(v) for v in self.shift) + np.linalg.norm(self.tcp)

    def forward(self, q):
        x, rot = self.base, self.frame
        turns = Rotation.from_rotvec(q[:, None] * self.axis).as_matrix()
        pivots = []
        axes = []
        for i, shift in enumerate(self.shift):
            x = x + rot @ shift
            rot = rot @ self.turn[i]
            pivots.append(x)
            axes.append(rot @ self.axis[i])
            rot = rot @ turns[i]
        point = x + rot @ self.tcp
        return point, np.cross(axes, point - pivots).T

    def solve(self, target):
        if np.linalg.norm(self.base - target) > self.radius + 1e-4:
            return None
        seeds = [np.zeros(6), [1, 0.2, -0.6, 0, 0.7, 0], [-1, -0.6, 0.3, 0, -0.6, 0], [2, 0.6, -0.4, 0, 0, 0]]
        for start in seeds:
            sol = least_squares(
                lambda q: self.forward(q)[0] - target,
                np.clip(start, *self.bounds),
                jac=lambda q: self.forward(q)[1],
                bounds=self.bounds,
                max_nfev=56,
                gtol=1e-7,
            )
            err = float(np.linalg.norm(sol.fun))
            if err < 0.003:
                return {"joints": sol.x.tolist(), "tcp_error_m": err}
        return None

    def check(self, actor, target):
        record = self.solve(np.asarray(target))
        require(
            record,
            "TARGET_UNREACHABLE",
            actor + " 无法到达目标点，请检查臂展与安装位姿",
            device=actor,
            position_m=list(target),
        )
        return record
