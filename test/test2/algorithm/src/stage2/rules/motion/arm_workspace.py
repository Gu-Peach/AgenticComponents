"""机械臂正运动学与工作空间采样。用实例关节链和工具帧建立近邻索引，为位置逆解提供种子。"""
from .position_ik import solve_positions

import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation


def matrix(position, quaternion):
    """将三维平移和四元数转换成可串联的四阶齐次变换矩阵。"""
    result = np.eye(4)
    result[:3, :3] = Rotation.from_quat(quaternion).as_matrix()
    result[:3, 3] = position
    return result


class SampledArm:
    """保存一台机械臂的关节链、工具变换和采样索引。同一模型用于候选排序、IK 初值选择和回放时的正运动学对照。"""
    def __init__(self, device, bins=5):
        geometry = device["geometry"]
        spec = device["contract"]["type_specific_contract"]
        self.base = matrix(geometry["world_position"], geometry["world_rotation"])
        joints = spec["urdf"]["joints"]
        self.axes = np.asarray([j["axis"] for j in joints])
        self.rest = [matrix(j["rest_position"], j["rest_quaternion"]) for j in joints]
        tool = spec["tooling"]
        tcp = tool["tcp_local_frame"]
        self.tool = matrix(tool["rest_position"], tool["rest_quaternion"]) @ matrix(
            tcp["position"], tcp["rotation_quaternion"])
        self.tolerance = device["parameters"]["ik_position_tolerance_m"]
        self.lift = device["parameters"]["lift_height"]
        self.limits = np.array([[j["limit"]["lower"], j["limit"]["upper"]] if j["limit"]
                                else [-np.inf, np.inf] for j in joints])
        axes = [np.linspace(lo, hi, bins) if np.isfinite(lo)
                else (np.arange(bins) - bins//2) * (2*np.pi/bins) for lo, hi in self.limits]
        self.samples = np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1).reshape(-1, len(joints))
        positions = self.fk(self.samples)
        self.tree = cKDTree(positions)
        self.box = np.array([positions.min(axis=0), positions.max(axis=0)])
        self.center = positions.mean(axis=0)
        self.radius = float(np.linalg.norm(positions - self.center, axis=1).max())

    def fk(self, angles, jacobian=False):
        """批量计算各组关节角对应的世界系 TCP 位置。求雅可比时额外返回各关节对 TCP 位置的偏导。"""
        angles = np.atleast_2d(angles)
        transform = np.broadcast_to(self.base, (len(angles), 4, 4)).copy()
        pivots, axes = [], []
        for joint, (rest, axis) in enumerate(zip(self.rest, self.axes)):
            transform = transform @ rest
            rotation = transform[:, :3, :3]
            if jacobian:
                pivots.append(transform[:, :3, 3].copy())
                axes.append(rotation @ axis)
            transform[:, :3, :3] = rotation @ Rotation.from_rotvec(
                angles[:, joint, None] * axis).as_matrix()
        position = (transform @ self.tool)[:, :3, 3]
        if not jacobian:
            return position
        # 转动关节对 TCP 位置的导数等于世界系转轴与「关节枢轴到 TCP」向量的叉积。
        columns = np.cross(np.stack(axes, axis=1), position[:, None] - np.stack(pivots, axis=1))
        return position, columns.transpose(0, 2, 1)

    def summary(self):
        """导出工作空间的采样数、包围盒、球半径和零关节姿态下的 TCP，用于记录搜索条件。"""
        return {"frame": "scene_world_m", "samples": len(self.samples),
                "box_min_max_m": self.box.tolist(), "sphere_center_m": self.center.tolist(),
                "sphere_radius_m": self.radius, "rest_tcp_m": self.fk(np.zeros(6))[0].tolist(),
                "position_tolerance_m": self.tolerance}

    def rank(self, targets):
        """返回采样包围盒及包围球同时覆盖的目标数，以及目标到最近采样点的最大距离，用于停位排序。"""
        distances, _ = self.tree.query(targets)
        inside = ((targets >= self.box[0]) & (targets <= self.box[1])).all(axis=1)
        inside &= np.linalg.norm(targets - self.center, axis=1) <= self.radius
        return int(inside.sum()), float(distances.max())

    def solve(self, targets):
        """为每个 TCP 目标求位置逆解，返回最小残差和对应关节角。"""
        return solve_positions(self, targets)
