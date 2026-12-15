"""关节空间插值和局部避障。工艺端点和机械臂分工固定，绕行只改变两次操作之间的运动。"""

import numpy as np

from .geometry import xyz


def sample_path(q, step=0.09):
    diff = np.diff(q, axis=0)
    counts = np.maximum(1, np.ceil(np.abs(diff).max(axis=1) / step).astype(int))
    index = np.repeat(np.arange(len(counts)), counts)
    begin = np.r_[0, counts.cumsum()]
    values = q[index] + diff[index] * ((np.arange(len(index)) - begin[index]) / counts[index])[:, None]
    return np.vstack((values, q[-1])), begin


def audit(arm, joints, boxes, budget, labels, load):
    values, ticks = sample_path(joints)
    p, _, pivots, _, _ = arm.states(values)
    steps = len(joints) - 1
    proxy = np.asarray(arm.device["spec"].get("gripper", {}).get("tool_size_m", [0.025] * 3))
    radius = float(min(proxy.min() / 2, 0.025))
    nodes = np.concatenate((pivots, p[:, None]), axis=1)
    pairs = np.triu_indices(nodes.shape[1], 3)
    budget.use("sweep_queries", len(pairs[0]) * steps)
    gap = np.linalg.norm(nodes[:, pairs[0]] - nodes[:, pairs[1]], axis=2) - 2 * radius
    # 合并运动链中物理上共用的枢轴。近邻关节组的几何重叠不是自碰。
    gap[:, gap.max(axis=0) < -2 * radius + 1.0e-6] = np.inf
    minimum = gap.min(axis=1)
    hits = []
    cargo_gap = None
    low, high = p.min(axis=0) - radius, p.max(axis=0) + radius
    for key, mid, basis, extent in boxes:
        bounds = np.abs(basis.T) @ extent
        if np.any(high < mid - bounds) or np.any(low > mid + bounds):
            continue
        budget.use("sweep_queries", steps)
        local = (p - mid) @ basis.T
        local[:, 2] += 0.035
        clearance = np.max(np.abs(local) - extent, axis=1) - radius
        at = int(clearance.argmin())
        if clearance[at] < 0:
            hits.append((float(clearance[at]), key, xyz(p[at])))
        minimum = np.minimum(minimum, clearance)
    if load is not None:
        # 以水平载荷包围盒复核运动弧的扫掠，仅排除允许接触的取放支承。姿态随动工装另由运行时取证。
        size, offset, allowed = load
        a = ticks[labels.index("pick")]
        b = ticks[labels.index("release")]
        moving = p[a : b + 1] - offset
        for key, mid, basis, extent in boxes:
            if key in allowed:
                continue
            expanded = extent + np.abs(basis) @ (size / 2)
            broad = np.abs(basis.T) @ expanded
            if np.any(moving.max(axis=0) < mid - broad) or np.any(moving.min(axis=0) > mid + broad):
                continue
            budget.use("sweep_queries", labels.index("release") - labels.index("pick"))
            local = (moving - mid) @ basis.T
            local[:, 2] += 0.035
            m = np.max(np.abs(local) - expanded, axis=1) + 0.003
            idx = int(m.argmin())
            if cargo_gap is None or m[idx] < cargo_gap[0]:
                cargo_gap = float(m[idx]), key, xyz(moving[idx])
            minimum[a : b + 1] = np.minimum(minimum[a : b + 1], m)
    k = int(minimum.argmin())
    return {
        "p": p,
        "ticks": ticks,
        "nodes": nodes,
        "radius": radius,
        "hits": hits,
        "self_gap": float(gap.min()),
        "cargo": cargo_gap,
        "gap": float(minimum[k]),
        "segment": min(steps - 1, int(np.searchsorted(ticks, k, side="right") - 1)),
    }


def steer(arm, joints, labels, boxes, budget, load=None):
    """先试最短插值。若在两点间受阻，在上方找绕行点，再试未限位转轴的等价旋转。"""
    state = audit(arm, joints, boxes, budget, labels, load)
    for _ in range(3):
        if state["gap"] >= -1e-8:
            break
        k = state["segment"]
        a, b = joints[k : k + 2]
        if np.max(np.abs(a - b)) < 1.0e-5:
            break
        begin, end = state["p"][state["ticks"][[k, k + 1]]]
        middle = (begin + end) / 2
        middle[1] = max(begin[1], end[1]) + 0.08
        rows = arm.solutions(np.array([middle]), np.array([[0.0, -1.0, 0.0]]), budget)[0]
        options = []
        for w, err, angle in zip(*rows[:3]):
            if err > arm.tolerance or angle > arm.angular_tol:
                continue
            near = a + (w - a + np.pi) % (2 * np.pi) - np.pi
            if (near < arm.limits[:, 0]).any() or (near > arm.limits[:, 1]).any():
                continue
            options.append(
                (np.insert(joints, k + 1, near, axis=0), labels[: k + 1] + ["via"] + labels[k + 1 :])
            )
        # 对无限转轴可选择同一目标的等价关节构型，通过不同绕向避开折叠奇异点。
        for j in np.argsort(-np.abs(a - b)):
            if np.isfinite(arm.limits[j]).any() or abs(b[j] - a[j]) < 0.1:
                continue
            alt = joints.copy()
            alt[k + 1 :, j] -= np.sign(b[j] - a[j]) * 2 * np.pi
            options.append((alt, labels))
        best = None
        for alt, marks in sorted(options, key=lambda x: np.linalg.norm(np.diff(x[0], axis=0), axis=1).sum()):
            check = audit(arm, alt, boxes, budget, marks, load)
            if check["gap"] > state["gap"] + 1.0e-6 and (not best or check["gap"] > best[2]["gap"]):
                best = alt, marks, check
            if check["gap"] >= 0:
                break
        if not best:
            break
        joints, labels, state = best
    return joints, labels, state
