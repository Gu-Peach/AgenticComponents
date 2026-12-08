"""末端位置逆解。用工作空间近邻作四组初值，阻尼迭代并裁剪到关节限位，保留最小位置残差。"""
import numpy as np


def solve_positions(arm, targets):
    """用每个目标最近的四个采样构型作初值，迭代后按目标保留位置残差最小的一组关节角。"""
    _, seeds = arm.tree.query(targets, k=4)
    angles = arm.samples[seeds].reshape(-1, 6).copy()
    wanted = np.repeat(targets, 4, axis=0)
    for _ in range(50):
        pos, jac = arm.fk(angles, jacobian=True)
        residual = wanted - pos
        errors = np.linalg.norm(residual, axis=1).reshape(-1, 4)
        if np.all(errors.min(axis=1) <= arm.tolerance):
            break
        # 只要一个初值达到容差，该目标就已找到可行解。其余目标的四个初值继续迭代。
        active = np.repeat(errors.min(axis=1) > arm.tolerance, 4)
        j = jac[active]
        jt = j.transpose(0, 2, 1)
        delta = jt @ np.linalg.solve(j @ jt + .0001*np.eye(3), residual[active, :, None])
        angles[active] = np.clip(angles[active] + np.clip(delta[:, :, 0], -.25, .25),
                                 arm.limits[:, 0], arm.limits[:, 1])
    errors = np.linalg.norm(wanted - arm.fk(angles), axis=1).reshape(-1, 4)
    rows = np.arange(len(targets))
    best = errors.argmin(axis=1)
    return errors[rows, best], angles.reshape(-1, 4, 6)[rows, best]
