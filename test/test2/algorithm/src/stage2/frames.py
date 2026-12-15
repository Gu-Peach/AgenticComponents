"""设备端点、可调区间和工步姿态的坐标系。输送带提供支承面，不用接口距离再评价阶段一。"""

from math import dist
import numpy as np
from scipy.spatial.transform import Rotation

from .geometry import Evidence, xyz
from .problem import axis, footprint
from .requirements import KNOWN_OPS
from .solvers.carrier_storage import world_point
from .solvers.contacts import UP, rotation_at


def domains(data):
    """只让有连续支承的载具停在物理带段内。双臂共同区以交接物体中心及许可偏航表示。"""
    result = {}
    for ref, b in data["bindings"].items():
        if b["type"] == "line":
            name = b["support"]
            d = data["devices"][b["payload"]]
            belt = data["belts"][name]
            entry = np.asarray(belt["entry"])
            flow = axis(belt)
            length = dist(entry, belt["exit"])
            corners = footprint(d)
            lateral = np.cross(UP, flow)
            transverse = belt["width"] / 2 - np.max(np.abs(corners @ lateral))
            # 车身由滑橇承载，车壳可以悬出带边，检查中心及沿线的前后余量。
            if b["payload"] not in data["carriers"]:
                transverse = belt["width"] / 2
            extents = corners @ flow
            lo, hi = -extents.min(), length - extents.max()
            if data["locations"][ref]["origin"] != "belt_surface":
                # 邻带只有在与当前带联动、共面、同向且相接时才能共同支承一盘。
                peers = next((v["members"] for v in data["groups"].values() if name in v["members"]), [])
                for peer in peers:
                    if peer == name or peer not in data["belts"]:
                        continue
                    track = data["belts"][peer]
                    if axis(track) @ flow < 0.9999 or track["width"] < belt["width"] - 0.005:
                        continue
                    if dist(track["exit"], entry) < 0.005:
                        lo = max(0.0, lo - dist(track["entry"], track["exit"]))
                    if dist(track["entry"], belt["exit"]) < 0.005:
                        hi = min(length, hi + dist(track["entry"], track["exit"]))
            result[ref] = {
                "low": [float(lo)],
                "high": [float(hi)],
                "base_m": xyz(entry),
                "axis": xyz(flow),
                "transverse_m": float(transverse),
                "support": name,
                "parameters": ["s_m"],
            }
        else:
            hand = next(t for t in data["operations"] if t["op"] == "handoff" and t["to_loc"] == ref)
            drop = next(t for t in data["operations"] if t["op"] == "place_held" and t["from_loc"] == ref)
            p = world_point(data, {}, hand["from_loc"])
            q = world_point(data, {}, drop["to_loc"])
            homes = np.array(
                [data["devices"][k]["geometry"]["world_position"] for k in (hand["actor"], drop["actor"])]
            )
            box = np.array(data["devices"][b["payload"]]["geometry"]["bounds"]["size"])
            radius = max(box) / 2
            start = np.mean([p, q], axis=0)
            towards = homes.mean(axis=0) - start
            towards[1] = 0
            upright = max(p[1], q[1]) + radius
            # 带间交接走廊，避免采用发布程序中已经调好的物体中点。
            start[1] = upright + radius + 0.1
            half = np.maximum(abs(p - q) * 0.45, np.array([radius, radius, radius]))
            half[1] = radius + 0.07
            half[2] = max(half[2], abs(towards[2]) * 0.45)
            yaw = b.get("yaw_deg", 0.0)
            span = b.get("half_width_deg", 0.0)
            result[ref] = {
                "low": [*xyz(start - half), yaw - span],
                "high": [*xyz(start + half), yaw + span],
                "parameters": ["x_m", "y_m", "z_m", "yaw_deg"],
                "orientation": b["orientation"],
            }
    return result


def decode(space, values):
    anchors = {}
    rotations = {}
    for ref, d in space.items():
        row = values[ref]
        if "axis" in d:
            anchors[ref] = xyz(np.array(d["base_m"]) + np.array(d["axis"]) * row[0])
        else:
            anchors[ref] = xyz(row[:3])
            rot = Rotation.from_euler("y", row[3], degrees=True) * Rotation.from_quat(d["orientation"])
            rotations[ref] = rot.as_quat().tolist()
    return anchors, rotations


