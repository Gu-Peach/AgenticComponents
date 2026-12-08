"""展开同类槽位组。有载具原点停位或已知固定料箱时，将局部槽位刚体变换到世界系。"""
import numpy as np
from scipy.spatial.transform import Rotation


def register_carrier_slots(scene, devices, points, groups):
    # 选用带有支承设备的载具原点停位，将槽位坐标从载具局部系换到世界系。
    """按载具及物料类别建立槽位组。对有支承设备的登记停位，把局部槽位旋转后加到该停位的载具原点。"""
    stops = {key: p["position_m"] for key, p in points.items()
             if p.get("reference") == "carrier_origin" and p.get("support_device") and p["frame"] == "scene_world_m"}
    for slot in scene["slots"]:
        name = slot["carrier"]
        key = name + "." + slot["slot_id"]
        local = points[key]
        if local["frame"] != "carrier_local_m":
            raise ValueError(f"Expected a carrier-local slot: {key}")
        tag = name + ":" + slot["category"]
        groups[tag].append(key)
        centers = dict(stops)
        if any(e["kind"] == "stationary_loaded_bin" for e in scene["environment"]):
            centers["initial"] = devices[name]["geometry"]["world_position"]
        rot = Rotation.from_quat(devices[name]["geometry"]["world_rotation"])
        for at, center in centers.items():
            ref = f"{key}@{at}"
            points[ref] = {**local, "frame": "scene_world_m", "position_m":
                (np.asarray(center) + rot.apply(local["position_m"])).tolist(), "method": "carrier_at_stop",
                "reference": local.get("reference", "slot_anchor"), "source": key, "anchor": at}
            groups[f"{tag}@{at}"].append(ref)
