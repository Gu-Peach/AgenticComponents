"""用正交相机渲染 Y 轴向上的静态车间。颜色图和实例编号图共享深度判定，用于将设备标签放在实际可见的网格上。"""
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont


WIDTH, HEIGHT = 1120, 730
VIEWS = {"top": (0, 1, 0), "oblique": (0.60, 0.23, 1)}


def accessor(gltf, binary, index):
    """按 glTF 的元素类型、偏移和步长，将内嵌缓冲区解释成 NumPy 数组视图。"""
    entry = gltf["accessors"][index]
    view = gltf["bufferViews"][entry["bufferView"]]
    if view["buffer"] != 0 or "sparse" in entry:
        raise ValueError("S01 capture requires dense, embedded mesh data")
    dtype = np.dtype({5126: "<f4", 5125: "<u4", 5123: "<u2", 5121: "u1"}[entry["componentType"]])
    components = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}[entry["type"]]
    start = view.get("byteOffset", 0) + entry.get("byteOffset", 0)
    return np.ndarray((entry["count"], components), dtype, binary, start,
                      (view.get("byteStride", components * dtype.itemsize), dtype.itemsize))


def material_colors(gltf, binary):
    """将材质基色和贴图平均色合成三角面的显示颜色，透明度过低的材质跳过绘制。"""
    colors = []
    for material in gltf["materials"]:
        pbr = material.get("pbrMetallicRoughness", {})
        rgba = pbr.get("baseColorFactor", [1, 1, 1, 1])
        color = np.array(rgba[:3]) ** (1 / 2.2)
        if "baseColorTexture" in pbr:
            texture = gltf["textures"][pbr["baseColorTexture"]["index"]]
            view = gltf["bufferViews"][gltf["images"][texture["source"]]["bufferView"]]
            start = view.get("byteOffset", 0)
            with Image.open(BytesIO(binary[start:start + view["byteLength"]])) as image:
                color *= np.asarray(image.convert("RGB").resize((1, 1), Image.Resampling.BOX))[0, 0] / 255
        # 跳过几乎透明的护罩，让后面的设备在观测图中可见。
        colors.append(None if rgba[3] < 0.2 else color * 255)
    return colors


def triangles(geometry, binary, owner_codes):
    """将网格顶点变换到世界系，按三角面返回坐标、明暗颜色和所属实例的数值编号。"""
    gltf = geometry.gltf
    colors = material_colors(gltf, binary)
    faces, shades, owners = [], [], []
    light = np.array([-0.32, 0.86, 0.39])
    for index in geometry.meshes(gltf["scenes"][gltf["scene"]]["nodes"]):
        node = geometry.nodes[index]
        world = np.array(geometry.world(index)).reshape(4, 4).T
        for prim in gltf["meshes"][node["mesh"]]["primitives"]:
            if prim.get("mode") == 1:
                continue  # CAD 轮廓线没有可写入深度和实例编号缓冲的面。
            if prim.get("mode", 4) != 4:
                raise ValueError("Unsupported glTF surface primitive")
            color = colors[prim["material"]]
            if color is None:
                continue
            local = accessor(gltf, binary, prim["attributes"]["POSITION"])
            xyz = local @ world[:3, :3].T + world[:3, 3]
            indices = accessor(gltf, binary, prim["indices"]).reshape(-1, 3)
            tri = xyz[indices]
            normals = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
            normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
            intensity = 0.48 + 0.52 * np.abs(normals @ light)
            faces.append(tri)
            shades.append(np.clip(intensity[:, None] * color, 0, 255).astype("uint8"))
            owners.append(np.full(len(tri), owner_codes.get(index, 0), dtype="int16"))
    return np.concatenate(faces), np.concatenate(shades), np.concatenate(owners)


