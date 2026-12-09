"""Rebuild the standalone GLBs in public/modles/scene-models.json (NumPy and Pillow)."""

import argparse
import copy
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import struct
from tempfile import NamedTemporaryFile

import numpy as np
from PIL import Image

from lib.scene_geometry import SceneGeometry, compose


PUBLIC = Path(__file__).resolve().parents[1] / "public"
MODELS = PUBLIC / "modles"
CATALOG = MODELS / "scene-models.json"
DTYPES = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
DIMS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
# These nested VC components draw simulation annotations on top of equipment.
# Only cut their own __Geometry__, since a process node can also parent a part.
ANNOTATION = re.compile(
    r"^(?:Process[ _](?:Node|Sink)|(?:From|To)[ _]Conveyor[ _]Process|Sink[ _]Process|"
    r"Cycle[ _]Time[ _]Calculator|PhysicsConverter|DummyGeo|SetTemplate|VC[ _]Logo)(?=[ _#\[]|$)", re.I
)

# Some scene bindings describe only the moving actuator or combine a deck with
# its parent. Select the independent CAD bodies used to build those machines.
ASSEMBLY_GEOMETRY = {
    ("S16", "Dispenser"): ("KES Pallet Dispenser [01Nn]", ["KES Pallet Dispenser [01Nn]"]),
    ("S16", "Wrap"): ("KES K-Force Stretch Wrap [01gn]", ["KES K-Force Stretch Wrap [01gn]"]),
    ("S16", "Turn"): ("KES Turntable Pallet Conveyor [02tn]", ["__Geometry__ [02mc]", "Gear [02un]"]),
    ("S16", "@KES 54 inch Roller Conveyor [02On]"): ("KES 54 inch Roller Conveyor [02On]", ["__Geometry__ [02Jc]"]),
    ("S18", "Return"): ("Shuttle Conveyor [01Hn]", ["__Geometry__ [01Bc]"]),
}
# In these exports the two faces of the inline-process target are mesh leaves
# in the conveyor's own geometry group, rather than a separate Process Node.
DOCK_SYMBOLS = {
    "S09": "Mesh_09Zg Mesh_09ag",
    "S15": "Mesh_0yqg Mesh_0yvg",
    "S16": "Mesh_0fVg Mesh_0fWg Mesh_0cVg Mesh_0cWg Mesh_0efg Mesh_0egg Mesh_0bUg Mesh_0bVg "
           "Mesh_2d2g Mesh_2d3g Mesh_0dWg Mesh_0dXg Mesh_0hMg Mesh_0hNg Mesh_0gVg Mesh_0gWg",
    "S18": "Mesh_0nKg Mesh_0nLg Mesh_0QNg Mesh_0QOg Mesh_0pbg Mesh_0pcg Mesh_0N4g Mesh_0N5g "
           "Mesh_0jfg Mesh_0jgg Mesh_0dMg Mesh_0dNg",
}


def read_json(path):
    return json.loads(path.read_bytes())


def matrix(values):
    return np.asarray(values, dtype=float).reshape(4, 4).T


