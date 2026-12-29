"""Fixed orthographic engineering views rasterized from the frozen GLB triangles.
Only pixels remaining after the depth-ordered pass may receive a callout.
"""

from io import BytesIO
from functools import lru_cache
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from algorithms.contracts import digest, save, require
from .geometry import SceneGeometry, triangles, world

W, H = 720, 512
COLORS = {
    "conveyor": (78, 137, 168),
    "robot_arm": (221, 151, 69),
    "workpiece": (146, 115, 93),
    "workpiece_carrier": (146, 103, 66),
    "human_operator": (138, 118, 179),
    "rotary_table": (50, 149, 140),
    "machine_tool": (72, 160, 132),
}


@lru_cache
def font():
    try:
        return ImageFont.truetype("DejaVuSans.ttf", 13)
    except OSError:
        return ImageFont.load_default(size=13)


def meshes(scene):
    gltf, binary = scene.model
    geom = SceneGeometry(gltf)
    by_mesh = {}
    for index, d in enumerate(scene.devices.values(), 1):
        for m in d["node_binding"]["owned_mesh_indices"]:
            by_mesh[m] = index
        for slot in d.get("prefab", {}).get("slots", []):
            template = slot.get("material_template")
            if template in scene.devices:
                for m in slot.get("source_mesh_indices", []):
                    by_mesh[m] = list(scene.devices).index(template) + 1
    output = []
    roots = gltf["scenes"][gltf.get("scene", 0)]["nodes"]
    for node in geom.meshes(roots):
        tr = world(geom, node)
        for positions, faces in triangles(gltf, binary, geom.nodes[node]["mesh"]):
            v = positions @ tr[:3, :3].T + tr[:3, 3]
            output.append((v, faces, by_mesh.get(node, 0)))
    require(output, "MESH", "场景没有可投影的三角面")
    return output


def render(scene, labels, folder):
    shapes = meshes(scene)
    keys = list(scene.devices)
    result = []
    for view, axis in [("top", [0, 1, 0]), ("oblique", [1, 1.1, 1.35])]:
        eye = np.array(axis, dtype=float)
        eye /= np.linalg.norm(eye)
        right = np.array([1.0, 0, 0]) if view == "top" else np.cross([0.0, 1.0, 0.0], eye)
        right /= np.linalg.norm(right)
        basis = np.column_stack((right, np.cross(right, eye), eye))
        parts = [(v @ basis, f, k) for v, f, k in shapes]
        lo = np.min([v[:, :2].min(0) for v, _, _ in parts], 0)
        hi = np.max([v[:, :2].max(0) for v, _, _ in parts], 0)
        factor = float(min(np.array([W - 110, H - 104]) / np.maximum(hi - lo, 1e-6)))
        center = (hi + lo) * 0.5
        # Keep small fixtures; discard only triangles with sub-pixel projected area.
        batches = []
        for v, faces, owner in parts:
            xy = (v[:, :2] - center) * factor + np.array([W / 2, H / 2])
            uv = xy[faces]
            u, w = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
            area = np.abs(u[:, 0] * w[:, 1] - u[:, 1] * w[:, 0])
            keep = np.flatnonzero(area > 0.12)
            if not len(keep):
                continue
            visible = faces[keep]
            points = v[visible]
            normal = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
            light = 0.6 + 0.46 * np.abs(
                (normal @ np.array([0.25, -0.42, 0.88])) / np.maximum(np.linalg.norm(normal, axis=1), 1e-8)
            )
            batches.append(
                np.column_stack(
                    (points[:, :, 2].mean(1), np.full(len(keep), owner), light, uv[keep].reshape(-1, 6))
                )
            )
        require(batches, "MESH", "视图没有可见网格")
        a = np.vstack(batches)
        canvas = Image.new("RGB", (W, H), (241, 246, 249))
        ids = Image.new("I", (W, H))
        color = ImageDraw.Draw(canvas)
        raster = ImageDraw.Draw(ids)
        palette = [(164, 177, 184)] + [COLORS.get(scene.type(k), (106, 133, 150)) for k in keys]
        colors = {
            (i, step): tuple(round(x * step / 10) for x in p)
            for i, p in enumerate(palette)
            for step in range(6, 12)
        }
        a[:, 2] = np.round(a[:, 2] * 10)
        for _, n, light, *coords in a[a[:, 0].argsort()].astype(int).tolist():
            raster.polygon(coords, fill=n)
            color.polygon(coords, fill=colors[n, light])
        owners = np.asarray(ids)
        visible = []
        placements = []
        for index, k in enumerate(keys, 1):
            ys, xs = np.nonzero(owners == index)
            if not len(xs):
                continue
            at = np.argmin((ys - ys.mean()) ** 2 + (xs - xs.mean()) ** 2)
            x, y = int(xs[at]), int(ys[at])
            name = labels[k]
            tw = int(color.textlength(name, font=font())) + 10
            for dx, dy in [(9, -21), (-tw - 9, -21), (9, 4)] + [
                (dx, dy) for dy in range(-44, 100, 22) for dx in (12, -tw - 12, 45, -tw - 45)
            ]:
                xx = min(max(1, x + dx), W - tw - 1)
                yy = min(max(2, y + dy), H - 21)
                if all(
                    xx + tw + 2 < X or X + width + 2 < xx or abs(yy - Y) > 20 for X, Y, width in placements
                ):
                    break
            placements.append((xx, yy, tw))
            color.line((x, y, xx + tw / 2, yy + 9), fill="#22374a", width=1)
            color.ellipse((x - 2, y - 2, x + 2, y + 2), fill="white", outline="#203648")
            color.rounded_rectangle((xx, yy, xx + tw, yy + 18), radius=3, fill="#203648")
            color.text((xx + 5, yy + 1), name, font=font(), fill="white")
            visible.append({"instance_id": name, "anchor_px": [x, y], "visible_pixels": len(xs)})
        buf = BytesIO()
        canvas.save(buf, "PNG")
        png = buf.getvalue()
        save(folder / (view + ".png"), png)
        result.append(
            {
                "view": view,
                "image": view + ".png",
                "width": W,
                "height": H,
                "camera": {
                    "direction": (-eye).tolist(),
                    "basis": basis.tolist(),
                    "scale_px_per_m": factor,
                    "center": center.tolist(),
                },
                "sha256": digest(png),
                "visible": visible,
            }
        )
    return result