def validate_anchors(data, space, values, anchors, rotations, ev):
    for ref, d in space.items():
        t = next(t for t in data["operations"] if t["to_loc"] == ref and t["op"] in ("dock", "handoff"))
        for i, (lo, hi, val) in enumerate(zip(d["low"], d["high"], values[ref])):
            if hi == lo and lo == val:
                continue
            ev.check(
                t,
                "domain",
                min(val - lo, hi - val),
                max(0.001, (hi - lo) / 2),
                reference=ref,
                parameter=d["parameters"][i],
            )
        if "axis" in d:
            ev.check(t, "transverse_support", d["transverse_m"] + 0.001, 0.05, reference=ref)
        bind = data["bindings"][ref]
        ev.bindings.append(
            {
                "kind": bind["type"],
                "reference": ref,
                "controller": bind["controller"],
                "payload": bind["payload"],
                "position_m": anchors[ref],
                **({"orientation_xyzw": rotations[ref]} if ref in rotations else {}),
            }
        )


def endpoints(data, anchors):
    """解析固定设备接口、实际过缝点、分度角和端部交付。回放时保留逻辑控制名。"""
    ev = Evidence()
    for t in data["operations"]:
        op = t["op"]
        actor = t["actor"]
        device = data["devices"][actor]
        if op not in KNOWN_OPS:
            ev.missing(t, f"未知工艺动作 {op}")
            continue
        if device["kind"] == "robot_arm" or op in (
            "lift",
            "carry_rail",
            "lift_accept_release",
            "lift_release",
            "store",
            "retrieve",
            "agv_group",
            "load_slot",
            "unload_slot",
            "park",
        ):
            continue
        source, target = t["from_loc"], t["to_loc"]
        loc = data["locations"][target]
        if op == "convey":
            if actor not in data["belts"]:
                ev.missing(t, "缺少输送支承几何")
                continue
            b = data["belts"][actor]

            def physical(ref):
                if data["locations"][ref].get("support") and data["locations"][ref]["owner"] == actor:
                    return b["exit"]
                return world_point(data, anchors, ref)

            a, p = physical(source), physical(target)
            ev.motion(t, "belt", [a, p], source=source, target=target)
            ev.add(
                t, "transport", p, "surface" if target not in anchors else "joint_search", reference=target
            )
        elif op == "seam_transfer":
            a = data["belts"][data["locations"][source]["owner"]]["exit"]
            p = data["belts"][loc["owner"]]["entry"]
            ev.add(
                t,
                "seam",
                np.mean([a, p], axis=0),
                "boundary",
                reference=target,
                from_surface=xyz(a),
                to_surface=xyz(p),
            )
            ev.motion(t, "seam", [a, p])
        elif op == "index":
            indexing = device["indexing"]
            degrees = t.get("angle_deg")
            if degrees is None:
                geometric = np.degrees(rotation_at(data, target)) % 360
                degrees = min(indexing["stations_deg"], key=lambda s: abs((s - geometric + 180) % 360 - 180))
            ev.check(t, "index_station", 0 if degrees in indexing["stations_deg"] else -1, angle_deg=degrees)
            ev.add(
                t,
                "index",
                world_point(data, anchors, target),
                "fixture",
                reference=target,
                angle_deg=degrees,
                orientation_xyzw=Rotation.from_euler("y", degrees, degrees=True).as_quat().tolist(),
            )
        elif op == "dock":
            p = world_point(data, anchors, target)
            ev.add(
                t,
                "stop",
                p,
                "joint_search" if target in anchors else "calibrated",
                reference=target,
                support=loc["owner"],
            )
        elif op == "deliver_exit":
            ev.add(
                t,
                "delivery",
                world_point(data, anchors, target),
                "delivery",
                reference=target,
                support=loc.get("support", loc["owner"]),
                batches=t["batches"],
            )
        elif op in ("source", "source_feed", "human_transfer", "assemble", "process_machine"):
            p = world_point(data, anchors, target)
            ev.add(
                t, "human" if device["kind"] == "human_operator" else op, p, "calibrated", reference=target
            )
            if target != source:
                ev.motion(t, op, [world_point(data, anchors, source), p])
        else:
            ev.missing(t, f"{actor} 未绑定工艺动作 {op}")
    return ev
