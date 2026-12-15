"""仅在代理面缺少坡度或移动设备声明了活动区节点时读取 GLB 的实测几何。"""

import numpy as np

from stage1.prepare_scene import read_json, read_model, SceneGeometry
from stage1.capture_views import accessor


class MeshGeometry:
    def __init__(self, source, model_hash):
        self.source = source
        self.model_hash = model_hash
        self.geometry = None

    def load(self):
        if self.geometry is None:
            manifest = read_json(self.source / "scene.json")
            gltf, self.binary = read_model(self.source / manifest["model"], self.model_hash)
            self.geometry = SceneGeometry(gltf)
        return self.geometry

    def boxes(self, names):
        geo = self.load()
        return [geo.bounds(geo.meshes([geo.resolve(name)])) for name in names]

    def conveyor_boxes(self):
        """提取未独立编号的过渡辊段，保留 GLB 节点编号供二阶段复核。"""
        geo = self.load()
        boxes = []
        for index, node in enumerate(geo.nodes):
            name = node.get("name", "")
            if "$" in name or "conveyor" not in name.lower():
                continue
            meshes = geo.meshes([index])
            if meshes:
                boxes.append({"node": index, **geo.bounds(meshes)})
        return boxes

    def incline(self, belt, device):
        a, b = np.asarray(belt["entry"]), np.asarray(belt["exit"])
        bounds = device["geometry"]["bounds"]
        if abs(b[1] - a[1]) > 0.05 or bounds["max"][1] - a[1] < 0.30:
            return
        geo = self.load()
        pts = []
        for i in device["node_binding"]["owned_mesh_indices"]:
            mat = np.asarray(geo.world(i)).reshape(4, 4).T
            for prim in geo.gltf["meshes"][geo.nodes[i]["mesh"]]["primitives"]:
                if prim.get("mode", 4) != 4:
                    continue
                xyz = accessor(geo.gltf, self.binary, prim["attributes"]["POSITION"])
                pts.append(xyz @ mat[:3, :3].T + mat[:3, 3])
        if not pts:
            return
        pts = np.concatenate(pts)
        axis = (b - a)[[0, 2]]
        u = (pts[:, [0, 2]] - a[[0, 2]]) @ axis / (axis @ axis)
        heights = []
        for lo in (0, 0.2, 0.4, 0.6, 0.8):
            ys = pts[(u >= lo - 0.01) & (u <= lo + 0.21), 1]
            if not len(ys):
                return
            heights.append(float(np.median(ys)))
        rise = heights[-1] - heights[0]
        if abs(rise) < 0.3 or np.any(np.sign(rise) * np.diff(heights) < -0.12):
            return
        if abs(heights[0] - a[1]) <= abs(heights[-1] - b[1]):
            belt["exit"][1] += rise
        else:
            belt["entry"][1] -= rise
        belt["height_evidence"] = "glb_end_profile"
