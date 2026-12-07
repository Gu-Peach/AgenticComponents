"""Plot material flow between selected workpoints on the same GLB projection as the top point view."""
from collections import defaultdict

import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial.transform import Rotation

from capture_views import HEIGHT, WIDTH, apply_projection
from point_views import INK, PALETTE, draw_numbered_marks, label_font
from prepare_scene import read_json
from project_paths import RESULTS
from stage1 import fingerprint


FLOW_COLORS = ("#245d83", "#087a63", "#aa6018", "#805290", "#a33f54", "#317578", "#6d642e")


def automatic_flows(result, plan):
    """For a new run, retain point sequences within each requested use. Dependencies can join different loads."""
    points = {p["id"]: p for p in result["points"]}
    route_order = {r["id"]: r["devices"] for r in plan["routes"]}
    sequences = defaultdict(list)
    for segment in result["segments"]:
        allowed = {key for use in segment["uses"] for key in use["point_ids"]}
        paths = []
        for use in segment["uses"]:
            keys = []
            for key in use["point_ids"]:
                p = points[key]
                if p["frame"] != "scene_world_m" or key.endswith(".home"):
                    continue
                # A group of slots, grasp offsets or laser corners belongs to one operation site.
                if p.get("anchor") in allowed and points[p["anchor"]]["frame"] == "scene_world_m":
                    key = p["anchor"]
                elif p["method"] == "carrier_at_stop" and keys and points[keys[-1]].get("anchor") == p.get("anchor"):
                    continue
                if not keys or key != keys[-1]:
                    keys.append(key)
            if keys and tuple(keys) not in paths:
                paths.append(tuple(keys))
        if not paths:
            continue
        # Separate single-point uses can describe the two ends of one transfer.
        # Join only unambiguous stations on this route, never through an unrelated predecessor.
        if all(len(path) == 1 for path in paths):
            owners = defaultdict(list)
            for (key,) in paths:
                owners[points[key]["owner"]].append(key)
            order = [k for k in route_order[segment["route"]] if k in owners]
            if len(order) > 1 and set(order) == owners.keys() and all(len(rows) == 1 for rows in owners.values()):
                paths = [tuple(owners[k][0] for k in order)]
        sequences[tuple(paths)].append(segment["route"])
    flows = [{"label": ids[0], "routes": ids, "paths": [list(path) for path in paths]}
             for paths, ids in sequences.items()]
    return {"scene_id": result["scene_id"], "route_sha256": fingerprint(plan), "result_sha256": fingerprint(result),
            "flows": flows, "highlights": [], "notes": [
                "按本段用途及设备顺序绘制可定位的工位。完整分支依赖见第一阶段路线。" if flows else
                "本次路线段没有可绘制的世界系物料位置，已选接口见局部点表。"]}


def flow_selection(folder, result, plan):
    published = RESULTS / result["scene_id"] / "stage2/main-route.json"
    route_hash, result_hash = fingerprint(plan), fingerprint(result)
    for path in dict.fromkeys((folder / "main-route.json", published)):
        if not path.is_file():
            continue
        selected = read_json(path)
        if (selected["scene_id"] == result["scene_id"] and selected["route_sha256"] == route_hash
                and selected["result_sha256"] == result_hash):
            return selected
    return automatic_flows(result, plan)


def check_flows(spec, result, plan):
    world = {p["id"] for p in result["points"] if p["frame"] == "scene_world_m"}
    bound = {s["route"]: {key for use in s["uses"] for key in use["point_ids"]} for s in result["segments"]}
    if set(bound) != {r["id"] for r in plan["routes"]}:
        raise ValueError("Route and point tables refer to different segments")
    selected = set()
    for flow in spec["flows"]:
        if not flow["routes"] or not flow["paths"] or not all(flow["paths"]):
            raise ValueError(f"Missing material-flow references: {flow['label']}")
        available = set().union(*(bound[r] for r in flow["routes"]))
        used = {key for path in flow["paths"] for key in path}
        missing = used - (available & world)
        if missing:
            raise ValueError(f"Points outside the cited segments or world frame: {sorted(missing)}")
        selected.update(used)
    if set(spec["highlights"]) - selected:
        raise ValueError("Highlighted workpoint missing from the material flows")
    return selected


def layout_camera(camera, devices, world, plan, spec):
    """Fit the principal workcell, including the machines around the selected points."""
    route_ids = {key for f in spec["flows"] for key in f["routes"]}
    owners = {k for r in plan["routes"] if r["id"] in route_ids for k in r["devices"]}
    positions = [p["position_m"] for p in world]
    for k in owners:
        bounds = devices[k]["geometry"].get("bounds")
        if bounds:
            # Top projection is aligned with the X and Z axes.
            positions.extend([bounds["min"], bounds["max"]])
    if not positions:
        return camera
    basis, center, scale = camera
    xy = np.asarray(positions) @ basis[:, :2]
    lo, hi = xy.min(axis=0), xy.max(axis=0)
    space = np.array([WIDTH-70, HEIGHT-80])
    if np.all(np.maximum(center-lo, hi-center)*scale <= space/2):
        return camera
    return basis, (lo+hi)/2, min(scale, np.min(space/np.maximum(hi-lo, 1e-8)))


