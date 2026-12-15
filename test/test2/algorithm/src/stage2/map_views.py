"""按实际 GLB 相机投影绘制俯视与斜视落点图。工艺点取自冻结提交，回放状态来自独立核验。"""

from collections import defaultdict
from functools import lru_cache
from math import sin, cos, pi, dist

import numpy as np
from PIL import Image, ImageDraw
from artifact_io import save
from project_paths import SOURCE
from stage1.capture_views import (
    HEIGHT,
    WIDTH,
    label_font,
    triangles,
    camera_projection,
    apply_projection,
    rasterize,
)
from stage1.prepare_scene import read_json, read_model, SceneGeometry

INK = "#12344A"
SUB = "#496779"
LIGHT = "#D2DFE6"
PAPER = "#F2F6F7"
GREEN = "#007E68"
BLUE = "#175DA3"
PURPLE = "#7544A9"
AMBER = "#A5530B"
RED = "#C3352C"
GRAY = "#657E89"
TINT = "#E5F4F1"
DIR = {"top": (0, 1, 0), "oblique": (0.57, 0.58, 1)}
ROLE = {
    "slot_pick": "取件槽",
    "slot_place": "落料槽",
    "rack_slot": "货位",
    "rack_pick": "出库位",
    "park": "满盘停位",
    "supply": "取料中心",
    "deposit": "放料中心",
    "pick": "抓取",
    "release": "释放",
    "process": "加工接触",
    "handoff": "共同交接",
    "give": "递出",
    "receive": "接手",
    "tool_take": "取工具",
    "tool_return": "还工具",
    "agv_pick": "取货车位",
    "agv_drop": "卸货车位",
    "agv_handover": "卸货交接",
    "lift": "升降",
    "rail": "轴对位",
    "carry_rail": "横移",
    "interchange": "接驳",
    "push": "推板终点",
    "cut": "切割起点",
    "accept": "上台接料",
    "index": "转台工位",
    "stop": "停靠",
    "delivery": "交付",
    "source": "供料",
    "source_feed": "上料",
    "human": "人工交接",
    "process_machine": "机床工位",
    "lift_accept_release": "升降取料",
    "lift_release": "升降放料",
    "approach": "接近",
    "raise": "抬离",
    "above": "放置上方",
    "retreat": "撤回",
    "seam": "接缝",
    "transport": "输送",
    "collision": "受阻",
    "carrier": "载具原点",
}
GROUP = {
    "work": "抓放与加工",
    "station": "停靠与交付",
    "mobile": "车辆与直线轴",
    "slot": "槽位与货位",
    "other": "接缝与进退",
    "blocked": "受阻",
}
COLORS = dict(work=GREEN, station=BLUE, mobile=PURPLE, slot=AMBER, blocked=RED, other=GRAY, pending="#76868E")
PATH_COLOR = {
    "agv_loaded": PURPLE,
    "agv_empty": "#9C82C1",
    "contour": "#C47411",
    "belt": "#5B8CAA",
    "source_feed": "#5B8CAA",
    "push_column": PURPLE,
    "station_transfer": PURPLE,
    "axis": PURPLE,
    "lift_translate_lower": PURPLE,
    "transfer": PURPLE,
    "seam": "#5B8CAA",
}


def group(point):
    r = point["role"]
    if point.get("blocked") or r == "collision":
        return "blocked"
    if r.startswith(("slot", "rack")):
        return "slot"
    if r in ("source", "stop", "delivery", "index", "park", "carrier"):
        return "station"
    if (
        r.startswith("agv")
        or r
        in (
            "lift",
            "rail",
            "carry_rail",
            "push",
            "interchange",
            "accept",
            "lift_release",
            "lift_accept_release",
        )
        or (r == "release" and "q_rad" not in point)
    ):
        return "mobile"
    if r in ("seam", "source_feed", "transport", "approach", "raise", "above", "retreat"):
        return "other"
    return "work"


@lru_cache(maxsize=54)
def font(px, bold=False):
    return label_font(px, bold)


def title_of(sid):
    return read_json(SOURCE.parent / sid / "scene.json")["name"].split("：", 1)[-1]


