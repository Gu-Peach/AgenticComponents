"""为跨场景点表生成俯视、斜视和主路线图。世界系点投影到模型上，局部系点在索引中按所属物体列出。"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageDraw
from dataset_versions import result_dataset
from entity_labels import dataset_labels

from stage1.capture_views import HEIGHT, WIDTH, VIEWS, apply_projection, camera_projection, rasterize, triangles
from stage1.prepare_scene import SceneGeometry, read_json, read_model
from .main_route_views import draw_main_route, flow_selection, layout_camera
from .point_views import INK, PALETTE, cluster_marks, draw_numbered_marks, label_font


def point_camera(faces, direction, world):
    """按世界系点的范围取景并限制放大倍率，保留周边设备作为位置参照。"""
    basis, center, scale = camera_projection(faces, direction)
    if not world:
        return basis, center, scale
    xy = np.array([p["position_m"] for p in world]) @ basis[:, :2]
    lo, hi = xy.min(axis=0), xy.max(axis=0)
    # 取景覆盖所有所选世界系点，同时限制放大倍率，以便保留周围设备。
    fit = np.min(np.array([WIDTH-180, HEIGHT-155]) / np.maximum(hi-lo, 1e-8))
    return basis, (lo+hi)/2, min(2.2*scale, fit)


def draw_overview(path, title, view, rgb, world, local_count, camera):
    """给同一投影下的点组编号，返回点 ID 到本视角图号的映射。"""
    groups = cluster_marks(world, camera)
    face, detail = label_font(16), label_font(14)
    drawing = Image.fromarray(rgb)
    marks = draw_numbered_marks(ImageDraw.Draw(drawing), groups, detail)
    cols = max(1, (len(groups) + 26) // 27)
    rows = (len(groups) + cols - 1) // cols
    col_width = 270 if cols > 1 else 348
    sheet = Image.new("RGB", (WIDTH+24+col_width*cols, HEIGHT+79), "white")
    sheet.paste(drawing, (0, 79))
    draw = ImageDraw.Draw(sheet)
    draw.text((22, 7), title, font=label_font(27, True), fill=INK)
    view_name = "俯视" if view == "top" else "斜视"
    draw.text((24, 47), f"第二阶段 · 工艺点{view_name}　　{len(world)} 个世界系点　·　{local_count} 个局部系点见索引",
              font=face, fill="#506674")
    draw.text((WIDTH+17, 17), "图上编号", font=label_font(22, True), fill=INK)
    draw.text((WIDTH+18, 53), "重合点共用编号，完整 ID 见截图索引", font=detail, fill="#506674")
    line_height = min(34, (HEIGHT-73)//max(rows, 1))
    for i, (group, mark) in enumerate(zip(groups, marks)):
        col, row = divmod(i, rows)
        x, y = WIDTH+17+col*col_width, 91+row*line_height
        label = mark["points"][0]
        suffix = f"  +{len(mark['points'])-1}" if len(mark["points"]) > 1 else ""
        if detail.getlength(label + suffix) > col_width-48:
            while label and detail.getlength(label + "…" + suffix) > col_width-48:
                label = label[:-1]
            label += "…"
        draw.text((x, y), f"{mark['label']:02d}", font=detail, fill=PALETTE[group["points"][0]["role"]])
        draw.text((x+30, y), label + suffix, font=detail, fill=INK)
    for j, (role, name) in enumerate((("named", "已登记点"), ("derived", "几何派生点"))):
        x, y = WIDTH+18+j*128, sheet.height-52
        draw.ellipse((x, y+7, x+10, y+17), fill=PALETTE[role])
        draw.text((x+17, y+1), name, font=detail, fill=INK)
    sheet.save(path)
    return {key: mark["label"] for mark in marks for key in mark["points"]}


def write_point_views(folder, source, manifest, result, *, selection=None):
    """核对背景模型与点表的身份，渲染两种视角并发布图片、主路线选点和截图索引。"""
    if manifest["id"] != result["scene_id"] or manifest["model_sha256"] != result["model_sha256"]:
        raise ValueError("Point table and background model do not match")
    plan = read_json(folder.parent / "stage1" / f"{result['scene_id']}-route.json")
    aliases = dataset_labels(result_dataset(folder,result)) if "id_namespace" in result else None
    spec = flow_selection(folder, result, plan) if selection is None else selection
    gltf, binary = read_model(source / manifest["model"], result["model_sha256"])
    faces, colors, ids = triangles(SceneGeometry(gltf), binary, {})
    world, local = [], []
    for p in result["points"]:
        if p["frame"] in ("scene_world_m", "flange_pose_scene_world_m"):
            world.append({**p, "role": "named" if p["method"] == "registered" else "derived"})
        else:
            local.append(p)
    with TemporaryDirectory(dir=folder) as scratch:
        tmp = Path(scratch)
        labels = {}
        for view, direction in VIEWS.items():
            camera = point_camera(faces, direction, world)
            rgb, _ = rasterize(apply_projection(faces, camera), colors, ids)
            labels[view] = draw_overview(tmp / f"overview-{view}.png", manifest["name"], view,
                                         rgb, world, len(local), camera)
            if view == "top":
                bundle = read_json(source / ".generated/scene.bundle.json")
                devices = {d["instance_id"]: d for d in bundle["devices"]}
                if aliases:
                    devices = {alias: devices[key] for key, alias in aliases.entities.items()}
                    manifest = {**manifest, "environment": aliases.record_refs(manifest["environment"])}
                layout = layout_camera(camera, devices, world, plan, spec)
                background = rgb if layout is camera else rasterize(apply_projection(faces, layout), colors, ids)[0]
                draw_main_route(tmp / "main-route-top.png", manifest, devices, result, plan, spec,
                                background, world, layout, labels[view])

        title = manifest["name"]
        lines = [f"# {title} · 结果视图", "", "[第一阶段设备路线](../stage1/device-route.svg) · "
                 "[第二阶段点表](result.json) · [逐段点位需求](intent.json)", "",
                 "## 主工艺路径", "", "[打开主路线俯视图](views/main-route-top.png) · "
                 "[流向与来源路线段](main-route.json)", "",
                 "![主路线俯视图](views/main-route-top.png)", "",
                 "## 全部工艺点", "",
                 "两张图在同一份初态 GLB 上投影已选工艺点。设备保持初始姿态，图中坐标表示工艺目标。", "",
                 "![工艺点俯视图](views/overview-top.png)", "", "![工艺点斜视图](views/overview-oblique.png)",
                 "", "## 世界坐标与图上编号", "", "图上同一投影位置附近的点共用编号。坐标单位为米。", "",
                 "| 俯视 | 斜视 | 点 ID | X | Y | Z |", "| ---: | ---: | --- | ---: | ---: | ---: |"]
        for p in world:
            key = p["id"]
            xyz = " | ".join(f"{v:.5f}" for v in p["position_m"])
            lines.append(f"| {labels['top'][key]:02d} | {labels['oblique'][key]:02d} | `{key}` | {xyz} |")
        if local:
            lines.extend(["", "## 局部坐标", "", "这些点随所属物体或接口运动，使用时需结合该工步的实际位姿。单位为米。", "",
                          "| 点 ID | 所属实例 | 参考系 | X | Y | Z |", "| --- | --- | --- | ---: | ---: | ---: |"])
            for p in local:
                xyz = " | ".join(f"{v:.5f}" for v in p["position_m"])
                lines.append(f"| `{p['id']}` | {p['owner']} | `{p['frame']}` | {xyz} |")
        (tmp / "截图索引.md").write_text("\n".join(lines)+"\n", encoding="utf-8")
        (tmp / "main-route.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        (folder / "views").mkdir(exist_ok=True)
        for name in ("overview-top.png", "overview-oblique.png", "main-route-top.png"):
            (tmp / name).replace(folder / "views" / name)
        (tmp / "main-route.json").replace(folder / "main-route.json")
        (tmp / "截图索引.md").replace(folder / "截图索引.md")
