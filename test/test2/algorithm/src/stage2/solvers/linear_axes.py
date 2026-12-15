"""从轴标定和载荷几何推导对接坐标，按实际先后复查带载扫掠。"""

from math import dist

import numpy as np
from scipy.spatial.transform import Rotation

from stage1.capture_views import accessor
from .carrier_storage import slot_points, world_point
from ..geometry import Evidence, segment_box_gap, xyz
from ..problem import center, material_id


def contours(geom, data, graph):
    """从子件上表面三角网格恢复闭环。保留凹角与内孔，不用包围盒代替加工轮廓。"""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    geo = geom.load()
    result = {}
    for key, meta in graph["materials"].items():
        stock = meta.get("cut_from")
        if not stock:
            continue
        part = data["devices"][key]
        base = np.asarray(data["devices"][stock]["geometry"]["world_position"])
        top = part["geometry"]["bounds"]["max"][1]
        triangles = []
        for index in part["node_binding"]["owned_mesh_indices"]:
            node = geo.nodes[index]
            if "mesh" not in node:
                continue
            transform = np.asarray(geo.world(index)).reshape(4, 4).T
            for prim in geo.gltf["meshes"][node["mesh"]]["primitives"]:
                if prim.get("mode", 4) != 4:
                    continue
                local = accessor(geo.gltf, geom.binary, prim["attributes"]["POSITION"])
                verts = local @ transform[:3, :3].T + transform[:3, 3]
                ids = accessor(geo.gltf, geom.binary, prim["indices"]).reshape(-1, 3)
                faces = verts[ids]
                for face in faces[np.max(np.abs(faces[:, :, 1] - top), axis=1) < 1e-5]:
                    poly = Polygon(np.round(face[:, [0, 2]], 7))
                    if poly.area > 1e-10:
                        triangles.append(poly)
        shape = unary_union(triangles).simplify(1e-5, preserve_topology=True)
        if not triangles or shape.is_empty or not shape.is_valid:
            raise ValueError(f"{key} 顶面网格无闭合轮廓")
        loops = []
        for part in getattr(shape, "geoms", [shape]):
            for ring in [*part.interiors, part.exterior]:
                loops.append([xyz(np.array([x, top, z]) - base) for x, z in ring.coords])
        result[key] = loops
    return result


def limit(ev, t, value, bounds, kind, **detail):
    lo, hi = bounds
    ev.check(
        t,
        kind,
        min(value - lo, hi - value),
        max(hi - lo, 0.001),
        value_m=float(value),
        limits_m=bounds,
        **detail,
    )


def rack_axis(data, t, lift_id, state, ev, budget):
    """以滑台为母坐标系。扫掠载荷时同步扣除母轴运动，避免把随动立柱当作固定障碍。"""
    lift = data["devices"][lift_id]
    rail_id = lift["mounted_on"]
    rail = data["devices"][rail_id]
    r = rail["spec"]["simulation"]
    up = np.array([0.0, 1.0, 0.0])
    axis = Rotation.from_quat(r["root_rotation"]).apply(r["axis_local"])
    axis /= np.linalg.norm(axis)
    s = lift["spec"]["simulation"]
    frame = s["platform_geometry"]
    origin = np.asarray(frame["world_position"]) + Rotation.from_quat(frame["world_rotation"]).apply(
        s["anchor_local_m"]
    )
    pos = state.setdefault(lift_id, [0.0, 0.0])
    op = t["op"]
    load = not t.get("positioning_only")
    size = np.asarray(data["devices"][material_id(t)]["geometry"]["bounds"]["size"])
    start = origin + axis * pos[0] + up * pos[1]
    old_shift = axis * pos[0]
    ref = t["alignment"]
    if ref:
        delta = world_point(data, {}, ref) - origin
        idx = int(op == "lift")
        d = float(delta @ (up if idx else axis))
        pos[idx] = d
        target = origin + axis * pos[0] + up * pos[1]
        limit(ev, t, d, data["devices"][t["actor"]]["axis"]["limits_m"], "axis_travel", reference=ref)
        if idx:
            y = float(target[1] - lift["geometry"]["world_position"][1])
            limit(
                ev, t, y, [lift["parameters"][k] for k in ("min_height_m", "max_height_m")], "platform_height"
            )
        rate = lift["parameters"]["lift_speed_mps"] if idx else rail["parameters"]["travel_speed_mps"]
        role = "lift" if idx else "rail"
    else:
        is_pick = op == "lift_accept_release"
        ref = t["from_loc"] if is_pick else t["to_loc"]
        target = world_point(data, {}, ref)
        error = target - start
        residual = np.hypot(error @ up, error @ axis)
        tol = lift["parameters"]["position_tolerance_m"]
        ev.check(t, "axis_alignment", tol - residual, tol, residual_m=float(residual), reference=ref)
        ev.check(
            t,
            "lateral_transfer",
            lift["parameters"]["transfer_max_distance_m"] - dist(start, target),
            0.1,
            reference=ref,
        )
        platform = np.asarray(s["support_size_m"])
        ev.check(t, "platform_fit", min((platform - size)[[0, 2]]), 0.02)
        if is_pick:
            start, target = target, start
        role = "accept" if is_pick else "release"
        rate = lift["parameters"]["transfer_speed_mps"]
    point = ev.add(
        t,
        role,
        target,
        "axis_projection",
        reference=ref,
        loaded=load,
        axis_position_m={rail_id: pos[0], lift_id: pos[1]},
        support=lift_id,
    )
    ev.motion(t, "axis" if ref == t["alignment"] else "transfer", [start, target], loaded=load, reference=ref)
    ev.duration += dist(start, target) / rate
    if load:
        for i, box in enumerate(lift["mast"]):
            # 与仿真器一致，3 mm 接触带内视为接触。碰撞处另外给出未扣接触带的实际侵入量。
            budget.use("sweep_queries")
            half = size / 2
            gap, witness = segment_box_gap(
                start + up * half[1] - old_shift,
                target + up * half[1] - axis * pos[0],
                np.asarray(box["min"]) - half + 0.003,
                np.asarray(box["max"]) + half - 0.003,
            )
            ev.check(
                t,
                "loaded_sweep",
                gap,
                0.01,
                obstacle=f"{lift_id}/mast/{i}",
                point=point["id"],
                witness_m=xyz(witness + axis * pos[0]),
                physical_gap_m=gap - 0.003,
                contact_allowance_m=0.003,
            )
    ev.notes.append("横向接放按标定的虚拟移载距离校验。立柱与横梁使用相对运动扫掠，接触带 3 mm。")


