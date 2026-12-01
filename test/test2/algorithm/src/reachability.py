"""Batched forward kinematics, EMOS-style workspace sampling and position IK for S01."""
import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation


def matrix(position, quaternion):
    result = np.eye(4)
    result[:3, :3] = Rotation.from_quat(quaternion).as_matrix()
    result[:3, 3] = position
    return result


class SampledArm:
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
        columns = np.cross(np.stack(axes, axis=1), position[:, None] - np.stack(pivots, axis=1))
        return position, columns.transpose(0, 2, 1)

    def summary(self):
        return {"frame": "scene_world_m", "samples": len(self.samples),
                "box_min_max_m": self.box.tolist(), "sphere_center_m": self.center.tolist(),
                "sphere_radius_m": self.radius, "rest_tcp_m": self.fk(np.zeros(6))[0].tolist(),
                "position_tolerance_m": self.tolerance}

    def rank(self, targets):
        distances, _ = self.tree.query(targets)
        inside = ((targets >= self.box[0]) & (targets <= self.box[1])).all(axis=1)
        inside &= np.linalg.norm(targets - self.center, axis=1) <= self.radius
        return int(inside.sum()), float(distances.max())

    def solve(self, targets):
        """Use several neighboring postures; retain a numerical witness for every target."""
        _, seeds = self.tree.query(targets, k=4)
        angles = self.samples[seeds].reshape(-1, 6).copy()
        wanted = np.repeat(targets, 4, axis=0)
        for _ in range(50):
            pos, jac = self.fk(angles, jacobian=True)
            residual = wanted - pos
            errors = np.linalg.norm(residual, axis=1).reshape(-1, 4)
            if np.all(errors.min(axis=1) <= self.tolerance):
                break
            active = np.repeat(errors.min(axis=1) > self.tolerance, 4)
            j = jac[active]
            jt = j.transpose(0, 2, 1)
            delta = jt @ np.linalg.solve(j @ jt + .0001*np.eye(3), residual[active, :, None])
            angles[active] = np.clip(angles[active] + np.clip(delta[:, :, 0], -.25, .25),
                                     self.limits[:, 0], self.limits[:, 1])
        errors = np.linalg.norm(wanted - self.fk(angles), axis=1).reshape(-1, 4)
        rows = np.arange(len(targets))
        best = errors.argmin(axis=1)
        return errors[rows, best], angles.reshape(-1, 4, 6)[rows, best]
