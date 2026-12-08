"""矩形切件的闭合刀路。提取 GLB 顶面四角，按切割台位姿及刀尖离面距离生成世界坐标。"""
import numpy as np
from stage1.capture_views import accessor
from stage1.prepare_scene import SceneGeometry, read_model


def cutting_contours(env, source, manifest, devices, points, groups):
    """从每类切件最高表面选取四个不同角点，换算到切割工位并加上刀尖离面距离，返回按顺序闭合的点组。"""
    gltf, binary = read_model(source / manifest["model"], manifest["model_sha256"])
    geo = SceneGeometry(gltf)
    cut = env["gauges"]["cut"]
    parts = {b["category"] for b in env["bins"]}
    sheet_template, = [k for k, d in devices.items()
                       if d["contract"]["device_type"] == "workpiece" and k not in parts]
    bounds = devices[sheet_template]["geometry"]["bounds"]
    sheet_base = (np.array(bounds["min"]) + bounds["max"]) / 2
    sheet_base[1] = bounds["min"][1]
    motion = devices[env["laser"]]["contract"]["type_specific_contract"]["cutting"]
    for bin_spec in env["bins"]:
        part = bin_spec["category"]
        d = devices[part]
        top = d["geometry"]["bounds"]["max"][1]
        corners = []
        for idx in d["node_binding"]["owned_mesh_indices"]:
            world = np.array(geo.world(idx)).reshape(4, 4).T
            for prim in gltf["meshes"][geo.nodes[idx]["mesh"]]["primitives"]:
                vertices = accessor(gltf, binary, prim["attributes"]["POSITION"])
                xyz = vertices @ world[:3,:3].T + world[:3,3]
                for v in xyz[np.abs(xyz[:,1] - top) < 1e-4]:
                    if all(np.linalg.norm(v - other) >= 1e-4 for other in corners):
                        corners.append(v)
        if len(corners) != 4:
            raise ValueError(f"Expected four distinct top corners for {part}")
        center = np.mean(corners, axis=0)
        corners.sort(key=lambda p: np.arctan2(p[2]-center[2], p[0]-center[0]))
        group = f"{part}:cut_contour@{cut}"
        for i, corner in enumerate(corners):
            ref = f"{part}.corner{i+1}@{cut}"
            pos = points[cut]["position_m"] + (corner - sheet_base) + [0, motion["stand_off_m"], 0]
            points[ref] = {"owner": part, "frame": "scene_world_m", "source": f"{part}/owned_mesh_indices",
                           "anchor": cut, "method": "upper_face_contour", "position_m": pos.tolist(),
                           "reference": "laser_tip", "stand_off_m": motion["stand_off_m"]}
            groups[group].append(ref)
        groups[group].append(groups[group][0])  # 再引用一次起始角点，使刀路闭合。
