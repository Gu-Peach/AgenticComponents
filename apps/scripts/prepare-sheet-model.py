"""Build a lightweight browser GLB from a rigid CAD export (NumPy and Pillow required).

Batch only opaque sibling mesh leaves with identical transforms, vertex layouts
and materials. Keep the node table, part/joint boundaries and world bounds.
"""

from collections import defaultdict
from io import BytesIO
import json
import math
from pathlib import Path
import struct
from tempfile import NamedTemporaryFile

import numpy as np
from PIL import Image

from lib.scene_geometry import SceneGeometry, three_name


SCENE = Path(__file__).resolve().parents[1] / "public/scene/S17"
SOURCE = SCENE / "Laser cutting example Build v3/Laser cutting example Build v3.glb"
TARGET = SCENE / ".generated/laser-cell.glb"
TYPES = {5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
DIMS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}

# The r179 re-export lost the basis of these nodes when decomposing zero
# scales. Their local axes are aligned and the CAD rest scales are known.
CAD_EFFECT_SCALES = {
    "Laser_01On": (1, 1, 0),
    "Red_01Vn": (0, 0, 0),
    "Green_01Xn": (0, 0, 0),
    "Series_2_01an": (1, 1, 0),
    "Series_1_01bn": (1, 1, 0),
    "Series_2_01dn": (1, 1, 0),
    "Series_1_01en": (1, 1, 0),
    "Series_2_01jn": (1, 1, 0),
    "Series_1_01kn": (1, 1, 0),
}


def restore_exported_basis(node):
    matrix = node.get("matrix")
    if matrix is None or None not in matrix:
        return
    scale = CAD_EFFECT_SCALES.get(node.get("name"))
    if not (
        scale is not None
        and len(matrix) == 16
        and matrix[:12] == [None, None, None, 0] * 3
        and all(isinstance(v, (int, float)) and math.isfinite(v) for v in matrix[12:15])
        and matrix[15] == 1
    ):
        raise ValueError(f"Unknown invalid transform at {node.get('name')!r}")
    node.update(translation=matrix[12:15], scale=list(scale))
    del node["matrix"]


def strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for value in obj.values():
            yield from strings(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from strings(value)


def build(scene=SCENE, source=SOURCE, target=TARGET):
    raw = source.read_bytes()
    magic, version, total, size, tag = struct.unpack_from("<4sIIII", raw)
    if (magic, version, total, tag) != (b"glTF", 2, len(raw), 0x4E4F534A) or raw[
        24 + size : 28 + size
    ] != b"BIN\0":
        raise ValueError("Expected embedded GLB 2.0")
    doc = json.loads(raw[20 : 20 + size])
    if doc.get("animations") or doc.get("skins") or len(doc["buffers"]) != 1:
        raise ValueError("Expected a rigid, single-buffer CAD export")
    nodes, meshes = doc["nodes"], doc["meshes"]
    for node in nodes:
        restore_exported_basis(node)
    geometry = SceneGeometry(doc)
    binary = memoryview(raw)[28 + size :]
    out = bytearray()
    views, accessors, result_meshes = [], [], []
    referenced = set()
    for f in [scene / "scene.json", *(scene / "device").glob("*.json")]:
        referenced.update(strings(json.loads(f.read_bytes())))

    def array(index):
        a = doc["accessors"][index]
        v = doc["bufferViews"][a["bufferView"]]
        if a.get("sparse") or a.get("normalized") or v["buffer"] != 0:
            raise ValueError("Unexpected accessor encoding")
        dtype = np.dtype(TYPES[a["componentType"]])
        dim = DIMS[a["type"]]
        return np.ndarray(
            (a["count"], dim),
            dtype,
            buffer=binary,
            offset=v.get("byteOffset", 0) + a.get("byteOffset", 0),
            strides=(v.get("byteStride", dim * dtype.itemsize), dtype.itemsize),
        )

    def view(data, target=None):
        out.extend(b"\0" * (-len(out) % 4))
        item = {"buffer": 0, "byteOffset": len(out), "byteLength": len(data)}
        if target is not None:
            item["target"] = target
        out.extend(data)
        views.append(item)
        return len(views) - 1

    def accessor(data, component, kind):
        data = np.ascontiguousarray(data, dtype=TYPES[component])
        entry = {
            "bufferView": view(data.tobytes(), 34963 if kind == "SCALAR" else 34962),
            "componentType": component,
            "count": len(data),
            "type": kind,
            "min": data.min(axis=0).reshape(-1).tolist(),
            "max": data.max(axis=0).reshape(-1).tolist(),
        }
        accessors.append(entry)
        return len(accessors) - 1

    groups = defaultdict(list)
    prims = {}
    # In this export all mesh leaves are untransformed children of a geometry
    # node. A future different export must not silently change that assumption.
    for i, node in enumerate(nodes):
        if "mesh" not in node:
            continue
        mesh = meshes[node["mesh"]]
        if len(mesh["primitives"]) != 1 or any(
            k in node
            for k in ("matrix", "rotation", "translation", "scale", "children", "skin")
        ):
            raise ValueError(f"Unexpected mesh node layout at {i}")
        prim = prims[i] = mesh["primitives"][0]
        if set(prim) - {"attributes", "indices", "material", "mode"}:
            raise ValueError("Unexpected primitive extension")
        attrs = tuple(sorted(prim["attributes"]))
        if not set(attrs) <= {"POSITION", "NORMAL", "TEXCOORD_0"}:
            raise ValueError("Unexpected vertex layout")
        mode, material = prim.get("mode", 4), prim["material"]
        separate = (
            mode != 4
            or doc["materials"][material].get("alphaMode", "OPAQUE") != "OPAQUE"
            or node["name"] in referenced
            or three_name(node["name"]) in referenced
        )
        groups[
            (geometry.parents[i], material, mode, attrs, i if separate else None)
        ].append(i)

    def bounds_preserving(parent, ids):
        if len(ids) > 1:
            # The scene compiler transforms accessor AABBs to the world frame.
            # Rotated disjoint boxes can yield a larger AABB if merged.
            matrix = np.asarray(geometry.world(parent)).reshape(4, 4).T[:3, :3]
            bounds = [doc["accessors"][prims[i]["attributes"]["POSITION"]] for i in ids]
            lo = np.asarray([b["min"] for b in bounds])
            hi = np.asarray([b["max"] for b in bounds])

            def extent(a, b):
                center = (a + b) / 2 @ matrix.T
                half = (b - a) / 2 @ abs(matrix).T
                return np.min(center - half, axis=0), np.max(center + half, axis=0)

            original = extent(lo, hi)
            merged = extent(
                lo.min(axis=0, keepdims=True), hi.max(axis=0, keepdims=True)
            )
            if np.max(np.abs(np.subtract(original, merged))) > 1e-6:
                split = len(ids) // 2
                yield from bounds_preserving(parent, ids[:split])
                yield from bounds_preserving(parent, ids[split:])
                return
        yield ids

    for (parent, material, mode, attrs, _), group in groups.items():
        for ids in bounds_preserving(parent, group):
            blocks, indices, count = [], [], 0
            for i in ids:
                prim = prims[i]
                if any(
                    doc["accessors"][a]["componentType"] != 5126
                    for a in prim["attributes"].values()
                ):
                    raise ValueError("Unexpected non-float vertex data")
                vertices = np.concatenate(
                    [array(prim["attributes"][key]) for key in attrs], axis=1
                )
                blocks.append(vertices)
                original = array(prim["indices"]).reshape(-1).astype(np.uint32)
                if original.max() >= len(vertices):
                    raise ValueError("Invalid vertex index")
                indices.append(original + count)
                count += len(vertices)
            rows = np.ascontiguousarray(np.concatenate(blocks))
            # Only byte-identical complete vertices share an index. UV seams and
            # distinct normals at hard edges remain separate.
            keys = rows.view(np.dtype((np.void, rows.strides[0]))).reshape(-1)
            _, first, remap = np.unique(keys, return_index=True, return_inverse=True)
            order = np.argsort(first)
            to_local = np.empty(len(order), dtype=np.uint32)
            to_local[order] = np.arange(len(order))
            vertices = rows[first[order]]
            faces = to_local[remap.reshape(-1)[np.concatenate(indices)]]
            output_attrs, start = {}, 0
            for key in attrs:
                kind = doc["accessors"][prims[ids[0]]["attributes"][key]]["type"]
                end = start + DIMS[kind]
                output_attrs[key] = accessor(vertices[:, start:end], 5126, kind)
                start = end
            result = {
                "material": material,
                "mode": mode,
                "attributes": output_attrs,
                "indices": accessor(
                    faces[:, None], 5123 if len(vertices) < 65536 else 5125, "SCALAR"
                ),
            }
            nodes[ids[0]]["mesh"] = len(result_meshes)
            result_meshes.append(
                {"name": nodes[ids[0]]["name"], "primitives": [result]}
            )
            for i in ids[1:]:
                del nodes[i]["mesh"]

    for image in doc.get("images", []):
        old = doc["bufferViews"][image["bufferView"]]
        start = old.get("byteOffset", 0)
        data = binary[start : start + old["byteLength"]]
        if image["mimeType"] == "image/bmp":
            stream = BytesIO()
            with Image.open(BytesIO(data)) as bitmap:
                bitmap.save(stream, format="PNG", compress_level=9)
            data = stream.getvalue()
            image["mimeType"] = "image/png"
        image["bufferView"] = view(data)

    # Encode Assimp's collapsed diagonal effect transforms directly as TRS.
    # A zero scale is deliberate; the position (e.g. the cutting tip) still matters.
    for node in nodes:
        m = node.get("matrix")
        if (
            m
            and all(m[i] == 0 for i in (1, 2, 3, 4, 6, 7, 8, 9, 11))
            and m[15] == 1
            and 0 in (m[0], m[5], m[10])
        ):
            node.update(translation=m[12:15], scale=[m[0], m[5], m[10]])
            del node["matrix"]
    doc.update(
        meshes=result_meshes,
        accessors=accessors,
        bufferViews=views,
        buffers=[{"byteLength": len(out)}],
    )
    if "extensionsUsed" in doc:
        retained = [x for x in doc["extensionsUsed"] if x != "FB_ngon_encoding"]
        if retained:
            doc["extensionsUsed"] = retained
        else:
            del doc["extensionsUsed"]
    meta = json.dumps(
        doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode()
    meta += b" " * (-len(meta) % 4)
    out.extend(b"\0" * (-len(out) % 4))
    result = (
        struct.pack(
            "<4sIIII", b"glTF", 2, 28 + len(meta) + len(out), len(meta), 0x4E4F534A
        )
        + meta
        + struct.pack("<II", len(out), 0x004E4942)
        + out
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists() or target.read_bytes() != result:
        with NamedTemporaryFile(
            dir=target.parent, suffix=".glb.tmp", delete=False
        ) as stream:
            temporary = Path(stream.name)
        try:
            temporary.write_bytes(result)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
    print(
        f"{len(prims)} → {len(result_meshes)} primitives; {len(raw)} → {len(result)} bytes"
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Prepare the browser GLB from a rigid CAD scene.")
    parser.add_argument("--scene", choices=("S16", "S17"), default="S17")
    selected = parser.parse_args().scene
    if selected == "S17":
        build()
    else:
        folder = SCENE.parent / selected
        source = folder / "Final Palletizing and Packaging PM/Final Palletizing and Packaging PM.glb"
        build(folder, source, folder / ".generated/packaging-cell.glb")
