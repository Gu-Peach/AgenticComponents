"""对已选货位/接驳点求轨道投影、相对基座升降高度和行程判据。带载碰撞由工作台回放另验。"""
import numpy as np
from scipy.spatial.transform import Rotation


def warehouse_targets(scene, bundle, plan, bindings, points, labels=None):
    """仅处理当前路线中成对出现的挂载轨道与升降台，按其允许接驳的位置生成轴目标和行程检查结果。"""
    if bundle.get("runtime_profile") != "warehouse.virtual-linear@1":
        return []
    devices = {d["instance_id"]: d for d in bundle["devices"]}
    if labels:
        devices = {alias: devices[source] for source, alias in labels.entities.items()}
    routes = {s["id"]: s["devices"] for s in plan["routes"]}
    targets = []
    for link in scene["connections"]:
        ends = {link[k]["role"]: link[k]["instanceId"] for k in ("a", "b")}
        rail, lift = (next((k for k in ends.values() if devices[k]["contract"]["device_type"] == kind), None)
                      for kind in ("linear_rail", "lift_table"))
        if not (rail and lift):
            continue
        rail_sim, lift_sim = [devices[k]["contract"]["type_specific_contract"]["simulation"] for k in (rail, lift)]
        axis = Rotation.from_quat(rail_sim["root_rotation"]).apply(rail_sim["axis_local"])
        axis /= np.linalg.norm(axis)
        platform = lift_sim["platform_geometry"]
        anchor = platform["world_position"] + Rotation.from_quat(platform["world_rotation"]).apply(lift_sim["anchor_local_m"])
        docks = {labels.ref(key) if labels else key for transfer in devices[lift]["transfer_routes"]
                 for side in ("sources", "targets") for key in transfer[side]}
        for seg in bindings:
            if not {rail, lift}.issubset(routes[seg["route"]]):
                continue
            names = dict.fromkeys(k for use in seg["uses"] for k in use["point_ids"])
            for key in names:
                point = points[key]
                if key not in docks or point["owner"] == lift:
                    continue
                delta = np.asarray(point["position_m"]) - anchor
                s = float(delta @ axis)
                # h 是相对升降基座的指令高度，delta[1] 是从平台原位出发的位移，轴行程按后者检查。
                h = point["position_m"][1] - devices[lift]["geometry"]["world_position"][1]
                targets.append({"route": seg["route"], "point": key, "rail": rail, "lift": lift,
                    "rail_position_m": s, "lift_height_from_base_m": h, "lift_displacement_m": delta[1],
                    "within_axis_limits": bool(rail_sim["limits_m"][0] <= s <= rail_sim["limits_m"][1] and
                                               lift_sim["limits_m"][0] <= delta[1] <= lift_sim["limits_m"][1])})
    return targets