def belt_bend(section):
    """The registered ramp and turn centreline between the return shuttle and the truck-side belt."""
    start, center, end = (np.asarray(section[k]) for k in ("bend_start", "bend_center", "bend_end"))
    a, b = (point[[0, 2]] - center[[0, 2]] for point in (start, end))
    angle = np.arctan2(a[0]*b[1]-a[1]*b[0], a @ b)
    theta = np.linspace(0, angle, 25)
    arc = np.column_stack((center[0] + a[0]*np.cos(theta) - a[1]*np.sin(theta),
                           np.linspace(start[1], end[1], len(theta)),
                           center[2] + a[0]*np.sin(theta) + a[1]*np.cos(theta)))
    return np.vstack([section["ramp_start"], arc])


def segment_geometry(first, last, indexers, outlet):
    a, b = np.asarray(first["position_m"]), np.asarray(last["position_m"])
    owner = first["owner"]
    if (owner in indexers and first["method"] == last["method"] == "indexed_fixture"
            and first["source"] == last["source"]):
        table = indexers[owner]
        contract = table["contract"]["type_specific_contract"]
        if contract["indexing_policy"]["direction"] == "positive":
            origin = np.asarray(table["geometry"]["world_position"])
            axis = np.asarray(contract["simulation"]["axis_world"], dtype=float)
            turn = (last["angle_deg"] - first["angle_deg"]) % 360
            rotations = Rotation.from_rotvec(np.outer(np.deg2rad(np.linspace(0, turn, 33)), axis/np.linalg.norm(axis)))
            return origin + rotations.apply(a-origin)
    if outlet and owner == outlet["output_shuttle"] and last["id"] in outlet["parking_points"]:
        return np.vstack([a, belt_bend(outlet["exit_geometry"]), b])
    return np.stack([a, b])


def draw_strokes(drawing, strokes):
    draw = ImageDraw.Draw(drawing)
    mask = Image.new("L", drawing.size)
    mask_draw = ImageDraw.Draw(mask)
    for xy, color in strokes:
        line = [tuple(v) for v in xy]
        draw.line(line, fill="white", width=7, joint="curve")
        mask_draw.line(line, fill=255, width=12, joint="curve")
    for xy, color in strokes:
        draw.line([tuple(v) for v in xy], fill=color, width=3, joint="curve")
    for xy, color in strokes:
        deltas = np.diff(xy, axis=0)
        lengths = np.linalg.norm(deltas, axis=1)
        distances = np.r_[0., np.cumsum(lengths)]
        length = distances[-1]
        if length < 4:
            continue
        for ratio in ((.35, .79) if length > 300 else (.58,)):
            at = ratio*length
            i = np.searchsorted(distances, at, side="right") - 1
            unit = deltas[i]/lengths[i]
            normal = np.array([-unit[1], unit[0]])
            tip = xy[i] + (at - distances[i])*unit
            size = min(13., .46*length)
            corners = [tuple(v) for v in (tip, tip-size*unit+.44*size*normal, tip-size*unit-.44*size*normal)]
            draw.polygon(corners, fill=color)
            mask_draw.polygon(corners, fill=255)
    return np.asarray(mask)


def wrap(text, font, width):
    rows, line = [], ""
    for char in text:
        if line and font.getlength(line + char) > width:
            rows.append(line)
            line = ""
        line += char
    return [*rows, line]


