"""Place metric markers in a GLB scene and render the same points with two calibrated views."""
from collections import defaultdict
from itertools import product
import json
import struct

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from capture_views import (HEIGHT, WIDTH, VIEWS, apply_projection, camera_projection,
                           font, rasterize, triangles)
from prepare_scene import SceneGeometry, read_json, read_model


PALETTE = {"named": "#27689a", "solved": "#cf472c", "derived": "#007c6a",
           "ik_pass": "#7957a2", "ik_fail": "#858b91"}
INK = "#163344"
NAMES = {"pick_tcp": "抓取 TCP", "approach_tcp": "接近 TCP", "lift_tcp": "抬升 TCP",
         "above_place_tcp": "接收区上方 TCP", "release_tcp": "释放 TCP",
         "place_center": "放件中心", "exit_stop": "出口支承中心"}


def label_font(size, bold=False):
    for name in (("msyhbd.ttc" if bold else "msyh.ttc"), "NotoSansCJK-Regular.ttc"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return font(size)


def phase_title(phase):
    if phase in ("overview", "00-locations", "00-workspace", "01-inbound", "02-stop", "04-empty"):
        return {"overview": "整盘分拣 · 工艺点总览", "00-locations": "沿途已登记的起点、接缝与交付端",
                "00-workspace": "机械臂工作空间与候选停位",
                "01-inbound": "满盘进入联动输送线",
                "02-stop": "双臂共用的托盘停靠位置", "04-empty": "空托盘退出"}[phase]
    _, category, kind = phase.split("-")
    return f"{category} 类工件 · " + {"pick": "逐槽接近与抓取", "clearance": "带载抬升与移送",
                                    "outfeed": "放置与出口交付"}[kind]


def move_node(gltf, geometry, node_id, delta):
    node = gltf["nodes"][node_id]
    parent = geometry.parents.get(node_id)
    linear = np.eye(3) if parent is None else np.array(geometry.world(parent)).reshape(4, 4).T[:3, :3]
    local = np.linalg.solve(linear, delta)
    if "matrix" in node:
        node["matrix"][12:15] = (np.array(node["matrix"][12:15]) + local).tolist()
    else:
        node["translation"] = (np.array(node.get("translation", [0, 0, 0])) + local).tolist()


def write_marked_glb(path, gltf, binary, carrier_node, delta, points):
    """Original scene hierarchy plus a world-space marker group for each phase, in a new asset."""
    geometry = SceneGeometry(gltf)
    move_node(gltf, geometry, carrier_node, delta)
    # Each marker is an octahedron, with its center exactly at the tabulated world position.
    vertices = np.r_[np.eye(3), -np.eye(3)].astype("<f4")
    faces = np.asarray([[x, y, z] for x, y, z in product((0, 3), (1, 4), (2, 5))], dtype=np.uint8)
    data = bytearray(binary[:gltf["buffers"][0]["byteLength"]])

    def append(values, type_, component, target):
        data.extend(b"\0" * (-len(data) % 4))
        buf = values.tobytes()
        gltf["bufferViews"].append({"buffer": 0, "byteOffset": len(data), "byteLength": len(buf), "target": target})
        data.extend(buf)
        accessor = {"bufferView": len(gltf["bufferViews"])-1, "componentType": component, "type": type_,
                    "count": len(values) if type_ == "VEC3" else values.size}
        if type_ == "VEC3":
            accessor.update(min=[-1,-1,-1], max=[1,1,1])
        gltf["accessors"].append(accessor)
        return len(gltf["accessors"])-1

    pos = append(vertices, "VEC3", 5126, 34962)
    idx = append(faces, "SCALAR", 5121, 34963)
    meshes = {}
    for kind, color in PALETTE.items():
        rgba = [int(color[i:i+2], 16)/255 for i in (1, 3, 5)]
        gltf["materials"].append({"name": "point_"+kind, "doubleSided": True, "emissiveFactor": rgba,
                                  "pbrMetallicRoughness": {"baseColorFactor": [*rgba, 1], "metallicFactor": 0}})
        gltf["meshes"].append({"primitives": [{"attributes": {"POSITION": pos}, "indices": idx,
                                             "material": len(gltf["materials"])-1}]})
        meshes[kind] = len(gltf["meshes"])-1
    root = {"name": "Stage2_process_points", "children": []}
    gltf["scenes"][gltf["scene"]]["nodes"].append(len(gltf["nodes"]))
    gltf["nodes"].append(root)
    groups = {}
    for p in points:
        if p["phase"] not in groups:
            group = {"name": p["phase"], "children": []}
            root["children"].append(len(gltf["nodes"]))
            gltf["nodes"].append(group)
            groups[p["phase"]] = group
        groups[p["phase"]]["children"].append(len(gltf["nodes"]))
        radius = {"solved": .045, "ik_pass": .008, "ik_fail": .008}.get(p["role"], .021)
        gltf["nodes"].append({"name": p["id"], "mesh": meshes[p["role"]], "translation": p["position_m"],
                              "scale": [radius]*3, "extras": p})
    gltf["buffers"][0]["byteLength"] = len(data)
    data.extend(b"\0" * (-len(data) % 4))
    meta = json.dumps(gltf, separators=(",", ":")).encode()
    meta += b" " * (-len(meta) % 4)
    with path.open("wb") as out:
        out.write(struct.pack("<4sIIII", b"glTF", 2, 28+len(meta)+len(data), len(meta), 0x4E4F534A))
        out.write(meta)
        out.write(struct.pack("<I4s", len(data), b"BIN\0"))
        out.write(data)


def cluster_marks(points, camera):
    groups = []
    for p in points:
        xy = apply_projection(np.array(p["position_m"]), camera)[:2]
        for group in groups:
            if np.linalg.norm(xy - group["xy"]) < 3:
                group["points"].append(p)
                break
        else:
            groups.append({"xy": xy, "points": [p]})
    return groups


def group_text(points):
    slots = [int(p["slot"][4:]) for p in points if "slot" in p]
    if slots:
        roles = dict.fromkeys(NAMES[p["id"].split(".")[-1]] for p in points if "slot" in p)
        return " / ".join(roles), "槽 " + "、".join(str(s) for s in sorted(set(slots)))
    ids = " / ".join(p["id"] for p in points)
    description = {"SORT": "已求解 · 托盘原点", "EMPTY.stop": "空盘出口停车参考"}
    return ids, description.get(points[0]["id"], "已登记的空间位置")


def draw_numbered_marks(d, groups, detail, avoid=None):
    boxes, marks, captions = [], [], []
    # Do not cover another point's anchor with a label when many slots are adjacent.
    anchors = np.array([g["xy"] for g in groups])
    for i, g in enumerate(groups, 1):
        pts = g["points"]
        color = g.get("color") or PALETTE["solved" if any(p["role"] == "solved" for p in pts) else pts[0]["role"]]
        x, y = np.round(g["xy"]).astype(int)
        choices = []
        for distance in (24, 42, 65, 90, 120):
            for angle in np.arange(12)*np.pi/6:
                cx = int(np.clip(x+distance*np.cos(angle), 18, WIDTH-18))
                cy = int(np.clip(y+distance*np.sin(angle), 84, HEIGHT-34))
                box = (cx-14,cy-10,cx+14,cy+10)
                overlap = sum(box[0] < r+3 and box[2] > l-3 and box[1] < b+3 and box[3] > t-3
                              for l,t,r,b in boxes)
                covers = ((abs(anchors[:,0]-cx) < 16) & (abs(anchors[:,1]-cy) < 13)).sum()
                ink = 0 if avoid is None else np.count_nonzero(avoid[box[1]:box[3], box[0]:box[2]])
                choices.append((overlap*500 + covers*60 + ink + distance, box, (cx,cy)))
        _, box, center = min(choices)
        boxes.append(box)
        d.line([(x,y),center], fill="white", width=4)
        d.line([(x,y),center], fill=color, width=2)
        d.ellipse((x-4,y-4,x+4,y+4), fill=color, outline="white", width=1)
        number = g.get("label", i)
        captions.append((box, center, color, number))
        marks.append({"label": number, "anchor_px": [int(x),int(y)], "points": [p["id"] for p in pts]})
    for box, center, color, number in captions:
        d.rounded_rectangle(box, radius=4, fill=color, outline="white")
        d.text(center, f"{number:02d}", font=detail, anchor="mm", fill="white")
    return marks


def draw_page(rgb, selected, phase, view, camera, path, stop, route_text):
    canvas = Image.new("RGB", (WIDTH+430, HEIGHT), "white")
    canvas.paste(Image.fromarray(rgb), (0, 0))
    d = ImageDraw.Draw(canvas)
    titlefont, bodyfont, detail = label_font(25, True), label_font(16), label_font(14)
    d.text((22, 13), phase_title(phase), font=titlefont, fill=INK)
    d.text((24, 48), "S01   /   " + ("俯视" if view=="top" else "斜视") + "    ·    " + route_text, font=bodyfont, fill=INK)
    groups = cluster_marks(selected, camera)
    marks = draw_numbered_marks(d, groups, detail)
    left = WIDTH+20
    d.text((left,17), "点位索引", font=titlefont, fill=INK)
    d.text((left,57), "同一视线重叠的点共用标记号", font=detail, fill="#526671")
    if len(groups) <= 24:
        spacing = min(46, 550//max(1,len(groups)))
        for i,g in enumerate(groups, 1):
            title, desc = group_text(g["points"])
            yy = 93 + (i-1)*spacing
            d.text((left,yy), f"{i:02d}", font=bodyfont, fill=PALETTE[g["points"][0]["role"]])
            caption = title + "  ·  " + desc if spacing < 36 and desc.startswith("槽 ") else title
            d.text((left+38,yy), caption, font=bodyfont, fill=INK)
            if spacing >= 36:
                d.text((left+38,yy+20), desc, font=detail, fill="#526671")
    else:
        d.text((left,94), "逐段图与 result.json 中保存完整点位对应表", font=bodyfont, fill=INK)
    for i,(role,name) in enumerate([("named","具名点"),("solved","共同停位"),("derived","派生点")]):
        x = left+124*i
        d.ellipse((x,HEIGHT-70,x+11,HEIGHT-59),fill=PALETTE[role])
        d.text((x+17,HEIGHT-77),name,font=detail,fill=INK)
    footer = ("坐标系  scene_world_m" if stop is None else
              f"托盘停位  ({stop[0]:.4f}, {stop[1]:.4f}, {stop[2]:.4f}) m")
    d.text((left,HEIGHT-43), footer,font=bodyfont,fill=INK)
    canvas.save(path)
    return marks


def draw_main_route(folder, rgb, overview_marks, intent, stop):
    inbound = intent["inbound"]
    paths = [("满盘来料", "#275e83", [inbound["origin"], inbound["entry"], *inbound["pass"], "SORT"])]
    for branch in intent["branches"]:
        category = branch["category"]
        paths.append((f"{category} 类 · {branch['robot']}", {"A": "#117864", "B": "#9c5c20"}[category],
                      ["SORT", branch["place"], branch["deliver"]]))

    wanted = {point for _, _, path in paths for point in path}
    marks = []
    by_point = {}
    for mark in overview_marks:
        ids = [p for p in mark["points"] if p in wanted]
        if ids:
            filtered = {**mark, "points": ids}
            marks.append(filtered)
            by_point.update(dict.fromkeys(ids, filtered))

    canvas = Image.new("RGB", (WIDTH+430, HEIGHT), "white")
    canvas.paste(Image.fromarray(rgb))
    draw = ImageDraw.Draw(canvas)
    title, body, detail = label_font(26, True), label_font(18), label_font(16)
    draw.text((22, 13), "整盘分拣 · 主工艺路径", font=title, fill=INK)
    draw.text((24, 51), "S01   /   俯视     箭头表示物料流向", font=detail, fill=INK)
    left = WIDTH + 22
    draw.text((left, 19), "主要工艺点", font=title, fill=INK)
    for row, mark in enumerate(marks):
        is_stop = "SORT" in mark["points"]
        y = 78 + row*37
        draw.text((left, y), f"{mark['label']:02d}", font=body,
                  fill=PALETTE["solved" if is_stop else "named"])
        draw.text((left+45, y), "SORT  ·  托盘共同停位" if is_stop else " / ".join(mark["points"]),
                  font=body, fill=INK)

    draw.line((left, 398, WIDTH+399, 398), fill="#d6e0e4")
    draw.text((left, 417), "物料流向", font=label_font(21, True), fill=INK)
    for row, (name, color, path) in enumerate(paths):
        numbers = []
        previous = None
        for point in path:
            mark = by_point[point]
            if previous is not None and previous["label"] == mark["label"]:
                continue  # The two sides of the conveyor junction share one mark.
            numbers.append(f"{mark['label']:02d}")
            if previous is not None:
                start, end = np.array(previous["anchor_px"]), np.array(mark["anchor_px"])
                unit = (end-start)/np.linalg.norm(end-start)
                normal = np.array([-unit[1], unit[0]])
                tip = start + .57*(end-start)
                draw.line([tuple(start), tuple(end)], fill="white", width=7)
                draw.line([tuple(start), tuple(end)], fill=color, width=3)
                draw.polygon([tuple(tip), tuple(tip-13*unit+6*normal), tuple(tip-13*unit-6*normal)],
                             fill=color)
            previous = mark
        y = 469 + row*44
        draw.text((left, y), name, font=body, fill=color)
        draw.text((left+122, y), " → ".join(numbers), font=body, fill=INK)

    for mark in marks:
        x,y = mark["anchor_px"]
        is_stop = "SORT" in mark["points"]
        color = PALETTE["solved" if is_stop else "named"]
        offset = 28 if is_stop else -28
        draw.line((x,y,x,y+offset), fill="white", width=4)
        draw.line((x,y,x,y+offset), fill=color, width=2)
        draw.ellipse((x-5,y-5,x+5,y+5), fill=color, outline="white", width=2)
        draw.rounded_rectangle((x-16,y+offset-12,x+16,y+offset+12),radius=4,fill=color,outline="white")
        draw.text((x,y+offset),f"{mark['label']:02d}",font=label_font(15,True),anchor="mm",fill="white")
    draw.text((left, HEIGHT-76), f"{by_point['SORT']['label']:02d}  托盘原点  /  世界坐标",
              font=detail, fill=PALETTE["solved"])
    draw.text((left, HEIGHT-48), f"({stop[0]:.4f}, {stop[1]:.4f}, {stop[2]:.4f}) m", font=body, fill=INK)
    file = "views/main-route-top.png"
    canvas.save(folder/file)
    return {"phase":"main-route", "view":"top", "scene_state":"docked", "file": file, "marks": marks}


def render_point_views(folder, source, cell, points, stop=None, candidates=(), *, main_route=False):
    scene = read_json(source/"scene.json")
    gltf, binary = read_model(source/scene["model"], cell.model_hash)
    geom = SceneGeometry(gltf)
    carrier_node = cell.pallet["node_binding"]["root"]["index"]
    ownership = dict.fromkeys(geom.meshes([carrier_node]), 1)
    for slot in cell.slots:
        ownership.update(dict.fromkeys(slot["source_mesh_indices"], 2))
    faces, colors, ids = triangles(geom, binary, ownership)
    cameras = {v: camera_projection(faces, d) for v,d in VIEWS.items()}
    phases = defaultdict(list)
    if stop is None:
        phases["00-locations"] = points
        empty_position = cell.origin
    else:
        for p in points:
            phases[p["phase"]].append(p)
        phases["overview"] = [p for p in points if p["role"] != "derived" or
                              p["id"].endswith(".pick_tcp") or p["id"] == "EMPTY.stop"]
        empty_position = next(p["position_m"] for p in points if p["id"] == "EMPTY.stop")
    output = folder/"views"
    output.mkdir(exist_ok=True)
    views, backgrounds = [], {}
    for phase, subset in sorted(phases.items()):
        state = {"00-locations":"initial","01-inbound": "initial", "04-empty": "empty"}.get(phase,"docked")
        route_text = "规划工艺点"
        if phase.startswith("03-"):
            branch = cell.branches[phase.split("-")[1]]
            route_text = f"{cell.support}  →  {branch['robot']}  →  {branch['deliver']}"
        elif phase == "02-stop":
            route_text = cell.support + "  /  " + "、".join(cell.arms) + " 共用"
        for view,camera in cameras.items():
            if (state,view) not in backgrounds:
                keep = ids != 2 if state == "empty" else np.full(len(ids), True)
                moved = faces[keep].copy()
                dest = {"initial":cell.origin, "empty":empty_position, "docked":stop}[state]
                moved[ids[keep]>0] += np.asarray(dest)-cell.origin
                rgb,_ = rasterize(apply_projection(moved,camera), colors[keep], ids[keep])
                backgrounds[state,view] = rgb
            file = f"{phase}-{view}.png"
            marks = draw_page(backgrounds[state,view], subset, phase, view, camera, output/file, stop, route_text)
            views.append({"phase":phase,"view":view,"scene_state":state,"file":"views/"+file,"marks":marks})
    if main_route:
        overview = next(v for v in views if v["phase"] == "overview" and v["view"] == "top")
        views.append(draw_main_route(folder, backgrounds["docked","top"], overview["marks"], cell.intent, stop))
    if stop is not None:
        markers = [{"id": r["id"], "position_m": r["position_m"], "phase":"00-workspace",
                    "role": "ik_fail" if r["failed"] else "ik_pass", "reference":"carrier_origin"}
                   for r in candidates]
        write_marked_glb(folder/"S01-points.glb", gltf, binary, carrier_node, stop-cell.origin, [*points,*markers])
    return views


def render_search_views(folder, source, cell, search):
    scene = read_json(source/"scene.json")
    gltf, binary = read_model(source/scene["model"], cell.model_hash)
    faces, colors, ids = triangles(SceneGeometry(gltf), binary, {})
    output = folder/"views"
    output.mkdir(exist_ok=True)
    views = []
    for view, direction in VIEWS.items():
        camera = camera_projection(faces, direction)
        rgb, _ = rasterize(apply_projection(faces,camera), colors, ids)
        image = Image.fromarray(rgb)
        overlay = Image.new("RGBA", image.size)
        layer = ImageDraw.Draw(overlay)
        arm_colors = [(66,115,184,70), (170,111,47,80)]
        for arm, color in zip(cell.arms.values(), arm_colors):
            for x,y in apply_projection(arm.tree.data[::8],camera)[:,:2]:
                layer.ellipse((x-1,y-1,x+1,y+1), fill=color)
        canvas = Image.new("RGB", (WIDTH+430,HEIGHT), "white")
        canvas.paste(Image.alpha_composite(image.convert("RGBA"),overlay).convert("RGB"))
        draw = ImageDraw.Draw(canvas)
        draw.text((22,13),phase_title("00-workspace"),font=label_font(25,True),fill=INK)
        draw.text((24,48), "S01   /   "+("俯视" if view=="top" else "斜视"),font=label_font(16),fill=INK)
        left = WIDTH+20
        draw.text((left,17),"沿 C2 的位移（米）",font=label_font(22,True),fill=INK)
        draw.text((left,59),"绿色为全槽位 IK 通过，红色为存在失败槽位",font=label_font(15),fill=INK)
        marks = []
        for i,row in enumerate(sorted(search, key=lambda r:r["s_m"])):
            p = cell.start + row["s_m"]*cell.flow
            x,y = np.round(apply_projection(p,camera)[:2]).astype(int)
            tag = f"T{i+1:02d}"
            color = "#b84132" if row["failed"] else "#007c6a"
            draw.ellipse((x-3,y-3,x+3,y+3),fill=color,outline="white")
            # An ordered two-column coordinate key remains readable even for close samples.
            col, line = divmod(i, 16)
            draw.text((left+col*168,100+line*27),f"{tag}    {row['s_m']:.4f}",font=label_font(15),fill=color)
            if i in (0,len(search)-1):
                draw.text((x,y-15 if i==0 else y+16),tag,anchor="mm",font=label_font(13,True),fill=INK,
                          stroke_width=2,stroke_fill="white")
            row.update(id=tag, position_m=p.tolist())
            marks.append({"label":tag, "anchor_px":[int(x),int(y)], "points":[tag]})
        draw.text((left,HEIGHT-94),"末端样本投影（每八个绘制一个）",font=label_font(15),fill=INK)
        for i,(name,color) in enumerate(zip(cell.arms,arm_colors)):
            draw.text((left+110*i,HEIGHT-64),name,font=label_font(19,True),fill=color[:3])
        name = f"00-workspace-{view}.png"
        canvas.save(output/name)
        views.append({"phase":"00-workspace","view":view,"scene_state":"initial",
                      "file":"views/"+name,"marks":marks})
    return views


def write_gallery(folder, views):
    content = ["# S01 工艺点截图", "", "蓝色为已有具名点，红色为新求停位，绿色为派生位置。"
               "两条分拣支路共用同一次停靠。视图展示规划位置，机器人保持模型静止姿态。", ""]
    if any(v["phase"] == "main-route" for v in views):
        content.extend(["[打开主路线俯视图](views/main-route-top.png)", "",
                        "![满盘来料与两臂分流](views/main-route-top.png)", ""])
    content.extend(["![整盘分拣俯视图](views/overview-top.png)", "",
                    "| 阶段 | 俯视 | 斜视 |", "| --- | --- | --- |"])
    for phase in sorted({v["phase"] for v in views if v["phase"] != "main-route"}):
        content.append(f"| {phase_title(phase)} | [俯视](views/{phase}-top.png) | "
                       f"[斜视](views/{phase}-oblique.png) |")
    for view in views:
        if view["phase"] == "main-route":
            content.append(f"| 主工艺路径 | [俯视]({view['file']}) | — |")
    content.extend(["", "每张图中标记号对应的工艺点 ID、坐标及参考物体见 [点表](result.json)。"
                    "T 编号为[停位搜索样本](search.json)。"
                    "可在 [带标记的三维模型](S01-points.glb) 的 Stage2_process_points 节点下按阶段查看。"])
    (folder/"截图索引.md").write_text("\n".join(content)+"\n",encoding="utf-8")
