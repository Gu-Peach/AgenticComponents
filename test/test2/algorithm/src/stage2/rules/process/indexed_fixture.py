"""已知转轴、零位夹具点和工位角时，在世界系绕轴旋转夹具点，角度单位为度。"""
import numpy as np
from scipy.spatial.transform import Rotation


def register_indexed_fixture(name, d, types, points):
    # 分度位随夹具转动，旋转量采用目标工位角与零位角之差。
    """以转台轴心为原点，将零位夹具点按目标角与零位角的差旋转，登记各工位的世界系坐标。"""
    policy = types.get("indexing_policy", {})
    for ref, loc in d["locations"].items():
        if loc.get("reference") != "fixture_top_center_at_home" or "stations_deg" not in policy:
            continue
        origin = np.array(d["geometry"]["world_position"])
        delta = np.array(loc["position"]) - origin
        axis = np.array(types["simulation"]["axis_world"], dtype=float)
        axis /= np.linalg.norm(axis)
        for angle in policy["stations_deg"]:
            q = Rotation.from_rotvec(axis * np.deg2rad(angle - policy["home_deg"]))
            points[f"{ref}@{angle}deg"] = {"owner": name, "frame": "scene_world_m",
                "position_m": (origin + q.apply(delta)).tolist(), "reference": "fixture_top_center",
                "angle_deg": angle, "method": "indexed_fixture", "source": ref}
