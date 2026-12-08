"""读取型号声明的抓取与加工帧。仅接受 material_local_m，保留工件局部坐标。"""


def register_material_frames(name, types, points):
    """用所属工件、帧类型和帧名组成引用键，使同名的抓取和加工接口可以分别选择。"""
    for kind in ("grasping", "process_points"):
        spec = types.get(kind, {})
        for key, frame in spec.get("frames", {}).items():
            if spec.get("frame_source") == "material_local_m" and "position_m" in frame:
                points[f"{name}/{kind}/{key}"] = {
                    **frame, "owner": name, "frame": "material_local_m", "method": "material_frame",
                    "source": f"{name}/contract/type_specific_contract/{kind}/frames/{key}"}
