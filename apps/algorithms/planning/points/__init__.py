"""Solve world-space points on a verified DAG. A logical edge is never a measured trajectory."""

import numpy as np
from scipy.spatial.transform import Rotation
from algorithms.contracts import digest, require, Issue, save
from algorithms.scene.geometry import SceneGeometry, xyz
from .kinematics import Workspace


def problem(scene, sag, plan, execution, status, ids):
    require(
        status["status"] == "produced"
        and status["route_valid"]
        and plan["valid"]
        and plan["order_complete"]
        and status["steps_sha256"] == digest(plan)
        and status["execution_sha256"] == digest(execution),
        "STALE",
        "工步版本或执行展开不一致",
    )
    require(
        plan["scene_id"] == scene.sid
        and plan["sag_sha256"] == sag["sha256"] == digest({k: v for k, v in sag.items() if k != "sha256"})
        and sag["geometry_sources"] == scene.sources
        and ids["model_sha256"] == sag["model_sha256"] == scene.model_hash
        and ids["scene_id"] == sag["scene_id"] == scene.sid
        and set(ids["entities"]) == set(scene.devices)
        and ids["inverse"] == {v: k for k, v in ids["entities"].items()}
        and len(ids["inverse"]) == len(scene.devices)
        and all(
            sag["devices"].get(label, {}).get("position_m") == scene.position(k).tolist()
            and sag["devices"][label].get("type") == scene.type(k)
            for k, label in ids["entities"].items()
        ),
        "STALE",
        "工步、编号和几何版本不一致",
    )
    operations = [{**t, "step": s["id"]} for s in plan["steps"] for t in s["transitions"]]
    require(
        len({t["id"] for t in operations}) == len(operations)
        and all(
            t["actor"] in scene.devices and t["behavior_id"] in scene.skills(t["actor"]) for t in operations
        ),
        "BINDING",
        "无效转移或设备行为",
    )
    return {
        "schema": "process-geometry/1",
        "scene_id": scene.sid,
        "roles": plan["roles"],
        "metadata": plan["metadata"],
        "batches": plan["batches"],
        "operations": operations,
        "input_hashes": {
            "model": scene.model_hash,
            "calibration": digest(scene.sources),
            "id_map": digest(ids),
            "steps": digest(plan),
            "execution": digest(execution),
            "order": plan["order_sha256"],
            "sag": sag["sha256"],
        },
    }


class Points:
    def __init__(self, scene, problem, ids):
        self.scene, self.problem, self.labels = scene, problem, ids["entities"]
        self.roles, self.meta = problem["roles"], problem["metadata"]
        self.points = []
        self.segments = []
        self.motion = []
        self.checks = []
        self.special = {}
        self.bindings = {}

    def add(self, t, role, position, reference, origin="interface", **fields):
        name = "p" + str(len(self.points) + 1)
        self.points.append(
            {
                "id": name,
                "step": t["step"],
                "transition": t["id"],
                "actor": t["actor"],
                "label": self.labels[t["actor"]],
                "subject": t["subject"],
                "role": role,
                "frame": "scene_world_m",
                "position_m": xyz(position, reference).tolist(),
                "origin": origin,
                "reference": reference,
                **fields,
            }
        )
        return name

    def link(self, t, a, b, kind="logical", path=None):
        item = {
            "id": "e" + str(len(self.segments) + 1),
            "step": t["step"],
            "transition": t["id"],
            "subject": t["subject"],
            "from": a,
            "to": b,
            "kind": kind,
        }
        if path is not None:
            item["path_m"] = path
            self.motion.append({"transition": t["id"], "subject": t["subject"], "path_m": path, "kind": kind})
        self.segments.append(item)

    def resolve(self, ref):
        if ref in self.special:
            return self.special[ref]
        point = self.scene.point(ref)
        require(point is not None, "POINT_MISSING", "无法定位工艺接口 " + ref, reference=ref)
        return point

    def collect(self, t):
        a, b = t["from_loc"], t["to_loc"]
        start = self.resolve(a)
        first = self.add(t, "source", start, a)
        for mid in t.get("via", []):
            pos = self.resolve(mid)
            nxt = self.add(t, "seam", pos, mid)
            self.link(t, first, nxt, "loaded", [start, pos])
            start, first = pos, nxt
        end = self.resolve(b)
        target = self.add(
            t,
            "stop" if b == "scene.sorting" else "target",
            end,
            b,
            "shared_stop" if b == "scene.sorting" else "interface",
        )
        if "indexed.work" in (a, b) and t["behavior_id"] == "rotate_to_station":
            center = self.scene.position(self.roles["table"])
            sign = 1 if b == "indexed.work" else -1
            delta = (self.meta["angle"] - self.meta["home"]) % 360
            delta = delta if sign > 0 else 360 - delta
            path = [
                (
                    center + Rotation.from_euler("y", v, degrees=True).apply(np.subtract(start, center))
                ).tolist()
                for v in np.linspace(0, delta, 25)
            ]
            self.link(t, first, target, "loaded", path)
        elif t["behavior_id"].startswith("transport_to_") and not t.get("logical"):
            self.link(t, first, target, "loaded", [start, end])
        else:
            self.link(t, first, target)

    def freeze(self, error=None):
        coverage = {p["transition"] for p in self.points}
        if not error:
            require(
                coverage == {t["id"] for t in self.problem["operations"]},
                "POINT_MISSING",
                "存在缺少工艺点的转移",
            )
        result = {
            "scene_id": self.scene.sid,
            "input_hashes": self.problem["input_hashes"],
            "geometry_feasible": not error,
            "points": self.points,
            "segments": self.segments,
            "bindings": self.bindings,
            "checks": self.checks,
        }
        if error:
            result["error"] = {"code": error.code, "message": str(error), **error.details}
        result["candidate_sha256"] = digest(result)
        return result