def push_row(data, t, group, ev, budget):
    """由推板前缘到一排物料近侧面的有向距离求行程，每一列独立复核。"""
    d = data["devices"][t["actor"]]
    direction = np.asarray(d["axis"]["axis_world"], dtype=float)
    direction /= np.linalg.norm(direction)
    blade = d["blade"]
    face = center(blade) + direction * np.asarray(blade["size"]) / 2
    _, size, positions = slot_points(data, t, group, {}, ev)[0]
    dims = group[0][0]["size"]
    lateral = np.cross([0.0, 1.0, 0.0], direction)
    distances = []
    for ref, pos in zip(t["columns"], positions):
        delta = pos - face
        stroke = float(direction @ delta - np.abs(direction) @ dims / 2)
        distances.append(stroke)
        pick = world_point(data, {}, ref)
        err = max(abs((pick - pos) @ lateral), abs(pick[1] - pos[1] + dims[1] / 2))
        ev.check(t, "row_alignment", 0.005 - err, 0.005, residual_m=float(err), reference=ref)
        budget.use("sweep_queries")
        ev.motion(t, "push_column", [pick + [0, dims[1] / 2, 0], pos], reference=ref)
    stroke = max(distances)
    ev.check(t, "row_skew", 0.002 - (max(distances) - min(distances)), 0.002)
    ev.check(
        t,
        "blade_contact",
        min(
            face[1] + blade["size"][1] / 2 - (positions[0, 1] - dims[1] / 2),
            positions[0, 1] + dims[1] / 2 - (face[1] - blade["size"][1] / 2),
        ),
        0.01,
    )
    limit(ev, t, stroke, d["axis"]["limits_m"], "stroke", row=t["row"])
    target = face + direction * stroke
    ev.add(t, "push", target, "axis_projection", row=t["row"], stroke_m=stroke, columns=t["columns"])
    ev.motion(t, "pusher", [face, target, face], stroke_m=stroke)
    ev.duration += 2 * stroke / d["parameters"]["travel_speed_mps"]


def cut_path(data, t, ev, budget):
    machine = data["devices"][t["actor"]]
    settings = machine["spec"]["cutting"]
    anchor = world_point(data, {}, t["from_loc"])
    support = np.asarray(data["devices"][material_id(t)]["geometry"]["bounds"]["size"])
    for key, loops in data.get("contours", {}).items():
        for ring in loops:
            pos = np.asarray(ring) + anchor + [0, settings["stand_off_m"], 0]
            safe = np.array([0.0, settings["clearance_m"] - settings["stand_off_m"], 0.0])
            ev.add(t, "cut", pos[0], "mesh_contour", material=key, axes=t["axes"], reference=t["from_loc"])
            ev.motion(t, "contour", [pos[0] + safe, *pos, pos[-1] + safe], axes=t["axes"], material=key)
            budget.use("sweep_queries", len(pos) + 1)
            ev.check(
                t,
                "contour_inside",
                float((support / 2 - np.abs(pos - anchor))[:, [0, 2]].min()),
                0.01,
                material=key,
            )
            ev.check(t, "closed_contour", 0.0001 - dist(pos[0], pos[-1]), 0.0001, material=key)
            ev.duration += np.linalg.norm(np.diff(pos, axis=0), axis=1).sum() / settings["trace_speed_mps"]
            for name in t["axes"]:
                dev = data["devices"][name]
                if dev["kind"] == "lift_table":
                    bounds = [dev["parameters"][k] for k in ("min_height_m", "max_height_m")]
                    for y in (pos[:, 1].min(), pos[:, 1].max() + safe[1]):
                        limit(ev, t, y, bounds, "cut_height", axis=name)
    if not data.get("contours"):
        ev.missing(t, "未解析到板料切件的闭合轮廓")


