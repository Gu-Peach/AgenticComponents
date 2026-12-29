"""Read GLB meshes; combine the authored transforms into a static GLB for planning.
The render/physics engine still consumes the untouched source assets.
"""

import struct
import json
import sys
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
from algorithms.contracts import APPS, require

# Reuse only the workbench's own static geometry and declarative compiler.
sys.path.insert(0, str(APPS / "scripts" / "lib"))
from scene_geometry import SceneGeometry


def read_glb(raw):
    require(
        len(raw) >= 20 and raw[:4] == b"glTF" and struct.unpack_from("<II", raw, 4) == (2, len(raw)),
        "GLB",
        "需要完整 GLB 2.0",
    )
    length, kind = struct.unpack_from("<II", raw, 12)
    require(kind == 0x4E4F534A and 20 + length <= len(raw), "GLB", "无效 GLB 清单")
    data = json.loads(raw[20 : 20 + length])
    require(
        not any(
            v.get("uri") and not str(v["uri"]).startswith("data:")
            for v in data.get("buffers", []) + data.get("images", [])
        ),
        "GLB",
        "模型引用了外部资源",
    )
    return data, memoryview(raw)[28 + length :]


def xyz(value, owner):
    vector = np.asarray(value, dtype=float)
    require(
        vector.shape == (3,) and np.all(np.isfinite(vector)),
        "POSE",
        f"{owner} 位姿缺少有限三维坐标",
        device=owner,
    )
    return vector


def matrix(value, owner):
    scale = xyz(value.get("scale", [1] * 3), owner)
    require((scale > 0).all(), "POSE", f"{owner} 缩放必须为正", device=owner)
    r = xyz(value.get("rotation", value.get("rotation_euler", [0] * 3)), owner)
    result = np.eye(4)
    result[:3, :3] = Rotation.from_euler("XYZ", r).as_matrix() @ np.diag(scale)
    result[:3, 3] = xyz(value.get("position", [0] * 3), owner)
    return result


def world(geom, index):
    return np.array(geom.world(index)).reshape(4, 4).T


def accessor(data, binary, index):
    a = data["accessors"][index]
    v = data["bufferViews"][a["bufferView"]]
    dtype = np.dtype({5126: "<f4", 5125: "<u4", 5123: "<u2", 5121: "u1"}[a["componentType"]])
    count = a["count"]
    dimensions = {"SCALAR": 1, "VEC3": 3}[a["type"]]
    offset = a.get("byteOffset", 0) + v.get("byteOffset", 0)
    stride = v.get("byteStride", dimensions * dtype.itemsize)
    require(
        0 < count <= 30000000
        and stride >= dimensions * dtype.itemsize
        and offset >= 0
        and v.get("buffer", 0) == 0,
        "GLB",
        "网格数据块超界",
    )
    return np.ndarray(
        (count, dimensions), dtype, buffer=binary, offset=offset, strides=(stride, dtype.itemsize)
    )


def triangles(gltf, binary, mesh):
    for p in gltf["meshes"][mesh]["primitives"]:
        if p.get("mode", 4) != 4:
            continue
        vertices = accessor(gltf, binary, p["attributes"]["POSITION"])
        indices = (
            accessor(gltf, binary, p["indices"]).reshape(-1) if "indices" in p else np.arange(len(vertices))
        )
        require(
            len(indices) % 3 == 0 and int(indices.max()) < len(vertices) and np.all(np.isfinite(vertices)),
            "GLB",
            "无效三角网格",
        )
        yield vertices, indices.reshape(-1, 3)


class StaticModel:
    def __init__(self):
        self.gltf = {
            "asset": {"version": "2.0", "generator": "Agentic Components"},
            "scene": 0,
            "scenes": [{"nodes": []}],
            "nodes": [],
            "meshes": [],
            "accessors": [],
            "bufferViews": [],
            "buffers": [],
        }
        self.binary = bytearray()
        self.geometry = {}

    def array(self, value, pos):
        data = value.astype("<f4" if pos else "<u4", copy=False).tobytes()
        accessor = {
            "componentType": 5126 if pos else 5125,
            "type": "VEC3" if pos else "SCALAR",
            "count": len(value) if pos else value.size,
            "bufferView": len(self.gltf["bufferViews"]),
        }
        if pos:
            accessor.update(min=value.min(axis=0).tolist(), max=value.max(axis=0).tolist())
        self.gltf["bufferViews"].append(
            {"buffer": 0, "byteOffset": len(self.binary), "byteLength": len(data)}
        )
        self.binary.extend(data)
        self.gltf["accessors"].append(accessor)
        return len(self.gltf["accessors"]) - 1

    def add(self, owner, raw, transform, key):
        nodes = self.gltf["nodes"]
        group = len(nodes)
        self.gltf["scenes"][0]["nodes"].append(group)
        children = []
        nodes.append({"name": owner, "matrix": transform.T.reshape(-1).tolist(), "children": children})
        origin = SceneGeometry(raw[0])
        roots = raw[0]["scenes"][raw[0].get("scene", 0)]["nodes"]
        index_map = {}
        for i in origin.meshes(roots):
            mesh = origin.nodes[i]["mesh"]
            cache_key = key, mesh
            if cache_key not in self.geometry:
                primitives = [
                    {"attributes": {"POSITION": self.array(v, True)}, "indices": self.array(f, False)}
                    for v, f in triangles(*raw, mesh)
                ]
                if not primitives:
                    continue
                require(len(self.binary) < 256 * 1024 * 1024, "GLB", "静态模型过大")
                self.geometry[cache_key] = len(self.gltf["meshes"])
                self.gltf["meshes"].append({"primitives": primitives})
            index_map[str(i)] = len(nodes)
            children.append(len(nodes))
            nodes.append(
                {
                    "mesh": self.geometry[cache_key],
                    "matrix": origin.world(i),
                    "name": owner + "/" + origin.nodes[i].get("name", str(i)),
                }
            )
        require(children, "GLB", f"{owner} 无可见几何", device=owner)
        return {
            "status": "bound",
            "node_indices": [group],
            "owned_mesh_indices": children,
            "source_to_scene": index_map,
        }

    def pack(self):
        self.gltf["buffers"] = [{"byteLength": len(self.binary)}]
        meta = json.dumps(self.gltf, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
        meta += b" " * (-len(meta) % 4)
        return (
            struct.pack("<4sIIII", b"glTF", 2, 28 + len(meta) + len(self.binary), len(meta), 0x4E4F534A)
            + meta
            + struct.pack("<II", len(self.binary), 0x004E4942)
            + self.binary
        )
