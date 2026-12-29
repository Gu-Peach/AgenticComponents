"""Kinematic endpoints for industrial layouts and walkable floor routing."""

from heapq import heappop, heappush
import math
import numpy as np
from scipy.spatial.transform import Rotation
from algorithms.contracts import Issue, require
from algorithms.scene.geometry import SceneGeometry


def push_geometry(p, e):
    s = p.scene

    def spec(key):
        return s.devices[key]["contract"]["type_specific_contract"]["simulation"]

    lift = spec(e["lift"])
    blade = spec(e["pusher"])
    dock = p.resolve(e["dock"])
    for level, key in [("low", "loading_height_m"), ("high", "departure_height_m")]:
        p.special["platform." + level] = [dock[0], lift[key], dock[2]]
        p.bindings[level] = lift[key]
    geom = SceneGeometry(s.model[0])
    mesh = geom.resolve(blade["blade_mesh"])
    face = geom.bounds([mesh])["min"][2]
    cart = p.roles["carrier"]
    shape = s.devices[cart]["prefab"]["slots"][0]["material_template"]
    box = s.devices[shape]["geometry"]["bounds"]
    q = (
        Rotation.from_quat(e["carton_orientation"])
        * Rotation.from_quat(s.devices[shape]["geometry"]["world_rotation"]).inv()
    )
    width = (np.abs(q.as_matrix()) @ np.array(box["size"]))[2]
    strokes = []
    for i, row in enumerate(p.meta["rows"], 1):
        for j, slot in enumerate(row):
            delta = np.array(s.point(cart + "." + slot)) - s.position(cart)
            dest = (p.special["platform.low"] + delta).tolist()
            p.special["row." + str(i) + "." + str(j)] = dest
            if j == 0:
                p.special["row." + str(i)] = dest
        stroke = face - p.special["row." + str(i)][2] - width / 2
        require(
            blade["limits_m"][0] <= stroke <= blade["limits_m"][1], "TARGET_UNREACHABLE", "横推行程超过限位"
        )
        strokes.append(float(stroke))
    p.bindings["strokes"] = strokes


def weld_targets(p, e):
    s = p.scene
    root, part = (s.devices[e[k]] for k in ("root", "member"))
    r, m = (d["contract"]["type_specific_contract"] for d in (root, part))
    fit = r["assembly"]["members"][0]
    a = Rotation.from_quat(root["geometry"]["world_rotation"])
    b = Rotation.from_quat(part["geometry"]["world_rotation"])
    match = fit["match"]
    anchor = np.asarray(p.resolve(e["dock"])) + a.apply(
        r["process_points"]["frames"][match["other_point"]]["position_m"]
    )
    origin = anchor - b.apply(m["process_points"]["frames"][match["point"]]["position_m"])
    for op in e["operations"]:
        port = next(port for port in part["contract"]["interfaces"] if port["interface_id"] == op["point"])
        p.special["weld." + op["point"]] = (origin + b.apply(port["local_frame"]["position"])).tolist()


def navigation(scene, actor):
    e = scene.manifest["environment"][0]
    if "nav" in e:
        return e["nav"]
    nav = scene.devices[actor]["contract"]["type_specific_contract"]["navigation"]
    geom = SceneGeometry(scene.model[0])

    def rectangle(name):
        b = geom.bounds(geom.meshes([geom.resolve(name)]))
        return [b["min"][0], b["min"][2], b["max"][0], b["max"][2]]

    return {"grid": 0.18, **{k: [rectangle(x) for x in nav[k]] for k in ("regions", "obstacles")}}


def navigate(scene, actor, start, end):
    floor = navigation(scene, actor)
    step = floor["grid"]

    def pos(key):
        return start[0] + key[0] * step, start[2] + key[1] * step

    def allowed(x, z):
        return any(a <= x <= c and b <= z <= d for a, b, c, d in floor["regions"]) and not any(
            a - 0.35 <= x <= c + 0.35 and b - 0.35 <= z <= d + 0.35 for a, b, c, d in floor["obstacles"]
        )

    def distance(key):
        return math.dist(pos(key), (end[0], end[2]))

    stack = [(0, 0, (0, 0))]
    parent = {(0, 0): None}
    cost = {(0, 0): 0}
    require(allowed(start[0], start[2]) and allowed(end[0], end[2]), "NAV", "移动端点不在通行域")
    while stack and len(parent) < 300000:
        _, length, key = heappop(stack)
        if length > cost[key]:
            continue
        if distance(key) <= step:
            points = [end]
            last = None
            while parent[key] is not None:
                prev = parent[key]
                delta = key[0] - prev[0], key[1] - prev[1]
                if last != delta:
                    x, z = pos(key)
                    points.append([x, start[1], z])
                last = delta
                key = prev
            points.append(start)
            return points[::-1]
        for u, v in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
            nxt = key[0] + u, key[1] + v
            if length + 1 >= cost.get(nxt, 1e9) or not allowed(*pos(nxt)):
                continue
            parent[nxt] = key
            cost[nxt] = length + 1
            heappush(stack, (length + 1 + distance(nxt) / step, length + 1, nxt))
    raise Issue("TARGET_UNREACHABLE", "AGV 无可通行路径", device=actor)


def resolve_line(p, kind):
    e = p.roles["line"]
    if kind == "push":
        push_geometry(p, e)
    if kind == "line_weld":
        weld_targets(p, e)
    if kind == "index":
        p.bindings["station_increment_deg"] = p.meta["degrees"]


def special_path(p, t):
    if "row" in t:
        n = t["row"]
        for j, col in enumerate(p.roles["line"]["columns"]):
            ref = "row." + str(n + 1) + "." + str(j)
            a = p.resolve(col)
            b = p.resolve(ref)
            first = p.add(t, "push_start", a, col)
            second = p.add(
                t,
                "slot_place",
                b,
                ref,
                "row_push",
                slot=p.meta["rows"][n][j],
                axis_position_m={t["actor"]: p.bindings["strokes"][n]},
            )
            p.link(t, first, second, "loaded", [a, b])
        return True
    if "variants" in t:
        for batch, ref in enumerate(t["variants"], 1):
            initial = p.add(t, "stock", p.resolve(ref), ref, batches=[batch])
            place = p.add(t, "load", p.resolve(t["to_loc"]), t["to_loc"], batches=[batch])
            p.link(t, initial, place)
        return True
    if t["behavior_id"] == "transport_group" or t.get("arc"):
        start, end = p.resolve(t["from_loc"]), p.resolve(t["to_loc"])
        a = p.add(t, "source", start, t["from_loc"])
        b = p.add(t, "target", end, t["to_loc"])
        if t.get("arc"):
            center = p.scene.position(t["actor"])
            vec = np.array(start) - center
            delta = p.meta["degrees"]

            def turn(angle):
                return (center + Rotation.from_euler("y", angle, degrees=True).apply(vec)).tolist()

            if np.linalg.norm(np.subtract(turn(delta), end)) > np.linalg.norm(np.subtract(turn(-delta), end)):
                delta = -delta
            path = [turn(a) for a in np.linspace(0, delta, 17)]
            path[-1] = end
        else:
            path = navigate(p.scene, t["actor"], start, end)
            previous = p.bindings.get("last_vehicle")
            if previous and previous != start:
                home = p.add(t, "empty", previous, t["actor"] + ".previous", "vehicle")
                p.link(t, home, a, "empty", navigate(p.scene, t["actor"], previous, start))
            p.bindings["last_vehicle"] = end
        p.link(t, a, b, "loaded", path)
        return True
    return False