def camera_projection(faces, direction):
    """根据观察方向建立相机基底，用网格投影范围确定取景中心和等比例缩放系数。"""
    forward = np.asarray(direction, dtype=float)
    forward /= np.linalg.norm(forward)
    up_hint = (0, 0, -1) if direction == (0, 1, 0) else (0, 1, 0)
    right = np.cross(up_hint, forward)
    right /= np.linalg.norm(right)
    basis = np.array([right, -np.cross(forward, right), forward]).T
    screen = faces @ basis
    xy = screen[:, :, :2]
    lo, hi = xy.min(axis=(0, 1)), xy.max(axis=(0, 1))
    scale = np.min((np.array([WIDTH, HEIGHT]) - [135, 165]) / np.maximum(hi - lo, 1e-9))
    return basis, (lo + hi) / 2, scale


def apply_projection(world, camera):
    """将世界坐标变换为像素位置和深度。点位叠图沿用渲染网格时的相机参数。"""
    basis, center, scale = camera
    screen = world @ basis
    xy = screen[..., :2]
    xy[:] = (xy - center) * scale + [WIDTH / 2, HEIGHT / 2]
    return screen


def project(faces, direction):
    """用当前观察方向自动取景，返回三角形顶点的屏幕位置和深度。"""
    return apply_projection(faces, camera_projection(faces, direction))


def rasterize(screen, colors, owners):
    """在每个像素中心用重心坐标检验覆盖与深度，同一个可见三角面决定颜色和实例编号。"""
    lo = screen[:, :, :2].min(axis=1)
    hi = screen[:, :, :2].max(axis=1)
    a, b, c = screen.transpose(1, 0, 2)
    ab, ac = b - a, c - a
    area = ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]
    valid = np.abs(area) > 1e-8
    rgb = np.full((HEIGHT, WIDTH, 3), [238, 242, 243], dtype="uint8")
    ids = np.zeros((HEIGHT, WIDTH), dtype="int16")
    tile = 20
    for y in range(0, HEIGHT, tile):
        rows = (lo[:, 1] < y + tile) & (hi[:, 1] >= y) & valid
        active = np.flatnonzero(rows)
        for x in range(0, WIDTH, tile):
            candidates = active[(lo[active, 0] < x + tile) & (hi[active, 0] >= x)]
            if not candidates.size:
                continue
            h, w = min(tile, HEIGHT - y), min(tile, WIDTH - x)
            yy, xx = np.mgrid[y:y+h, x:x+w].reshape(2, -1) + 0.5
            dx, dy = xx - a[candidates, 0, None], yy - a[candidates, 1, None]
            u = (dx * ac[candidates, 1, None] - dy * ac[candidates, 0, None]) / area[candidates, None]
            v = (dy * ab[candidates, 0, None] - dx * ab[candidates, 1, None]) / area[candidates, None]
            depth = a[candidates, 2, None] + u * ab[candidates, 2, None] + v * ac[candidates, 2, None]
            # 三角形外的像素不竞争深度。相机基底的第三轴指向观察者，较大的深度更靠前。
            depth[(u < 0) | (v < 0) | (u + v > 1)] = -np.inf
            pixel = np.arange(w * h)
            best = depth.argmax(axis=0)
            inside = np.isfinite(depth[best, pixel])
            winners = candidates[best[inside]]
            row, col = np.divmod(pixel[inside], w)
            rgb[y + row, x + col] = colors[winners]
            ids[y + row, x + col] = owners[winners]
    return rgb, ids


