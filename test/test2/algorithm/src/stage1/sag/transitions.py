"""把设备实际发布的行为实例化为带来源和代价的有向转移。所有编号均来自本场观测。"""

from collections import defaultdict
from itertools import permutations
from math import dist

import numpy as np
from scipy.spatial.transform import Rotation

from .reach import reachable_points
from .seams import seam_distance
from .supports import add_support_links


def build_transitions(sag, rows, belts, connections):
    devices, locs = sag["devices"], sag["locations"]
    ports = defaultdict(list)
    for loc, p in locs.items():
        ports[p["owner"]].append(loc)
    edges = {}

    def add(op, actor, a, b, evidence, *, partner=None, behavior=None, **extra):
        behavior = behavior or devices[actor]["ops"].get(op)
        if not behavior or a not in locs or b not in locs:
            return
        key = (op, actor, a, b, partner, extra.get("tool_role"))
        if key in edges:
            return
        edges[key] = {
            "op": op,
            "actor": actor,
            "behavior_id": behavior,
            "from_loc": a,
            "to_loc": b,
            "cost": round(
                0.2
                + dist(locs[a]["position"], locs[b]["position"])
                + (1 if locs[a]["owner"] != locs[b]["owner"] else 0),
                4,
            ),
            "evidence": evidence,
            **({"partner": partner} if partner else {}),
            **extra,
        }

    def gap(point, bounds):
        v = np.asarray(point)
        return float(
            np.linalg.norm(
                np.maximum(0, np.maximum(np.asarray(bounds["min"]) - v, v - np.asarray(bounds["max"])))
            )
        )

    def adjacent(a, other, tolerance=0.25):
        return gap(locs[a]["position"], devices[other]["bounds"]) <= tolerance

    for actor, surface in belts.items():
        origin = np.array(surface["entry"])
        axis = np.array(surface["exit"]) - origin
        levels = {
            p: round(float((np.asarray(locs[p]["position"]) - origin) @ axis / np.linalg.norm(axis)), 3)
            for p in ports[actor]
        }
        stations = sorted(set(levels.values()))
        next_level = dict(zip(stations, stations[1:]))
        for a, b in permutations(ports[actor], 2):
            if next_level.get(levels[a]) == levels[b] or (
                levels[a] == levels[b] and locs[b]["role"] == "exit"
            ):
                behavior = (
                    "transport_to_exit"
                    if locs[b]["role"] == "exit" and "transport_to_exit" in devices[actor]["behaviors"]
                    else None
                )
                add("convey", actor, a, b, "belt_flow", behavior=behavior)
    declared = set()
    for link in connections:
        a, b = link["a"], link["b"]
        if a["role"] == b["role"] == "conveyor_end":
            for left, right in ((a, b), (b, a)):
                u, v = left["instanceId"], right["instanceId"]
                if any(p.endswith(".exit") for p in left["locations"]) and any(
                    p.endswith(".entry") for p in right["locations"]
                ):
                    declared.add(frozenset((u, v)))
                    if "accept_material" in {
                        x["behavior_id"]
                        for x in rows[v]["contract"]["transport_behaviors"]
                        if x.get("schedulable")
                    }:
                        add("seam_transfer", u, u + ".exit", v + ".entry", "declared_connection", partner=v)
    for u, v in permutations(belts, 2):
        if frozenset((u, v)) not in declared and seam_distance(belts[u], belts[v]) is not None:
            if "accept_material" in {
                x["behavior_id"] for x in rows[v]["contract"]["transport_behaviors"] if x.get("schedulable")
            }:
                add("seam_transfer", u, u + ".exit", v + ".entry", "surface_seam", partner=v)
    for actor, d in devices.items():
        kind = d["device_type"]
        if kind == "material_source_station":
            for a in ports[actor]:
                for belt in belts:
                    b = belt + ".entry"
                    if (
                        adjacent(b, actor)
                        or dist(locs[a]["position"], locs[b]["position"])
                        <= max(0.3, belts[belt]["width"] / 2) + 0.005
                    ):
                        add(
                            "source_feed", actor, a, b, "source_belt_contact", behavior=d["ops"].get("source")
                        )
        if kind == "rotary_table":
            cycle = d["cycle"]
            for a, b in zip(cycle, cycle[1:] + cycle[:1]):
                add("index", actor, a, b, "indexing_policy")
        if kind == "machine_tool":
            process = "cut" if "cutting" in rows[actor]["contract"]["type_specific_contract"] else "machine"
            sites = list(ports[actor])
            sites += [p for p in locs if locs[p]["owner"] in belts and adjacent(p, actor)]
            for a in sites:
                add("process_machine", actor, a, a, "machine_work_station", process_kinds=[process])
            if process == "cut":
                for a, b in permutations(sites, 2):
                    belt = locs[a]["owner"]
                    if (
                        belt == locs[b]["owner"]
                        and belt in belts
                        and "reverse_conveying" in devices[belt]["behaviors"]
                    ):
                        add("convey", belt, a, b, "reversible_machine_bed")
        if kind == "storage_rack":
            # 货箱可分别发布机械臂存入点和 AGV 提货点，普通货架则在原库位取回。
            pickup = actor + ".pickup"
            cells = [p for p in ports[actor] if p != pickup] or ports[actor]
            for a in cells:
                add("store", actor, a, a, "rack_cell")
                if pickup in ports[actor]:
                    add("retrieve", actor, a, pickup, "rack_pickup_port")
                else:
                    add("retrieve", actor, a, a, "rack_cell")
        if kind == "agv":
            group_load = d["load_mode"] == "confirmed_group" and any(
                v["device_type"] == "storage_rack" for v in devices.values()
            )
            pickups = [
                p
                for p in locs
                if devices[locs[p]["owner"]]["device_type"] == "storage_rack"
                or (locs[p]["owner"] in belts and locs[p]["role"] in ("exit", "dock"))
            ]
            for a in pickups:
                if group_load and devices[locs[a]["owner"]]["device_type"] != "storage_rack":
                    continue
                pickup = locs[a]["owner"] + ".pickup"
                if group_load and pickup in locs and pickup != a:
                    continue
                regions = d.get("activity_regions", [])
                position = np.asarray(locs[a]["position"])[[0, 2]]
                radius = max(d["bounds"]["size"][0], d["bounds"]["size"][2]) / 2
                if regions and not any(
                    np.all(position >= np.asarray(box["min"])[[0, 2]] - radius)
                    and np.all(position <= np.asarray(box["max"])[[0, 2]] + radius)
                    for box in regions
                ):
                    continue
                for b in ports[actor]:
                    add("agv_group", actor, a, b, "mobile_dock_candidate", rack_pickup=group_load)
            for a in ports[actor]:
                for b in locs:
                    if (
                        locs[b]["owner"] in belts
                        and locs[b]["role"] == "entry"
                        and adjacent(a, locs[b]["owner"], 0.5)
                    ):
                        add("agv_group", actor, a, b, "unload_belt_contact")
            if not group_load:
                # 地面导航点是车体中心，载具中心另有半车身及半载具的叉取偏移。
                vehicle = max(d["bounds"]["size"][::2])
                load = max((max(devices[c]["bounds"]["size"][::2]) for c in sag["carriers"]), default=0)
                for a in ports[actor]:
                    for b in locs:
                        if locs[b]["owner"] not in belts or locs[b]["role"] not in ("entry", "dock"):
                            continue
                        gap_xz = dist(locs[a]["position"][::2], locs[b]["position"][::2])
                        if gap_xz <= (vehicle + load) / 2:
                            add("agv_group", actor, a, b, "mobile_dock_candidate", offset_m=round(gap_xz, 4))
        if kind in ("linear_rail", "lift_table"):
            axis = d.get("mounted_on")
            if axis and any(locs[p].get("axis_position") for p in ports[actor]):
                for a, b in permutations(ports[actor], 2):
                    if locs[a].get("axis_position") and locs[b].get("axis_position"):
                        add("carry_rail", axis, a, b, "mounted_tool_tcp", partner=actor)
            if d.get("ports"):
                for a, b in d["ports"]:
                    if a not in locs or b not in locs:
                        continue
                    release = locs[a]["owner"] == actor
                    behavior = "release_material" if release else "accept_material"
                    if behavior in d["behaviors"]:
                        add(
                            "lift_release" if release else "lift_accept_release",
                            actor,
                            a,
                            b,
                            "declared_transfer_port",
                            behavior=behavior,
                        )
            if (
                d.get("mounted_on")
                or d.get("transfer_kind")
                or any(v.get("mounted_on") == actor for v in devices.values())
            ):
                continue
            op = "carry_rail" if kind == "linear_rail" else "lift"
            for a, b in permutations(ports[actor], 2):
                add(op, actor, a, b, "published_axis_points")
            for a in ports[actor]:
                for b, p in locs.items():
                    if p["owner"] not in belts or p["role"] not in ("entry", "exit", "dock"):
                        continue
                    if adjacent(a, p["owner"]) or adjacent(b, actor):
                        receive = "lift_accept_release" if kind == "lift_table" else op
                        if p["role"] != "entry":
                            add(receive, actor, b, a, "axis_dock_contact")
                        if p["role"] != "exit":
                            behavior = (
                                "release_material"
                                if kind == "lift_table"
                                and any(
                                    v.get("behavior_id") == "release_material" and v.get("schedulable")
                                    for v in rows[actor]["contract"]["transport_behaviors"]
                                )
                                else d["ops"].get(op)
                            )
                            add(op, actor, a, b, "axis_dock_contact", behavior=behavior)

    # 轨道与升降台共同接驳。用安装配对、轴向行程、平台跨度与高度筛选实际工位。
    for link in connections:
        pair = {link[k]["role"]: link[k]["instanceId"] for k in ("a", "b")}
        rail, lift = pair.get("carriage_mount"), pair.get("mount_base")
        if (
            not rail
            or not lift
            or devices[rail]["device_type"] != "linear_rail"
            or devices[lift]["device_type"] != "lift_table"
        ):
            continue
        rs = rows[rail]["contract"]["type_specific_contract"].get("simulation", {})
        ls = rows[lift]["contract"]["type_specific_contract"].get("simulation", {})
        if not rs.get("axis_local") or not rs.get("limits_m") or not ls.get("platform_geometry"):
            continue
        handler = rows[lift]["contract"]["type_specific_contract"].get("handler", {})
        if handler and handler.get("stroke_m") is None:
            sag["issues"].append(
                {"actor": lift, "reason": "横向接放料行程未标定，超出台面跨度的货位不能确认为可达"}
            )
        axis = Rotation.from_quat(rs["root_rotation"]).apply(rs["axis_local"])
        axis = axis / np.linalg.norm(axis)
        platform = ls["platform_geometry"]
        base = np.array(platform["world_position"]) + Rotation.from_quat(platform["world_rotation"]).apply(
            ls["anchor_local_m"]
        )
        side = max(ls.get("support_size_m", [0.5])) / 2 + 0.25 + float(handler.get("stroke_m") or 0)
        docks = []
        for p, info in locs.items():
            if info["owner"] not in belts and devices[info["owner"]]["device_type"] != "storage_rack":
                continue
            delta = np.array(info["position"]) - base
            s = float(delta @ axis)
            sideways = delta - axis * s
            if (
                rs["limits_m"][0] - 0.05 <= s <= rs["limits_m"][1] + 0.05
                and ls["limits_m"][0] - 0.05 <= delta[1] <= ls["limits_m"][1] + 0.05
                and np.linalg.norm(sideways[[0, 2]]) <= side
            ):
                docks.append(p)
        for a, b in permutations(docks, 2):
            if locs[a]["owner"] != locs[b]["owner"]:
                add("lift", lift, a, b, "mounted_axis_travel", partner=rail)
    if sag.get("support_meshes"):
        add_support_links(sag, add)
    reaches = {}
    for actor, d in devices.items():
        kind = d["device_type"]
        if kind not in ("robot_arm", "human_operator"):
            continue
        sites = {
            k: v
            for k, v in locs.items()
            if v["role"] == "handoff"
            or devices[v["owner"]]["device_type"] not in ("robot_arm", "human_operator")
        }
        reach, issue = reachable_points(
            kind, rows[actor], sites, d.get("arm_span"), probes=d.setdefault("reach", {})
        )
        probes = {
            p: {"position": v["assembly_probe"], "role": "fixture"}
            for p, v in sites.items()
            if "assembly_probe" in v
        }
        if probes and kind == "robot_arm":
            extra, _ = reachable_points(kind, rows[actor], probes, probes=d.setdefault("assembly_reach", {}))
            for point, (cost, basis) in extra.items():
                if basis == "position_ik" and point not in reach:
                    reach[point] = (cost, "assembly_mate_ik")
        if issue:
            sag["issues"].append({"actor": actor, "reason": issue})
        reaches[actor] = reach
        op = "transfer" if kind == "robot_arm" else "human_transfer"
        for a, b in permutations(reach, 2):
            if locs[a]["owner"] == locs[b]["owner"] or locs[b]["role"] == "exit":
                continue
            score = round(reach[a][0] + reach[b][0], 3)
            evidence = (
                "walk_zone_unverified"
                if any(reach[p][1] == "walk_zone_unverified" for p in (a, b))
                else "sampled_fk" if any(reach[p][1] == "sampled_fk" for p in (a, b)) else reach[b][1]
            )
            add(op, actor, a, b, evidence, reach_cost=score)
        for a in reach:
            if locs[a]["role"] == "tool_rack":
                add("tool_take", actor, a, a, reach[a][1])
                add("tool_return", actor, a, a, reach[a][1])
            if locs[a]["role"] in ("fixture", "station", "dock", "work"):
                kinds = {
                    "weld_tool": "weld",
                    "spot_weld_tool": "weld",
                    "fastening_tool": "fasten",
                    "press_tool": "press",
                }
                capability = (
                    sag["operators"].get(kind, {}).get("process_tool", {}).get("requires_interface_match", {})
                )
                for role, process in kinds.items():
                    if role in capability.get("actor_roles", []) and set(
                        capability.get("target_roles", [])
                    ).intersection(d["interfaces"].get(role, [])):
                        add("process_tool", actor, a, a, reach[a][1], process_kinds=[process], tool_role=role)
    # 共同可达的同一位置才生成双臂交接，后继放件行为也须由接料臂发布。
    for a, b in permutations(reaches, 2):
        if "handoff" not in devices[a]["ops"] or "place_held" not in devices[b]["ops"]:
            continue
        for point in sorted(reaches[a].keys() & reaches[b].keys()):
            if locs[point]["role"] != "handoff":
                continue
            for src in reaches[a]:
                if src != point:
                    add("handoff", a, src, point, "workspace_overlap", partner=b)
            for dst in reaches[b]:
                if locs[dst]["owner"] != locs[point]["owner"] and locs[dst]["role"] != "exit":
                    add("place_held", b, point, dst, reaches[b][dst][1])
    ranked = defaultdict(list)
    for e in edges.values():
        if "reach_cost" in e:
            ranked[e["from_loc"], e["to_loc"]].append(e)
    for group in ranked.values():
        for i, e in enumerate(sorted(group, key=lambda e: (e["reach_cost"], e["actor"])), 1):
            e["reach_rank"] = i
            e["cost"] += e["reach_cost"]
    return sorted(
        edges.values(), key=lambda e: (e["actor"], e["op"], e["from_loc"], e["to_loc"], e.get("partner", ""))
    )