class Scene:
    def __init__(self, folder, extra_parts=None):
        manifest = read_json(folder / "scene.json")
        raw = (folder / manifest["model"]).read_bytes()
        self.digest = hashlib.sha256(raw).hexdigest()
        if self.digest != manifest["model_sha256"]:
            raise ValueError(f"{folder.name}: scene GLB hash mismatch")
        magic, version, length, size, tag = struct.unpack_from("<4sIII4s", raw)
        end = 20 + size
        if (magic, version, length, tag) != (b"glTF", 2, len(raw), b"JSON"):
            raise ValueError("Expected GLB 2.0")
        if struct.unpack_from("<I4s", raw, end) != (len(raw) - end - 8, b"BIN\0"):
            raise ValueError("Expected an embedded binary chunk")
        self.doc = json.loads(raw[20:end])
        self.binary = memoryview(raw)[end + 8:]
        if len(self.doc["buffers"]) != 1 or self.doc.get("skins") or self.doc.get("animations"):
            raise ValueError("Expected a rigid, single-buffer CAD scene")
        self.geometry = SceneGeometry(self.doc)
        self.dock_symbols = {self.geometry.resolve(n) for n in DOCK_SYMBOLS.get(folder.name, "").split()}
        self.parts = {}
        for filename in manifest["devices"]:
            path = folder / filename
            device = read_json(path)
            kind = read_json(path.parent / device["contract_ref"])["device_type"]
            binding = device["node_binding"]
            if binding["status"] != "bound" or binding["model_sha256"] != self.digest:
                raise ValueError(f"{path}: stale or unresolved node binding")
            name = device["instance_id"]
            root, owned = ASSEMBLY_GEOMETRY.get(
                (folder.name, name), (binding["node"], binding.get("geometry_nodes", [binding["node"]]))
            )
            self.add_part(name, kind, root, owned)
            for slot in device.get("prefab", {}).get("slots", []):
                if "node" in slot:
                    self.add_part(name + "." + slot["id"], "workpiece", slot["node"], [slot["node"]])
        for name, kind in (extra_parts or {}).items():
            root, owned = ASSEMBLY_GEOMETRY.get((folder.name, name), (name[1:], [name[1:]]))
            self.add_part(name, kind, root, owned)

    def add_part(self, name, kind, root, owned):
        if name in self.parts:
            raise ValueError("Duplicate source: " + name)
        resolve = self.geometry.resolve
        self.parts[name] = (kind, resolve(root), [resolve(node) for node in owned])

    def array(self, index):
        acc = self.doc["accessors"][index]
        view = self.doc["bufferViews"][acc["bufferView"]]
        if view["buffer"] != 0 or "sparse" in acc:
            raise ValueError("Unsupported accessor encoding")
        dtype = np.dtype(DTYPES[acc["componentType"]])
        dim = DIMS[acc["type"]]
        return np.ndarray(
            (acc["count"], dim), dtype=dtype, buffer=self.binary,
            offset=view.get("byteOffset", 0) + acc.get("byteOffset", 0),
            strides=(view.get("byteStride", dim * dtype.itemsize), dtype.itemsize),
        )

    def selection(self, name):
        kind, root, owned = self.parts[name]
        nodes = self.geometry.nodes
        selected = set()
        # A CAD-only source can contain independently bound stock or equipment.
        other_roots = {r for _, r, _ in self.parts.values() if r != root} if name.startswith("@") else set()

        def visit(i):
            if i in selected or i in other_roots:
                return
            if nodes[i].get("name", "").startswith("__Geometry__") and i in self.geometry.parents:
                component = self.geometry.parents[i]
                if nodes[component].get("name", "").startswith("__Model__"):
                    component = self.geometry.parents.get(component, component)
                if component != root and ANNOTATION.match(nodes[component].get("name", "")):
                    return
            selected.add(i)
            for child in nodes[i].get("children", []):
                visit(child)

        for i in owned:
            visit(i)
        meshes = {i for i in selected if "mesh" in nodes[i]} - self.dock_symbols
        if not meshes:
            raise ValueError(f"{name}: no owned geometry")
        # Keep the joints between the root and each explicitly owned subtree.
        for i in owned:
            while i != root:
                i = self.geometry.parents[i]
                selected.add(i)

        world = matrix(self.geometry.world(root))[:3, :3]
        rest = np.eye(4)
        if kind in ("workpiece", "workpiece_carrier"):
            # Remove even the tumble of loose parts inside a bin. The Blender
            # scenes bake Y-up into the mesh, the other VC exports convert Z-up
            # on an ancestor. Preserve the authored physical scale in both.
            axes = np.eye(3) if "Blender" in self.doc["asset"].get("generator", "") else np.array(
                [[1, 0, 0], [0, 0, 1], [0, -1, 0]]
            )
            scales = np.linalg.norm(world, axis=0)
            if np.linalg.det(world) < 0:
                scales[0] *= -1
            rest[:3, :3] = axes * scales
        else:
            # Remove installation yaw while retaining model up, tilted tooling
            # and the unit conversion inherited from ancestors outside the cut.
            x, z = world[[0, 2], 0]
            length = np.hypot(x, z)
            if length < 1e-9:
                raise ValueError(f"{name}: no horizontal installation heading")
            c, s = x / length, z / length
            rest[:3, :3] = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]) @ world

        frames = {root: rest}

        def descend(i):
            for child in nodes[i].get("children", []):
                if child in selected:
                    frames[child] = frames[i] @ matrix(compose(nodes[child]))
                    descend(child)

        descend(root)
        return root, frames, meshes

    def positions(self, frames, meshes):
        for i in sorted(meshes):
            frame = frames[i]
            for prim in self.doc["meshes"][self.geometry.nodes[i]["mesh"]]["primitives"]:
                vertices = self.array(prim["attributes"]["POSITION"])
                yield vertices @ frame[:3, :3].T + frame[:3, 3]

    def export(self, name, model_id, finishes=None):
        root, frames, meshes = self.selection(name)
        lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
        for points in self.positions(frames, meshes):
            lo = np.minimum(lo, points.min(axis=0))
            hi = np.maximum(hi, points.max(axis=0))
        if not np.all(np.isfinite([lo, hi])):
            raise ValueError(f"{name}: invalid geometry")
        rest = frames[root].copy()
        rest[:3, 3] -= [(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2]
        indices = {i: j for j, i in enumerate(frames, start=1)}
        nodes = [{"name": model_id, "children": [indices[root]]}]
        resources = Resources(self)
        for i in frames:
            node = self.geometry.nodes[i].copy()
            if i == root:
                for field in ("translation", "rotation", "scale", "matrix"):
                    node.pop(field, None)
                node["matrix"] = rest.T.flatten().tolist()
            children = [indices[j] for j in node.pop("children", []) if j in frames]
            if children:
                node["children"] = children
            if i in meshes:
                node["mesh"] = resources.copy_index("meshes", node["mesh"])
            else:
                node.pop("mesh", None)
            nodes.append(node)
        doc = {
            "asset": {**self.doc["asset"], "generator": "AgenticComponents scene model extractor"},
            "scene": 0, "scenes": [{"nodes": [0]}], "nodes": nodes,
        }
        if finishes:
            # Sorting stock has one geometry with different real finishes.
            mappings = []
            for variant, source in enumerate(finishes.values()):
                _, _, surfaces = self.selection(source)
                materials = {
                    p["material"] for i in surfaces
                    for p in self.doc["meshes"][self.geometry.nodes[i]["mesh"]]["primitives"]
                }
                if len(materials) != 1:
                    raise ValueError(f"{source}: expected one stock finish")
                mappings.append({"material": resources.copy_index("materials", materials.pop()), "variants": [variant]})
            doc["extensions"] = {"KHR_materials_variants": {"variants": [{"name": k} for k in finishes]}}
            for mesh in resources.tables["meshes"]:
                for p in mesh["primitives"]:
                    p["extensions"] = {"KHR_materials_variants": {"mappings": mappings}}
            resources.extensions.add("KHR_materials_variants")
        doc.update(resources.tables)
        extensions = sorted(resources.extensions)
        if extensions:
            doc["extensionsUsed"] = extensions
        required = sorted(set(self.doc.get("extensionsRequired", [])) & set(extensions))
        if required:
            doc["extensionsRequired"] = required
        doc["buffers"] = [{"byteLength": len(resources.binary)}]
        meta = json.dumps(doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
        meta += b" " * (-len(meta) % 4)
        data = resources.binary
        data.extend(b"\0" * (-len(data) % 4))
        header = struct.pack("<4sIII4s", b"glTF", 2, 28 + len(meta) + len(data), len(meta), b"JSON")
        return header + meta + struct.pack("<I4s", len(data), b"BIN\0") + data, (hi - lo).round(6).tolist()


class Resources:
    """Copy only dependencies of the selected meshes and tightly pack their actual data."""
    def __init__(self, scene):
        self.scene = scene
        self.binary = bytearray()
        self.tables = {}
        self.indices = {}
        self.views = {}
        self.extensions = set()

    def view(self, data, target=None):
        key = (target, data)
        if key not in self.views:
            self.binary.extend(b"\0" * (-len(self.binary) % 4))
            view = {"buffer": 0, "byteOffset": len(self.binary), "byteLength": len(data)}
            if target is not None:
                view["target"] = target
            self.binary.extend(data)
            views = self.tables.setdefault("bufferViews", [])
            self.views[key] = len(views)
            views.append(view)
        return self.views[key]

    def material_textures(self, obj):
        for key, value in obj.items():
            if key == "extensions":
                self.extensions.update(value)
            if isinstance(value, dict):
                if key.endswith("Texture") and "index" in value:
                    value["index"] = self.copy_index("textures", value["index"])
                self.material_textures(value)

    def copy_index(self, table, index):
        key = (table, index)
        if key in self.indices:
            return self.indices[key]
        doc = self.scene.doc
        item = copy.deepcopy(doc[table][index])
        if table == "meshes":
            for p in item["primitives"]:
                if set(p) - {"attributes", "indices", "material", "mode"}:
                    raise ValueError("Unexpected CAD primitive fields")
                p["attributes"] = {k: self.copy_index("accessors", v) for k, v in p["attributes"].items()}
                p["indices"] = self.copy_index("accessors", p["indices"])
                p["material"] = self.copy_index("materials", p["material"])
        elif table == "accessors":
            view = doc["bufferViews"][item["bufferView"]]
            item["bufferView"] = self.view(self.scene.array(index).tobytes(), view.get("target"))
            item.pop("byteOffset", None)
        elif table == "materials":
            self.material_textures(item)
        elif table == "textures":
            item["source"] = self.copy_index("images", item["source"])
            if "sampler" in item:
                item["sampler"] = self.copy_index("samplers", item["sampler"])
        elif table == "images":
            view = doc["bufferViews"][item["bufferView"]]
            start = view.get("byteOffset", 0)
            data = bytes(self.scene.binary[start:start + view["byteLength"]])
            # Some VC exports label a PNG as BMP, others actually embed a BMP.
            # Emit glTF core image formats and preserve the decoded texels.
            with Image.open(BytesIO(data)) as im:
                if im.format in ("PNG", "JPEG"):
                    item["mimeType"] = Image.MIME[im.format]
                else:
                    png = BytesIO()
                    im.save(png, format="PNG")
                    data, item["mimeType"] = png.getvalue(), "image/png"
            if "name" in item and re.search(r"[/\\]", item["name"]):
                item["name"] = f"texture-{index}"
            item["bufferView"] = self.view(data)
        entries = self.tables.setdefault(table, [])
        self.indices[key] = len(entries)
        entries.append(item)
        return self.indices[key]


def publish(path, data, check):
    if path.is_file() and path.read_bytes() == data:
        return
    if check:
        raise ValueError(f"Missing or stale model: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            temporary = Path(temp.name)
            temp.write(data)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def build(check):
    catalog = read_json(CATALOG)
    kinds = read_json(PUBLIC.parent / "src/devices/catalog.json")["devices"]
    by_scene = {scene: {} for scene in catalog["scenes"]}
    files = set()
    for entry in catalog["entries"]:
        kind, slug = entry["deviceType"], entry["id"]
        if kind not in kinds or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
            raise ValueError(f"Invalid asset name: {kind}/{slug}")
        url = f"/modles/{kind}/{slug}.glb"
        if url in files or entry["modelUrl"] != url:
            raise ValueError(f"Invalid or duplicate model URL: {url}")
        files.add(url)
        for scene, names in entry["sources"].items():
            for name in names:
                if name in by_scene[scene]:
                    raise ValueError(f"Duplicate assignment: {scene}.{name}")
                by_scene[scene][name] = entry
        scene, name = entry["reference"].split(".", 1)
        if by_scene[scene].get(name) is not entry:
            raise ValueError(f"Unmapped reference: {entry['reference']}")

    for scene_id, entries in by_scene.items():
        if not re.fullmatch(r"S[0-9]{2}", scene_id):
            raise ValueError(f"Invalid scene ID: {scene_id}")
        extras = {k: v["deviceType"] for k, v in entries.items() if k.startswith("@")}
        scene = Scene(PUBLIC / "scene" / scene_id, extras)
        if scene.digest != catalog["scenes"][scene_id]:
            raise ValueError(f"{scene_id}: source changed; recheck model equivalences")
        # A curated library can omit scene devices. Every retained binding
        # must still resolve against the original scene and its ownership.
        unknown = entries.keys() - scene.parts.keys()
        if unknown:
            raise ValueError(f"{scene_id}: unknown sources: {unknown}")
        for name, entry in entries.items():
            kind = scene.parts[name][0]
            if entry["deviceType"] != ("workpiece" if kind == "workpiece_carrier" else kind):
                raise ValueError(f"{scene_id}.{name}: wrong category")
            if entry["reference"] != f"{scene_id}.{name}":
                continue
            finishes = entry.get("materialVariants", {})
            if not set(finishes.values()) <= set(entry["sources"][scene_id]):
                raise ValueError(f"{name}: finish outside the model's sources")
            raw, size = scene.export(name, entry["id"], finishes)
            digest = hashlib.sha256(raw).hexdigest()
            if check and (size != entry["sizeM"] or digest != entry["sha256"]):
                raise ValueError(f"{name}: index differs from source geometry")
            entry.update(sizeM=size, sha256=digest)
            publish(PUBLIC / entry["modelUrl"].lstrip("/"), raw, check)
    if not check:
        data = (json.dumps(catalog, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        publish(CATALOG, data, False)
    print(f"{len(files)} models, {len(by_scene)} scenes, {sum(map(len, by_scene.values()))} source bindings")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify all sources, GLBs, sizes and hashes without writing")
    build(parser.parse_args().check)