def backgrounds(out, sid, submission=None):
    base = submission or out / sid / "original/Ours"
    cache = (submission or out / sid) / "views"
    cache.mkdir(exist_ok=True, parents=True)
    points = read_json(base / "points.json")
    projection = cache / "projection.json"
    if projection.exists():
        info = read_json(projection)
        if info["candidate"] == points["candidate_sha256"] and all(
            (cache / (k + "-layout.png")).exists() for k in DIR
        ):
            return info
    src = SOURCE.parent / sid
    manifest = read_json(src / "scene.json")
    digest = read_json(base / "request.json")["input_hashes"]["model"]
    gltf, binary = read_model(src / manifest["model"], digest)
    faces, shades, owners = triangles(SceneGeometry(gltf), binary, {})
    info = {"candidate": points["candidate_sha256"], "width": WIDTH, "height": HEIGHT}
    for key, direction in DIR.items():
        camera = camera_projection(faces, direction)
        rgb, _ = rasterize(apply_projection(faces, camera), shades, owners)
        # 降低模型色彩亮度对标注的干扰。背景与落点共用同一世界矩阵和比例。
        from PIL import ImageEnhance

        base = ImageEnhance.Color(Image.fromarray(rgb)).enhance(0.44)
        base = Image.blend(base, Image.new("RGB", base.size, "white"), 0.13)
        base.save(cache / (key + "-layout.png"))
        info[key] = [camera[0].tolist(), camera[1].tolist(), float(camera[2])]
    save(projection, info)
    return info


def project(position, camera):
    basis, center, scale = camera
    return ((np.asarray(position) @ np.asarray(basis))[:2] - center) * scale + [WIDTH / 2, HEIGHT / 2]


def unique_paths(motions):
    used = set()
    for motion in motions:
        kind = motion["kind"]
        if kind not in PATH_COLOR or len(motion["path_m"]) < 2:
            continue
        key = (kind, tuple(tuple(round(x, 4) for x in p) for p in motion["path_m"]))
        if key not in used:
            yield motion
            used.add(key)


def key_points(submission, request):
    """每组取实际坐标，层位与共点动作保留原编号。小点显示全部槽，编号只引出主要工艺位置。"""
    ops = {op["transition"]: i for i, op in enumerate(request["operations"])}
    points = sorted(submission["points"], key=lambda p: ops[p["transition"]])
    markers = []
    found = set()
    active_slots = set()
    first_hit = next((e for e in submission["errors"] if e.get("point")), None)
    arms = any(p["role"].startswith("slot_") for p in points)
    for p in points:
        role = p["role"]
        if p.get("id") == (first_hit or {}).get("point"):
            p = {**p, "blocked": True}
        elif group(p) == "other":
            continue
        elif role in ("pick", "release") and arms and "slots" in p:
            continue
        elif role.startswith("slot_"):
            # 固定箱没有停靠动作，标出取料样点。移动盘靠停位标识，全部槽位另绘圆点。
            if any(x["role"] == "stop" and x["reference"] == p["reference"] for x in points):
                continue
            if p["reference"] in active_slots:
                continue
            active_slots.add(p["reference"])
        elif role in ("rack_pick", "tool_return", "accept", "lift_accept_release", "lift_release"):
            continue
        elif role in ("rail", "lift", "release") and "axis_position_m" in p:
            if not p.get("loaded") or role == "release":
                continue
            if role == "rail" and len([x for x in points if x["role"] == "lift"]) > 3:
                continue
        elif role == "interchange":
            continue
        elif role == "source" and len(points) > 250:
            continue
        elif role in ("pick", "release") and p.get("batch", 1) != 1:
            continue
        key = (tuple(round(x, 3) for x in p["position_m"]), p.get("blocked", False))
        if key in found:
            continue
        found.add(key)
        ref = p.get("reference", p.get("source" if role == "pick" else "target", ""))
        if not ref:
            ref = p["actor"]
        main = p["actor"]
        if (
            role in ("pick", "release", "process", "supply", "deposit", "tool_take", "give", "receive")
            and ref.split(".")[0] != main
        ):
            ref = main + " / " + ref
        elif role == "push":
            ref = main + f" / 第 {p['row']} 排"
        elif role == "cut":
            ref = main + " / " + p["material"]
        elif role == "index":
            ref = ref + f"  {p['angle_deg']:.0f}°"
        elif role == "lift" and p.get("reference"):
            ref = main + " / " + ref
        elif role.startswith("slot_"):
            ref = p["carrier"] + "." + p["slot"]
        name = ROLE.get(role, role)
        if p.get("blocked"):
            name = "受阻" + name
        pending = first_hit and ops[p["transition"]] > ops[first_hit["transition"]]
        if pending:
            name = "待" + name
        markers.append(
            {
                **p,
                "label": ref,
                "name": name,
                "group": "pending" if pending else group(p),
                "number": len(markers) + 1,
            }
        )
    return markers