def transfer(p):
    roles = p.roles
    s = p.scene
    robot, material, belt, receiver = (roles[k] for k in ("robot", "material", "conveyor", "support"))
    v = s.devices[belt]
    region = next(
        r
        for r in v["contract"]["type_specific_contract"]["observation_regions"]
        if r["purpose"] == "exit_arrival"
    )
    lo, hi = region["geometry"]["axis_range"]
    part = s.devices[material]
    dims = np.array([part["parameters"][k + "_m"] for k in ("length", "height", "width")])
    relative = Rotation.from_quat(v["geometry"]["world_rotation"]).inv() * Rotation.from_quat(
        part["geometry"]["world_rotation"]
    )
    extent = np.abs(relative.as_matrix()) @ dims
    local = (
        Rotation.from_quat(v["geometry"]["world_rotation"])
        .inv()
        .apply(s.position(material) - s.position(belt))
    )
    params = v["parameters"]
    center = Rotation.from_quat(v["geometry"]["world_rotation"]).inv().apply(
        np.subtract(s.point(belt + ".center"), s.position(belt))
    )
    require(
        abs(local[2] - center[2]) + extent[2] / 2 <= params["width_m"] / 2 + 0.0001
        and abs(local[0] - center[0]) + extent[0] / 2 <= params["length_m"] / 2 + 0.001
        and local[0] <= hi,
        "SUPPORT",
        "工件初始位置或朝向超出有效带面",
        device=belt,
    )
    to = s.devices[receiver]["parameters"]
    require(dims[0] <= to["length_m"] and dims[2] <= to["width_m"], "SUPPORT", "目标支承尺寸不足")
    h = params["surface_height_m"] + dims[1] / 2
    source = s.local_point(belt, [(lo + hi) / 2, h, float(local[2])])
    target = np.add(s.point(receiver + ".center"), [0, dims[1] / 2 + 0.002, 0]).tolist()
    p.special.update(
        {
            material: s.local_point(belt, [local[0], h, local[2]]),
            belt + ".pick": source,
            receiver + ".center": target,
        }
    )
    p.bindings.update(exit_band_m=[lo, hi], pick_center_m=source, placement_center_m=target)
    arm = Workspace(s.devices[robot])
    for ref, point in [(belt + ".pick", source), (receiver + ".center", target)]:
        p.checks.append({"reference": ref, **arm.check(robot, point)})
    for t in p.problem["operations"]:
        p.collect(t)


def sort(p):
    s = p.scene
    belt, carrier, arms = p.roles["main"], p.roles["pallet"], p.roles["arms"]
    start, end = np.asarray(s.point(belt + ".entry")), np.asarray(s.point(belt + ".exit"))
    length = np.linalg.norm(end - start)
    cart = s.devices[carrier]
    size = cart["geometry"]["bounds"]["size"]
    width = s.devices[belt]["parameters"]["width_m"]
    require(length >= size[0] and width >= size[2], "SUPPORT", "停靠带无法完整支承托盘")
    slots = cart["prefab"]["slots"]
    ik = {c: Workspace(s.devices[arm]) for c, arm in arms.items()}
    for cat, outlet in p.roles["outlets"].items():
        target = s.point(outlet + ".entry")
        p.checks.append(
            {"device": arms[cat], "reference": outlet + ".entry", **ik[cat].check(arms[cat], target)}
        )
    rotation = Rotation.from_quat(cart["geometry"]["world_rotation"])
    # Search full-support interval, preferring the largest margin to either edge.
    for offset in [0, 0.12, -0.12, 0.24, -0.24, 0.36, -0.36, 0.48, -0.48]:
        center = (start + end) / 2 + (end - start) * (1 - size[0] / length) * offset
        picks = {c: [] for c in arms}
        for slot in slots:
            cat = slot["appearance"]["semantic_category"]
            point = center + rotation.apply(slot["carrier_relative_position_m"])
            point[1] += slot["source_world"]["bounds"]["size"][1]
            record = ik[cat].solve(point)
            if not record:
                break
            picks[cat].append((slot["id"], point.tolist(), record))
        else:
            break
    else:
        raise Issue("TARGET_UNREACHABLE", "没有使全部槽位可达且完整支承的共同停靠位置", device=belt)
    p.special["scene.sorting"] = center.tolist()
    p.bindings.update(
        stop_m=center.tolist(),
        offset_m=float(np.linalg.norm(center - start)),
        support=belt,
        station="scene.sorting",
    )
    for t in p.problem["operations"]:
        if "category" not in t:
            p.collect(t)
            continue
        dest = p.add(t, "place", p.resolve(t["to_loc"]), t["to_loc"])
        for slot, point, record in picks[t["category"]]:
            p.checks.append({"device": t["actor"], "slot": slot, **record})
            src = p.add(t, "slot_pick", point, carrier + "." + slot, "slot_at_stop", slot=slot)
            p.link(t, src, dest)


