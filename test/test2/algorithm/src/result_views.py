"""Draw the saved device routes and nominal world points, using the source GLB for both views."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image, ImageDraw

from capture_views import HEIGHT, WIDTH, VIEWS, apply_projection, camera_projection, rasterize, triangles
from main_route_views import draw_main_route, flow_selection, layout_camera
from point_views import INK, PALETTE, cluster_marks, draw_numbered_marks, label_font
from prepare_scene import SceneGeometry, read_json, read_model
from project_paths import RESULTS, SOURCE


def write_route(folder, manifest, plan):
    width = 1180
    svg = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", width=str(width), role="img")
    ET.SubElement(svg, "title").text = manifest["name"] + " · 候选设备路线"
    ET.SubElement(svg, "style").text = (
        'text {font-family:"Microsoft YaHei","Noto Sans CJK SC",sans-serif;fill:#163344}'
        '.heading {font-size:27px;font-weight:bold}.note {font-size:15px;fill:#516671}'
        '.subject {font-size:18px}.node {font-size:16px;font-weight:bold;fill:#125d59}')

    def text_at(parent, x, y, style, value):
        ET.SubElement(parent, "text", x=str(x), y=str(y), attrib={"class": style}).text = value

    ET.SubElement(svg, "rect", width="100%", height="100%", fill="#ffffff")
    text_at(svg, 24, 39, "heading", manifest["name"])
    routes = plan["routes"]
    text_at(svg, 24, 69, "note", f"第一阶段 · {len(routes)} 段候选路线　　箭头表示本段设备顺序，前序编号对应依赖的路线段。")
    index = {route["id"]: i for i, route in enumerate(routes, 1)}
    face, small = label_font(18), label_font(16, True)
    y = 89
    for i, route in enumerate(routes, 1):
        row = ET.SubElement(svg, "g", attrib={"data-route": route["id"]})
        ET.SubElement(row, "path", d=f"M24 {y} H{width-24}", stroke="#c6d4d9", fill="none")
        parents = "、".join(f"{index[k]:02d}" for k in route["after"])
        text_at(row, 24, y+25, "note", f"{i:02d}　{route['id']}　　 " + ("前序 " + parents if parents else "起始段"))
        y += 52
        line = ""
        for char in route["subject"]:
            if line and face.getlength(line + char) > width - 70:
                text_at(row, 24, y, "subject", line)
                y += 25
                line = ""
            line += char
        text_at(row, 24, y, "subject", line)
        x = 24
        for j, device in enumerate(route["devices"]):
            if j:
                text_at(row, x + 3, y + 31, "note", "→")
                x += 30
            w = int(small.getlength(device)) + 25
            ET.SubElement(row, "rect", x=str(x), y=str(y+11), width=str(w), height="29",
                          rx="5", fill="#e6f3ef", stroke="#afcfc6")
            text_at(row, x+12, y+32, "node", device)
            x += w
        if route.get("destination"):
            text_at(row, x+22, y+32, "note", "去向　" + route["destination"])
        y += 56
    svg.set("height", str(y))
    svg.set("viewBox", f"0 0 {width} {y}")
    folder.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(svg).write(folder / "device-route.svg", encoding="utf-8", xml_declaration=True)


def point_camera(faces, direction, world):
    basis, center, scale = camera_projection(faces, direction)
    if not world:
        return basis, center, scale
    xy = np.array([p["position_m"] for p in world]) @ basis[:, :2]
    lo, hi = xy.min(axis=0), xy.max(axis=0)
    # Include every selected world point. Cap the zoom so surrounding machinery remains visible.
    fit = np.min(np.array([WIDTH-180, HEIGHT-155]) / np.maximum(hi-lo, 1e-8))
    return basis, (lo+hi)/2, min(2.2*scale, fit)


def draw_overview(path, title, view, rgb, world, local_count, camera):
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


def write_point_views(folder, source, manifest, result):
    if manifest["id"] != result["scene_id"] or manifest["model_sha256"] != result["model_sha256"]:
        raise ValueError("Point table and background model do not match")
    plan = read_json(folder.parent / "stage1" / f"{result['scene_id']}-route.json")
    spec = flow_selection(folder, result, plan)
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


def write_gallery(root):
    cells = []
    for folder in sorted(root.glob("S[0-9][0-9]")):
        scene = folder.name
        required = ("stage1/device-route.svg", "stage2/截图索引.md",
                    "stage2/views/main-route-top.png", "stage2/views/overview-top.png", "stage2/views/overview-oblique.png")
        if not all((folder / file).is_file() for file in required):
            continue
        name = read_json(SOURCE.parent / scene / "scene.json")["name"]
        page = f"{scene}/stage2/截图索引.md"
        view = f"{scene}/stage2/views/overview"
        main = f"{scene}/stage2/views/main-route-top.png"
        cells.append(f"**{name}**<br>[![{scene} 主工艺路径]({main})]({main})<br>"
                     f"[主路线图]({main}) · [设备路线]({scene}/stage1/device-route.svg) · [俯视]({view}-top.png) · "
                     f"[斜视]({view}-oblique.png) · [编号索引]({page})")
    if cells:
        lines = ["# 两阶段实验结果视图", "", "点击预览可打开主路线俯视图。彩色箭头对应右侧物料流向，点号可在该场景的编号索引中查询。", "",
                 "| | | |", "| --- | --- | --- |"]
        for i in range(0, len(cells), 3):
            row = cells[i:i+3]
            lines.append("| " + " | ".join(row + [""]*(3-len(row))) + " |")
        (root / "结果视图.md").write_text("\n".join(lines)+"\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenes", nargs="*", help="Defaults to all scene folders in --results")
    parser.add_argument("--results", type=Path, default=RESULTS)
    args = parser.parse_args()
    scenes = args.scenes or sorted(p.name for p in args.results.glob("S[0-9][0-9]"))
    if not scenes or set(scenes) - {f"S{i:02d}" for i in range(1, 19)}:
        parser.error("Expected saved scene folders named S01 through S18")
    for scene in scenes:
        folder, source = args.results / scene, SOURCE.parent / scene
        manifest = read_json(source / "scene.json")
        if scene != "S01" or not (folder / "stage1/device-route.svg").exists():
            write_route(folder / "stage1", manifest, read_json(folder / "stage1" / f"{scene}-route.json"))
        if scene != "S01":  # The sorting solver renders its own docked and empty-carrier states.
            write_point_views(folder / "stage2", source, manifest, read_json(folder / "stage2/result.json"))
        print(f"{scene}: {folder}", flush=True)
    write_gallery(args.results)