def single_submission(folder, sid, status, replayed):
    """独立运行时直接在场景的 stage2/views 下给出两张图，几何试算不会显示交付通过。"""
    from .assessment import brief_error, run_evidence, verify_artifacts

    summary = read_json(folder / "run.json")
    cmd = read_json(folder / "request.json")
    c = read_json(folder / "points.json")
    motion = read_json(folder / "trajectory.json")
    row = {
        "accepted": False,
        "pending": not c["errors"],
        "verdict": "仅几何检查" if not c["errors"] else "几何受阻",
        "reason": brief_error(c["errors"][0]) if c["errors"] else "尚未取得执行证据",
        "level": "E0",
        "ticks": 0,
    }
    if replayed:
        cmd, record = verify_artifacts(folder, summary)
        checks = run_evidence(folder, cmd, record)
        ok = bool(record["goal_succeeded"] and record.get("binding_verified") and not checks["issues"])
        row.update(
            pending=False,
            accepted=ok and status["geometry_feasible"],
            ticks=record["ticks"],
            level="E2" if ok else "E1" if record.get("binding_verified") else "E0",
        )
        if not c["errors"]:
            row["verdict"] = "整单通过" if ok else "回放未通过"
            row["reason"] = str(record["error"] or "、".join(checks["issues"]))
        save(folder / "audit.json", {"level": row["level"], "passed": row["accepted"], "evidence": checks})
    info = backgrounds(None, sid, submission=folder)
    markers = key_points(c, cmd)
    save(folder / "views/anchors.json", {"points": markers})
    for view in DIR:
        image, _ = placed_map(None, sid, view, markers, c["points"], motion, info, row, submission=folder)
        image.save(folder / "views" / (view + ".png"))


def mark_layout(nodes, bounds, slots=()):
    """优先为拥挤区域排号。对圆间、点间遮挡和标线长度打分。"""
    x0, y0, x1, y1 = bounds
    placed = {}

    def hits(p, q):
        return dist(p, q)

    ordering = sorted(
        range(len(nodes)), key=lambda j: sum(dist(nodes[j], v) < 94 for v in nodes), reverse=True
    )
    for j in ordering:
        p = nodes[j]
        alternatives = []
        for r in (42, 58, 76, 97, 124, 157, 191):
            for deg in (-90, 90, 0, 180, -45, -135, 45, 135, -65, -115, 65, 115, -25, 25, 155, -155):
                dx, dy = cos(deg * pi / 180), sin(deg * pi / 180)
                q = (p[0] + r * dx, p[1] + r * dy)
                if not (x0 + 22 < q[0] < x1 - 22 and y0 + 22 < q[1] < y1 - 22):
                    continue
                separation = min((hits(q, s) for s in placed.values()), default=150)
                anchor = min(hits(q, v) for v in nodes)
                cost = max(0, 40 - separation) * 50 + max(0, 31 - anchor) * 15 + r + 0.1 * abs(90 + deg)
                if slots and min(hits(q, v) for v in slots) < 28:
                    cost += 140
                # 避开此前编号与引线。
                for k, s in placed.items():
                    if min(dist(q, nodes[k]), dist(q, s)) > 180:
                        continue
                    if abs(dist(nodes[k], q) + dist(s, q) - dist(s, nodes[k])) < 7:
                        cost += 95
                    if abs(dist(p, s) + dist(s, q) - r) < 6:
                        cost += 95
                alternatives.append((cost, q))
        if not alternatives:
            raise ValueError("落点超出取景窗口")
        placed[j] = min(alternatives)[1]
    return [placed[j] for j in range(len(nodes))]


def line(d, a, b, color, width=3, dashed=False):
    length = dist(a, b)
    if length < 3:
        return
    if dashed:
        v = np.subtract(b, a) / length
        for k in range(0, int(length), 13):
            d.line([tuple(a + v * k), tuple(a + v * min(k + 7, length))], fill=color, width=width)
    else:
        d.line([a, b], fill="white", width=width + 2)
        d.line([a, b], fill=color, width=width)
        if length > 48:
            n = np.subtract(b, a) / length
            t = np.array([-n[1], n[0]])
            tip = np.asarray(a) + n * (length * 0.65)
            d.polygon([tuple(tip), tuple(tip - 12 * n - 5 * t), tuple(tip - 12 * n + 5 * t)], fill=color)