def weld(p):
    s = p.scene
    table = p.roles["table"]
    center = s.position(table)
    turn = Rotation.from_euler("y", p.meta["angle"] - p.meta["home"], degrees=True)
    slot = np.asarray(s.point(p.roles["slot"]))
    work = center + turn.apply(slot - center)
    ports = {
        r["interface_id"]: np.asarray(r["local_frame"]["position"])
        for r in s.devices[p.roles["material"]]["contract"]["interfaces"]
        if r.get("local_frame")
    }
    weld = work + turn.apply(ports["weld"] - ports["base"])
    p.special.update({"indexed.work": work.tolist(), "indexed.weld": weld.tolist()})
    p.bindings.update(angle_deg=p.meta["angle"], home_deg=p.meta["home"])
    for t in p.problem["operations"]:
        p.collect(t)


def storage(p):
    s = p.scene
    lift = p.roles["lifts"][0]
    d = s.devices[lift]
    spec = d["contract"]["type_specific_contract"]["simulation"]
    platform = np.array(spec["platform_geometry"]["world_position"])
    size = np.array(s.devices[p.roles["material"]]["geometry"]["bounds"]["size"])
    geo = SceneGeometry(s.model[0])
    mast_meshes = set(d["node_binding"]["owned_mesh_indices"]) - set(spec["platform_meshes"])
    p.bindings["slots"] = []
    for t in p.problem["operations"]:
        if "rack.slots" not in (t["from_loc"], t["to_loc"]):
            p.collect(t)
            continue
        for number, key in enumerate(p.meta["slots"], 1):
            pos = s.point(key)
            point = p.add(t, "slot", pos, key, "rack", slot=key, batches=[number])
            loading = t["to_loc"] == "rack.slots"
            dock = t["from_loc"] if loading else t["to_loc"]
            anchor = p.add(t, "dock", s.point(dock), dock, batches=[number])
            stage = s.position(t["actor"])
            high = [pos[0], pos[1], float(stage[2])]
            path = [s.point(dock), [pos[0], s.point(dock)[1], float(stage[2])], high, pos]
            p.link(
                t,
                anchor if loading else point,
                point if loading else anchor,
                "loaded",
                path if loading else path[::-1],
            )
            if not loading:
                continue
            axis = {"rail": pos[0] - platform[0], "lift": pos[1] - s.position(lift)[1]}
            p.bindings["slots"].append({"reference": key, **axis})
            # The mast travels with the carriage. Test the load's vertical swept box in that frame.
            low = platform - size * [0.5, 0, 0.5]
            top = platform + size * [0.5, 0, 0.5]
            low[1] = min(pos[1], s.point(dock)[1])
            top[1] = max(pos[1], s.point(dock)[1]) + size[1]
            for i in mast_meshes:
                bounds = geo.bounds([i])
                overlap = np.minimum(top, bounds["max"]) - np.maximum(low, bounds["min"])
                if (overlap > 0.003).all():
                    raise Issue(
                        "TARGET_UNREACHABLE",
                        f"第 {number} 件 {lift} 带载升降至 {key} 与门架干涉，净空不足",
                        device=lift,
                        reference=key,
                        material=f"M{number:02}",
                        mesh=i,
                        available_m=bounds["min"][1] - pos[1],
                        required_m=float(size[1]),
                    )
            p.checks.append({"reference": key, "clearance": True, **axis})


def solve(scene, problem, ids, kind):
    p = Points(scene, problem, ids)
    try:
        if kind in ("transfer", "weld", "sort", "storage"):
            {"transfer": transfer, "weld": weld, "sort": sort, "storage": storage}[kind](p)
        else:
            from .families import industrial_points

            industrial_points(p, kind)
        return p.freeze(), p.motion
    except Issue as error:
        return p.freeze(error), p.motion
