"""用关节采样和人员活动区域给出候选执行者排名，数值表示几何候选而非物理回放。"""

import numpy as np

from stage2.rules.motion.arm_workspace import SampledArm


def reachable_points(kind, device, locations, arm_span=None, *, probes=None):
    """返回每个可用工位的代价和证据，缺少机械臂运动学时显式报告。"""
    if not locations:
        return {}, None
    keys = list(locations)
    xyz = np.asarray([locations[k]["position"] for k in keys], float)
    if kind == "human_operator":
        sim = device["contract"]["type_specific_contract"].get("simulation", {})
        zone = sim.get("walk_zone", {})
        base = np.asarray(device["geometry"]["world_position"])
        result = {}
        for key, point in zip(keys, xyz):
            if isinstance(zone, dict) and "min" in zone and "max" in zone:
                if not np.all(
                    (point[[0, 2]] >= np.array(zone["min"])[[0, -1]])
                    & (point[[0, 2]] <= np.array(zone["max"])[[0, -1]])
                ):
                    continue
                evidence = "declared_walk_zone"
            else:
                if arm_span and np.linalg.norm(point - arm_span["shoulder"]) <= arm_span["length"] + 0.12:
                    evidence = "human_static_reach"
                elif device.get("parameters", {}).get("travel_speed_mps", 0) > 0:
                    evidence = "walk_zone_unverified"
                else:
                    continue
            result[key] = (float(np.linalg.norm((point - base)[[0, 2]])), evidence)
        return result, None if zone else "未发布人员活动区；需要走动的候选只按初态距离排名"
    try:
        arm = SampledArm(device, bins=5)
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        return {}, f"缺少可采样的臂运动学：{exc}"
    # 最近采样误差的尺度取自本臂工作空间，不以全场通用半径代替运动学。
    distances, _ = arm.tree.query(xyz)
    tolerance = max(arm.tolerance, arm.radius / 4)
    inside = np.all((xyz >= arm.box[0] - tolerance) & (xyz <= arm.box[1] + tolerance), axis=1)
    base_distance = np.linalg.norm(xyz - arm.base[:3, 3], axis=1)
    # 最近样本只用于选初值。虚拟停位和载具原点不等于最终 TCP，保留粗筛候选并降低排名。
    candidate = [i for i, pos in enumerate(xyz) if inside[i] and distances[i] <= tolerance]
    if not candidate:
        return {}, None
    errors, _ = arm.solve(xyz[candidate])
    result = {}
    for i, residual in zip(candidate, errors):
        k = keys[i]
        solved = residual <= arm.tolerance
        if probes is not None:
            probes[k] = {
                "sample_distance_m": round(float(distances[i]), 6),
                "ik_residual_m": round(float(residual), 6),
                "tolerance_m": arm.tolerance,
                "solved": bool(solved),
            }
        if not solved and locations[k]["role"] == "exit":
            continue
        score = float(base_distance[i] + min(distances[i], 0.25) * 0.2 + (0 if solved else 0.6))
        result[k] = (round(score, 5), "position_ik" if solved else "sampled_fk")
    return result, None