def legend(marks, sequences, spec):
    count = len(marks)
    cols = 2 if count > 14 else 1
    width = 560 if cols == 2 else 446
    title, body, small = label_font(23, True), label_font(17), label_font(15)
    text = [(20, 16, "主要工艺点", title, INK)]
    dividers = []
    heights = [65]*cols
    for i, mark in enumerate(marks):
        col = i // ((count + cols-1)//cols)
        x, y = 20 + col*(width-32)//cols, heights[col]
        text.append((x, y, f"{mark['label']:02d}", body, mark["color"]))
        ids = " / ".join(p["id"] for p in mark["points"])
        for row in wrap(ids, body, (width-32)//cols-43):
            text.append((x+36, y, row, body, INK))
            y += 24
        heights[col] = y+5
    y = max(heights)+11
    dividers.append(y)
    text.append((20, y+13, "物料流向", title, INK))
    y += 56
    indent = min(width//2, max([114, *(int(body.getlength(f["label"]))+12 for f in spec["flows"])]))
    for i, (flow, paths) in enumerate(zip(spec["flows"], sequences)):
        label_lines = wrap(flow["label"], body, indent-8)
        for j, line in enumerate(label_lines):
            text.append((20, y+24*j, line, body, FLOW_COLORS[i % len(FLOW_COLORS)]))
        number_lines = []
        for path in dict.fromkeys(paths):
            numbers = " → ".join(f"{n:02d}" for n in path)
            number_lines.extend(wrap(numbers, body, width-indent-42))
        for j, line in enumerate(number_lines):
            text.append((20+indent, y+24*j, line, body, INK))
        y += 24*max(len(number_lines), len(label_lines))+8
    if spec["notes"]:
        y += 6
        dividers.append(y)
        y += 13
        for note in spec["notes"]:
            for line in wrap(note, small, width-44):
                text.append((20, y, line, small, "#496270"))
                y += 22
    panel = Image.new("RGB", (width, max(HEIGHT+76, y+16)), "white")
    d = ImageDraw.Draw(panel)
    for x, y, value, font, color in text:
        d.text((x,y), value, font=font, fill=color)
    for y in dividers:
        d.line((20, y, width-20, y), fill="#cedde1", width=1)
    return panel


def draw_main_route(path, manifest, devices, result, plan, spec, rgb, world, camera, labels):
    wanted = check_flows(spec, result, plan)
    marks, by_id = [], {}
    groups = defaultdict(list)
    for p in world:
        if p["id"] in wanted:
            groups[labels[p["id"]]].append(p)
    for n, subset in sorted(groups.items()):
        focus = any(p["id"] in spec["highlights"] for p in subset)
        mark = {"xy": apply_projection(np.asarray(subset[0]["position_m"]), camera)[:2], "points": subset,
                "label": n, "color": PALETTE["solved" if focus else "named"]}
        marks.append(mark)
        by_id.update((p["id"], mark) for p in subset)

    by_key = {p["id"]: p for p in world}
    indexers = {k: d for k, d in devices.items() if d["contract"]["device_type"] == "rotary_table"}
    outlet = next((e for e in manifest["environment"] if e["kind"] == "parallel_pallet_loading"), None)
    route_devices = {r["id"]: r["devices"] for r in plan["routes"]}
    edges, sequences = {}, []
    for i, flow in enumerate(spec["flows"]):
        paths = []
        for keys in flow["paths"]:
            numbers = []
            for k in keys:
                n = by_id[k]["label"]
                if not numbers or n != numbers[-1]:
                    numbers.append(n)
            paths.append(tuple(numbers))
            for a, b in zip(keys, keys[1:]):
                pair = (by_id[a]["label"], by_id[b]["label"])
                if pair[0] != pair[1]:
                    edges.setdefault((*pair, i), (a, b))
        sequences.append(paths)
    lanes = defaultdict(list)
    for u, v, i in edges:
        lanes[min(u,v), max(u,v)].append((u,v,i))
    strokes = []
    for (u, v, i), (a, b) in edges.items():
        follows_outlet = outlet and any(route_devices[k][-len(outlet["ramp"]):] == outlet["ramp"]
                                        for k in spec["flows"][i]["routes"])
        positions = segment_geometry(by_key[a], by_key[b], indexers, outlet if follows_outlet else None)
        xy = apply_projection(positions, camera)[:, :2].copy()
        xy[0], xy[-1] = by_id[a]["xy"], by_id[b]["xy"]
        shared = lanes[min(u,v), max(u,v)]
        if len(xy) == 2 and len(shared) > 1:
            # Separate coincident outward/return arrows while keeping their exact anchors.
            unit = (xy[-1]-xy[0])/np.linalg.norm(xy[-1]-xy[0])
            normal = np.array([-unit[1], unit[0]]) * (1 if u < v else -1)
            offset = normal * 6 * (shared.index((u,v,i)) - (len(shared)-1)/2)
            xy = np.array([xy[0], .88*xy[0]+.12*xy[1]+offset, .12*xy[0]+.88*xy[1]+offset, xy[1]])
        strokes.append((xy, FLOW_COLORS[i % len(FLOW_COLORS)]))
    drawing = Image.fromarray(rgb)
    mask = draw_strokes(drawing, strokes)
    draw_numbered_marks(ImageDraw.Draw(drawing), marks, label_font(15, True), avoid=mask)
    panel = legend(marks, sequences, spec)
    canvas = Image.new("RGB", (WIDTH+panel.width, panel.height), "white")
    canvas.paste(drawing, (0,76))
    canvas.paste(panel, (WIDTH,0))
    draw = ImageDraw.Draw(canvas)
    draw.text((22,8), manifest["name"].split("：",1)[-1] + " · 主工艺路径", font=label_font(26, True), fill=INK)
    draw.text((24,47), f"{manifest['id']}　/　俯视　　箭头表示候选工位间的流向，编号沿用工艺点俯视图。", font=label_font(16), fill=INK)
    canvas.save(path)