def station_axis(data, t, ev, budget, levels):
    """仅给出已标定站位的机构用工位连线求位移，缺少限位时不宣称硬件行程已通过。"""
    k = t["actor"]
    dev = data["devices"][k]
    a, b = t["from_loc"], t["to_loc"]
    start, end = world_point(data, {}, a).copy(), world_point(data, {}, b).copy()
    par = dev["parameters"]
    role = t["op"]
    if role == "lift":
        designation = (
            "departure_height_m"
            if any(f[0] == "ready_to_depart" for f in t["effects"])
            else "loading_height_m"
        )
        start[1] = levels.get(k, start[1])
        end[1] = dev["axis"].get(designation, end[1])
        levels[k] = end[1]
        limit(ev, t, end[1], [par["min_height_m"], par["max_height_m"]], "platform_height")
        if designation not in dev["axis"]:
            ev.notes.append(f"{k} 仅有升降交接面标定，分层行程由执行器展开。")
    elif role == "carry_rail":
        owners = [data["locations"][x]["owner"] for x in (a, b)]
        if all(owner == k or data["devices"][owner].get("mounted_on") == k for owner in owners):
            travel = end - start
            horizontal = travel * [1.0, 0.0, 1.0]
            if np.linalg.norm(horizontal) > 1e-8:
                axis = dev.get("axis", {}).get("axis_world")
                if axis is None:
                    refs = [np.array(x["position"]) for x in dev["locations"].values() if "position" in x]
                    if len(refs) > 1:
                        axis = np.linalg.svd(
                            np.asarray(refs)[:, [0, 2]] - np.mean(refs, axis=0)[[0, 2]], full_matrices=False
                        )[2][0]
                        axis = [axis[0], 0.0, axis[1]]
                if axis is not None:
                    err = float(np.linalg.norm(np.cross(axis, horizontal)))
                    ev.check(t, "rail_collinearity", 0.005 - err, 0.005, residual_m=err)
            if "limits_m" not in dev.get("axis", {}):
                ev.notes.append(f"{k} 已校验工位相对位移，设备未发布绝对行程限位。")
            lift = data["devices"][owners[0]]
            if lift.get("mounted_on") == k:
                clearance = max(start[1], end[1]) + lift["parameters"]["popup_stroke_m"]
                limit(
                    ev,
                    t,
                    clearance,
                    [lift["parameters"][p] for p in ("min_height_m", "max_height_m")],
                    "transfer_height",
                )
                path = [start, start.copy(), end.copy(), end]
                path[1][1] = path[2][1] = clearance
                ev.motion(t, "lift_translate_lower", path, loaded=True)
                ev.add(t, "rail", end, "station_pair", reference=b, transfer_height_m=float(clearance))
                budget.use("sweep_queries", len(path) - 1)
                return
        else:
            role = "interchange"
            ev.check(t, "level_alignment", 0.005 - abs(start[1] - end[1]), 0.005, reference=b)
    else:
        ev.check(t, "station_residual", 0.005 - dist(start, end), 0.005, reference=b)
    ev.add(t, role, end, "station_pair", reference=b, translation_m=xyz(end - start))
    ev.motion(t, "station_transfer", [start, end], reference=b)
    ev.duration += dist(start, end) / par.get("travel_speed_mps", par.get("lift_speed_mps", 1))


def solve_axes(data, assignments, budget):
    ev = Evidence()
    state = {}
    lifts = {d["mounted_on"]: k for k, d in data["devices"].items() if d.get("mounted_on") and d.get("mast")}
    for t in data["operations"]:
        d = data["devices"][t["actor"]]
        if t["op"] == "load_slot" and d.get("blade"):
            push_row(data, t, assignments[t["id"]], ev, budget)
        if t["op"] == "process_machine" and d["spec"].get("cutting"):
            cut_path(data, t, ev, budget)
        if t["op"] not in ("lift", "carry_rail", "lift_accept_release", "lift_release"):
            continue
        k = t["actor"]
        if k in lifts or k in lifts.values():
            rack_axis(data, t, lifts.get(k, k), state, ev, budget)
        else:
            station_axis(data, t, ev, budget, state)
    return ev