def placed_map(out, sid, view, markers, points, motions, info, row, submission=None):
    """左侧展示真实比例模型和物料交接，右侧列出与编号一致的三维世界坐标。"""
    size = 1.25
    x0, y0 = 36, 153
    w, h = int(WIDTH * size), int(HEIGHT * size)
    right = x0 + w + 34
    canvas = Image.new("RGB", (right + 665, max(y0 + h + 141, 225 + len(markers) * 43 + 115)), "white")
    draw = ImageDraw.Draw(canvas)

    def txt(x, y, label, px=22, color=INK, bold=False, anchor="lm", max_width=0):
        face = font(px, bold)
        if max_width:
            while draw.textlength(str(label), font=face) > max_width and px > 14:
                px -= 1
                face = font(px, bold)
        draw.text((x, y), str(label), fill=color, font=face, anchor=anchor)

    def coords(p):
        return tuple((np.round(project(p, info[view]) * size) + [x0, y0]).astype(int))

    passed = row["accepted"]
    waiting = row.get("pending", False)
    red = not passed and not waiting
    state = "工作台交付通过" if passed else row.get("verdict", "受阻")
    draw.rectangle((0, 0, canvas.width, 7), fill=BLUE if waiting else GREEN if passed else RED)
    txt(x0, 55, sid, 33, BLUE, True)
    txt(x0 + 99, 55, title_of(sid), 37, INK, True)
    txt(
        x0,
        112,
        "第二阶段工艺落点   /   "
        + ("俯视" if view == "top" else "斜视")
        + "   /   "
        + row.get("layout_label", "原始布局")
        + "   /   "
        + row.get("method", "Ours"),
        23,
        SUB,
    )
    txt(canvas.width - 38, 55, state, 29, BLUE if waiting else RED if red else GREEN, True, "rm")
    txt(canvas.width - 38, 109, "世界坐标  X / Y / Z  (m)     Y 轴向上", 21, SUB, False, "rm")
    layout = Image.open((submission or out / sid) / "views" / (view + "-layout.png")).convert("RGB")
    canvas.paste(layout.resize((w, h), Image.Resampling.LANCZOS), (x0, y0))
    visible = list(unique_paths(motions))
    for m in visible:
        line_pts = list(map(coords, m["path_m"]))
        for a, b in zip(line_pts, line_pts[1:]):
            kind = m["kind"]
            line(draw, a, b, PATH_COLOR[kind], 4 if kind == "agv_loaded" else 3, kind == "agv_empty")
    # 用各组抓放位置的平均值指示物流方向，保持同一路径的多次取放可辨。折线不是控制器轨迹。
    pairs = defaultdict(list)
    for m in motions:
        if m["kind"] != "joint_path":
            continue
        phases = m["phase"]
        start = next((phases.index(k) for k in ("pick", "receive") if k in phases), None)
        end = next((phases.index(k) for k in ("give", "release") if k in phases), None)
        if start is None or end is None:
            continue
        pairs[(m["actor"], m["source"], m["target"])].append([m["path_m"][start], m["path_m"][end]])
    for pairs_for_operation in pairs.values():
        a, b = map(coords, np.mean(pairs_for_operation, axis=0))
        if dist(a, b) > 25:
            line(draw, a, b, GREEN, 3)
    slot_pixels = set()
    for p in points:
        if group(p) != "slot" or p["role"].startswith("rack"):
            continue
        x, y = coords(p["position_m"])
        slot_pixels.add((x, y))
        draw.ellipse((x - 5, y - 5, x + 5, y + 5), fill=AMBER, outline="white", width=2)
    nodes = [coords(p["position_m"]) for p in markers]
    labels = mark_layout(nodes, (x0, y0, x0 + w, y0 + h), slot_pixels)
    for p, a, b in zip(markers, nodes, labels):
        color = COLORS[p["group"]]
        draw.line([a, b], fill="white", width=5)
        draw.line([a, b], fill=color, width=2)
    for j, (p, a, b) in enumerate(zip(markers, nodes, labels), 1):
        color = COLORS[p["group"]]
        x, y = a
        if p.get("blocked"):
            draw.ellipse((x - 20, y - 20, x + 20, y + 20), outline=RED, width=4)
        draw.ellipse((x - 6, y - 6, x + 6, y + 6), fill=color, outline="white", width=2)
        x, y = b
        draw.ellipse((x - 19, y - 19, x + 19, y + 19), fill=color, outline="white", width=2)
        txt(x, y - 1, f"{j:02}", 18, "white", True, "mm")
    # 固定米制比例尺，只在正俯视下标注 X / Z 正方向。
    k = info[view][2] * size
    unit = max(
        (m for m in [0.01, 0.025, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100] if m * k <= 141),
        default=0.01,
    )
    x, y = x0 + 28, y0 + h - 36
    draw.line([x, y, x + unit * k, y], fill=INK, width=3)
    for x1 in (x, x + unit * k):
        draw.line([x1, y - 6, x1, y + 6], fill=INK, width=2)
    txt(x + unit * k + 14, y, f"{unit:g} m", 17, SUB)
    if view == "top":
        txt(x0 + w - 26, y, "+X  向右     +Z  向下", 17, SUB, False, "rm")
    txt(right, 178, "编号与落点", 24, INK, True)
    for j, axis in enumerate("XYZ"):
        txt(right + 422 + j * 103, 178, axis, 21, SUB, True, "rm")
    draw.line([right, 207, canvas.width - 30, 207], fill=LIGHT, width=2)
    interval = min(71, (canvas.height - 342) / max(1, len(markers)))
    y = 211
    for j, p in enumerate(markers, 1):
        color = COLORS[p["group"]]
        yy = y + interval / 2
        txt(right, yy, f"{j:02}", 21, color, True)
        txt(right + 47, yy, p["name"], 18, color, True, max_width=100)
        txt(right + 151, yy, p["label"], 19, INK, max_width=173)
        for n, v in enumerate(p["position_m"]):
            txt(right + 422 + 103 * n, yy, f"{0 if abs(v)<.0005 else v:.3f}", 19, INK, False, "rm")
        y += interval
        draw.line([right, y, canvas.width - 30, y], fill="#E7ECEF", width=1)
    if y < canvas.height - 240:
        txt(right, y + 44, "工步覆盖", 19, SUB, True)
        txt(
            right + 166,
            y + 44,
            f"{len(set(p['transition'] for p in points))} 个转移    {len(points)} 条点记录",
            20,
        )
        txt(right, y + 88, "查阅明细", 19, SUB, True)
        txt(right + 166, y + 88, "按编号查坐标，逐槽和进退位见点表", 19)
    xx = x0
    y = y0 + h + 37
    for key in ("station", "work", "slot", "mobile", "blocked"):
        if key == "blocked" and not red:
            continue
        if not any(group(p) == key for p in points) and key != "blocked":
            continue
        draw.ellipse((xx, y - 6, xx + 13, y + 7), fill=COLORS[key])
        txt(xx + 23, y, GROUP[key], 19)
        xx += 212
    if any(m["kind"].startswith("agv") for m in visible):
        txt(x0 + w, y, "车体轨迹    虚线空载    实线带载", 18, SUB, False, "rm")
    else:
        txt(x0 + w, y, "连线表示物料或机构移送", 18, SUB, False, "rm")
    footer = canvas.height - 48
    draw.line([x0, footer - 34, canvas.width - 30, footer - 34], fill=LIGHT, width=2)
    if waiting:
        txt(x0, footer, "工艺点来自冻结方案。尚无工作台执行核验，连线表示工艺流向。", 21, BLUE)
    elif red:
        suffix = "。灰色编号为未执行的后续目标。" if any(p["group"] == "pending" for p in markers) else ""
        txt(x0, footer, row["reason"][:88] + suffix, 22, RED, True, max_width=canvas.width - 94)
    else:
        txt(
            x0,
            footer,
            "点位来自冻结方案。灰色设备为初始布局，多个阶段的落点叠加显示。机械臂轨迹由工作台重新求解。",
            20,
            SUB,
        )
        txt(canvas.width - 37, footer, f"{row['ticks']:,} 仿真步   /   {row['level']}", 20, GREEN, True, "rm")
    return canvas, labels


def scene_maps(out, sid, row):
    base = out / sid / "original/Ours"
    c = read_json(base / "points.json")
    req = read_json(base / "request.json")
    moves = read_json(base / "trajectory.json")
    info = backgrounds(out, sid)
    markers = key_points(c, req)
    records = []
    for view in DIR:
        sheet, labels = placed_map(out, sid, view, markers, c["points"], moves, info, row)
        folder = out / ("figures" if view == "top" else "oblique")
        folder.mkdir(exist_ok=True)
        sheet.save(folder / (sid + ".png"))
        if view == "top":
            preview = sheet.copy()
            preview.thumbnail((916, 630), Image.Resampling.LANCZOS)
            preview.save(out / sid / "views/preview.png")
        records.append(
            {"view": view, "size": list(sheet.size), "labels": [np.round(p, 1).tolist() for p in labels]}
        )
    save(out / sid / "views/anchors.json", {"points": markers, "images": records})
    return markers
