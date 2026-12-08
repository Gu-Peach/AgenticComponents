"""以交接中点和指定姿态放置一对抓取帧。必须有两个已标定端点，输出双方世界系抓取位置。"""
import numpy as np
from scipy.spatial.transform import Rotation


def register_handoff(devices, points):
    # 先找到以两抓点中点为参考的位置，再用工件姿态展开两端锚点。
    """将两个局部抓取点相对其中点的偏移按交接姿态旋转，再加到给定的世界系交接中点。"""
    for ref, point in list(points.items()):
        pose = point.get("material_pose", {})
        if pose.get("reference") != "grasp_frame_midpoint":
            continue
        for name in devices:
            pair = [k for k, p in points.items() if k.startswith(name + "/grasping/")
                    and p["method"] == "material_frame"]
            if len(pair) != 2:
                continue
            coords = np.array([points[k]["position_m"] for k in pair])
            offsets = Rotation.from_quat(pose["orientation_quaternion"]).apply(coords - coords.mean(axis=0))
            for key, offset in zip(pair, offsets):
                points[f"{key}@{ref}"] = {"owner": name, "frame": "scene_world_m", "source": key,
                    "anchor": ref, "method": "oriented_grasp_pair", "position_m":
                    (point["position_m"] + offset).tolist(), "reference": "material_grasp_anchor"}