def font(size):
    """按可用性选择实例标签字体，找不到候选字体时采用 Pillow 默认字体。"""
    for name in ("DejaVuSans.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def label_font(size, bold=False):
    """为中文图例选择可用字库，标题可请求粗体。"""
    for name in (("msyhbd.ttc" if bold else "msyh.ttc"), "NotoSansCJK-Regular.ttc"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return font(size)


def visible_anchor(mask):
    """为实例选择靠近可见区域中位位置的实际像素，作为标签引线的端点。"""
    ys, xs = np.nonzero(mask)
    # U 形或部分遮挡的设备，其中位位置可能落在空处，因此从可见像素中选最近点。
    k = np.argmin((xs - np.median(xs)) ** 2 + (ys - np.median(ys)) ** 2)
    return int(xs[k]), int(ys[k])


def annotated_image(name, rgb, ids, names, instances, scene_id):
    """从实例编号图生成标签和图例，同时记录各实例的锚点像素及可见像素数。"""
    count = np.count_nonzero(np.unique(ids) > 0)
    rows = 9 if count <= 9 else 16
    columns = max(1, (count + rows - 1) // rows)
    canvas = Image.new("RGB", (WIDTH + 342 * columns, HEIGHT), "white")
    canvas.paste(Image.fromarray(rgb), (0, 0))
    draw = ImageDraw.Draw(canvas)
    ink, accent = "#183648", "#00796c"
    regular, small = font(19), font(16)
    draw.text((26, 21), f"{scene_id}   /   {name.upper()}", font=font(25), fill=ink)
    draw.text((WIDTH + 20, 28), "Visible scene nodes", font=font(22), fill=ink)
    boxes, visible = [], []
    for code, key in enumerate(names, 1):
        mask = ids == code
        if not np.any(mask):
            continue
        px, py = visible_anchor(mask)
        tw = int(draw.textlength(key, font=regular)) + 18
        choices = []
        for radius in (36, 62, 94, 124):
            for angle in np.arange(8) * np.pi / 4:
                left = max(2, min(WIDTH-tw-2, int(px + radius*np.cos(angle) - tw/2)))
                top = max(56, min(HEIGHT-30, int(py + radius*np.sin(angle) - 14)))
                box = (left, top, left+tw, top+28)
                occupied = any(left < r+4 and box[2] > l-4 and top < b+4 and box[3] > t-4
                               for l, t, r, b in boxes)
                fraction = np.count_nonzero(ids[top:top+28, left:left+tw]) / (28*tw)
                choices.append((int(occupied)*10000 + 150*fraction + radius/10, box))
        _, box = min(choices)
        boxes.append(box)
        end = (min(max(px, box[0]), box[2]), min(max(py, box[1]), box[3]))
        draw.line([(px, py), end], fill="#ffffff", width=4)
        draw.line([(px, py), end], fill=accent, width=2)
        draw.ellipse((px-3, py-3, px+3, py+3), fill=accent, outline="white")
        draw.rounded_rectangle(box, radius=5, fill=ink)
        draw.text((box[0]+9, box[1]+1), key, font=regular, fill="white")
        col, row = divmod(len(visible), rows)
        x = WIDTH + 20 + col * 342
        y = 85 + 69 * row if rows == 9 else 60 + 41 * row
        draw.text((x, y), f"{key}   {instances[key]['device_type']}", font=regular, fill=ink)
        label = instances[key]["node_name"]
        if draw.textlength(label, font=small) > 315:
            while draw.textlength(label + "…", font=small) > 315:
                label = label[:-1]
            label += "…"
        draw.text((x, y + (26 if rows == 9 else 21)), label, font=small, fill=accent)
        visible.append({"instance_id": key, "anchor_px": [px, py],
                        "visible_pixels": int(mask.sum())})
    return canvas, visible


def render_views(folder: Path, instances, geometry, binary, owners, scene_id):
    """对同一批世界系三角面依次渲染俯视图与斜视图，返回写入场景观测的视图元数据。"""
    owned_names = set(owners.values())
    names = [key for key in instances if key in owned_names]
    codes = {name: i for i, name in enumerate(names, 1)}
    faces, colors, ids = triangles(geometry, binary, {n: codes[k] for n, k in owners.items()})
    views = []
    for name, direction in VIEWS.items():
        rgb, visible_ids = rasterize(project(faces, direction), colors, ids)
        image, visible = annotated_image(name, rgb, visible_ids, names, instances, scene_id)
        filename = f"{name}.png"
        image.save(folder / filename)
        views.append({"view": name, "image": filename, "width": image.width, "height": image.height,
                      "camera_direction_from_target": direction, "visible": visible})
    return views
