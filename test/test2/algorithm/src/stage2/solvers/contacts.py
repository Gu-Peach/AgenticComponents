"""按设备契约把工件支承面、工装及抓取帧换算为工具目标。只读选中的转移与静态标定。"""

from math import dist
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.transform import Rotation as R

from ..geometry import xyz
from ..problem import axis, center, material_id, world_offset
from .carrier_storage import slot_points, world_point

UP = np.array([0.0, 1.0, 0.0])
PAD = 0.025


def interface(d, key):
    return next((x["local_frame"] for x in d["interfaces"] if x.get("interface_id") == key), None)


def frames(d):
    return d["spec"].get("process_points", d["spec"].get("grasping", {})).get("frames", {})


def height(d):
    f = frames(d)
    if "mate" in f and "grip" in f:
        return dist(f["mate"]["position_m"], f["grip"]["position_m"])
    return d["spec"].get("fixture_fit", {}).get("flat_size_m", d["geometry"]["bounds"]["size"])[1]


def direction(p, q):
    delta = np.asarray(q) - p
    return delta / max(1.0e-12, np.linalg.norm(delta))


def rotation_at(data, ref):
    """以实际工位半径方向恢复相对于首工位的转角，角号由世界 Y 轴确定。"""
    turn = data["locations"][ref]["owner"]
    dev = data["devices"][turn]
    pivot = np.asarray(dev["geometry"]["world_position"])
    home = next((p["from_loc"] for p in data["operations"] if p["op"] == "index" and p["actor"] == turn), ref)
    a, b = [world_point(data, {}, k) - pivot for k in (home, ref)]
    a[1] = b[1] = 0
    return float(np.arctan2(np.cross(a, b)[1], a @ b))


def workstation(data, t, anchors):
    """同一转台上多个嵌套物料的接触高度继承自相邻配合面。"""
    key = material_id(t)
    dev = data["devices"][key]
    ref = t["to_loc"] if t["op"] == "assemble" else t["from_loc"]
    pos = world_point(data, anchors, ref)
    owner = data["locations"][ref]["owner"]
    turn = data["devices"][owner]
    if turn["kind"] == "rotary_table":
        angle = rotation_at(data, ref)
        rotation = R.from_rotvec(UP * angle)
        if not dev["spec"].get("fixture_fit"):
            tool = t.get("tool_role", "").removesuffix("_tool")
            site = interface(dev, tool)
            if site:
                return pos + rotation.apply(site["position"])
        stack = 0.0
        for step in data["operations"]:
            if step["op"] != "assemble" or data["locations"][step["to_loc"]]["owner"] != owner:
                continue
            part = data["devices"][material_id(step)]
            if material_id(step) == key:
                break
            members = part["spec"].get("assembly", {}).get("members", [])
            components = data["materials"][material_id(step)].get("components", [])
            if key in components and any("position_m" in item for item in members):
                # 位置型配合跟随母件平放姿态；多件拼装不累加并列件的高度。
                member = next((m for m in members if m.get("material") == key), None)
                if member and "position_m" in member:
                    flat = R.from_quat(part["spec"]["fixture_fit"]["flat_rotation"])
                    delta = flat.apply(member["position_m"])
                    return pos + rotation.apply(delta) + UP * (height(part) / 2 + height(dev) / 2)
            stack += height(part)
        return pos + UP * (stack + height(dev))
    # 固定夹具的附属工件有独立的装配面。加工基准可能仍写在主件上。
    assembly = next(
        (
            s
            for s in data["operations"]
            if s["op"] == "assemble"
            and material_id(s) == key
            and data["locations"][s["to_loc"]]["owner"] == owner
        ),
        None,
    )
    if assembly:
        pos = world_point(data, anchors, assembly["to_loc"])
    return pos + UP * height(dev)


def moving_fixture(data, anchors):
    """在随行载具上求解装配配合、工件抓取点和多个工具的工艺接口配对。"""
    result = {}
    for r, b in data["bindings"].items():
        if b["type"] != "line" or b["payload"] in data["carriers"]:
            continue
        parent = data["devices"][b["payload"]]
        for t in data["operations"]:
            if t["op"] != "assemble" or t["to_loc"] != r:
                continue
            part = data["devices"][material_id(t)]
            mate = world_point(data, anchors, r) + world_offset(parent, frames(parent)["mate"]["position_m"])
            member = next(x for x in parent["spec"]["assembly"]["members"] if x["material"] == material_id(t))
            rotation = R.from_quat(member["rotation_quaternion"]) * R.from_quat(
                part["geometry"]["world_rotation"]
            )
            local = frames(part)
            origin = mate - rotation.apply(local["mate"]["position_m"])
            result[t["id"]] = origin + rotation.apply(local["grip"]["position_m"])
            tools = [
                p
                for p in data["operations"]
                if p["op"] == "process_tool" and p["from_loc"] == r and p["subject"] == t["subject"]
            ]
            contacts = [
                origin + rotation.apply(f["local_frame"]["position"])
                for f in part["interfaces"]
                if f.get("interface_id") != "mount_base" and "local_frame" in f
            ]
            if len(contacts) < len(tools):
                raise ValueError(f"{r} 上加工接口不足")
            if tools:
                cost = [
                    [
                        dist(data["devices"][s["actor"]]["geometry"]["world_position"], point)
                        for point in contacts
                    ]
                    for s in tools
                ]
                rows, cols = linear_sum_assignment(cost)
                for i, j in zip(rows, cols):
                    result[tools[i]["id"]] = contacts[j]
    return result


def calibrated(d, ref):
    return d["locations"].get(ref, {}).get("reference", "")


def supported_center(data, ref, anchors, dims):
    """固定抓放点是工件底面或卡盘中心。只有交付带的入口边界需把工件向带内移。"""
    owner = data["locations"][ref]["owner"]
    d = data["devices"][owner]
    p = world_point(data, anchors, ref).copy()
    if calibrated(d, ref) == "workpiece_center_at_chuck":
        return p
    if (
        owner in data["belts"]
        and data["locations"][ref]["role"] == "entry"
        and calibrated(d, ref) != "material_bottom_center"
    ):
        belt = data["belts"][owner]
        # 接收带仅声明端部时，工作台按载荷包围盒对角线和 20 mm 接收余量内缩。
        # 与 SceneRuntimeAssembler 的放件约定一致。已经标定的底面中心不得再次内缩。
        p += axis(belt) * (np.linalg.norm(dims) + 0.02)
    return p + UP * dims[1] / 2


def grasp_slot(data, t, group, c, dims):
    if len(group) == 1 and group[0]["preloaded"]:
        single = group[0]
        material = data["devices"][single["material_template"]]
        grasp = material["spec"].get("grasping", {})
        g = grasp.get("frames", {}).get(grasp.get("preferred_grasp"))
        if g:
            source = data["devices"][t["carrier"]]["slots"][single["slot_id"]]["source_world"]
            rot = R.from_quat(source["world_rotation"])
            return (
                c
                + np.array(source["world_position"])
                - center(source["bounds"])
                + rot.apply(np.asarray(g["position_m"]) - PAD * np.asarray(g["approach_axis"]))
            )
    return c + UP * (dims[1] / 2 + PAD)


def handover(data, t, anchors, rotations, ev):
    ref = t["to_loc"] if t["op"] == "handoff" else t["from_loc"]
    op = next(q for q in data["operations"] if q["op"] == "handoff" and q["to_loc"] == ref)
    d = data["devices"][material_id(t)]
    grip = frames(d)
    keys = op["grasp_regions"]
    middle = np.mean([grip[name]["position_m"] for name in keys], axis=0)
    rotation = R.from_quat(rotations[ref])
    field = grip[keys[int(t["op"] != "handoff")]]
    normal = -np.asarray(field["approach_axis"], dtype=float)
    contact = np.asarray(field["position_m"]) + normal * 0.017
    position = world_point(data, anchors, ref)
    tcp = position + rotation.apply(contact - middle)
    axis = rotation.apply(normal)
    if t["op"] == "handoff":
        ev.add(
            t,
            "handoff",
            position,
            "joint_search",
            reference=ref,
            partner=t["partner"],
            orientation_xyzw=rotation.as_quat().tolist(),
            material_origin_m=xyz(position - rotation.apply(middle)),
        )
        return world_point(data, anchors, t["from_loc"]) + contact, tcp, UP, axis
    release = data["devices"][data["locations"][t["to_loc"]]["owner"]]["locations"][t["to_loc"]]
    inverted = R.from_quat(release["material_pose"]["orientation_quaternion"])
    bottom = min(inverted.apply(grip[key]["position_m"])[1] for key in keys)
    drop = world_point(data, anchors, t["to_loc"]) + inverted.apply(contact) - UP * bottom
    return tcp, drop, axis, UP


def tasks(data, operations, assignments, anchors, rotations, ev):
    """按实际操作划分独立的末端路径；每个抓取动作保存原槽和批次。"""
    fixture = moving_fixture(data, anchors)
    plans = []
    for t in operations:
        actor = t["actor"]
        device = data["devices"][actor]
        if device["kind"] != "robot_arm":
            continue
        arm = device["parameters"]
        lift = arm["lift_height"]
        op = t["op"]
        work = data["devices"][material_id(t)]
        source, target = t["from_loc"], t["to_loc"]
        meta = {"source": source, "target": target, "batches": t["batches"]}

        def add(poses, **extra):
            plans.append((t, [(name, np.asarray(x)) for name, x in poses], {**meta, **extra}))

        def carry(x, y, up=UP, out=UP, **extra):
            h = max(x[1], y[1]) + lift
            a, b = x + up * lift, y + out * lift
            # 定向抓取只能沿接口法向进退，不能把瓶体的头尾接近误作竖直抓取。
            if abs(up[1]) < 0.8:
                a = x + up * min(0.08, lift)
            if abs(out[1]) < 0.8:
                b = y + out * min(0.08, lift)
            high_a = a.copy()
            high_b = b.copy()
            high_a[1] = high_b[1] = h
            path = [
                ("approach", a),
                ("pick", x),
                ("raise", high_a),
                ("above", high_b),
                ("release", y),
                ("retreat", b),
            ]
            if op == "handoff":
                path = [
                    ("approach", x + up * 0.09),
                    path[1],
                    ("raise", x + up * 0.22),
                    ("give", y),
                    ("retreat", y + out * 0.09),
                ]
            if op == "place_held":
                path = [
                    ("approach", x + up * 0.09),
                    ("receive", x),
                    ("above", y + out * 0.09),
                    path[4],
                    ("retreat", y + out * 0.09),
                ]
            add(path, start_axis=xyz(-up), end_axis=xyz(-out), **extra)

        if op in ("load_slot", "unload_slot"):
            groups = assignments[t["id"]]
            for j, (c, dims, _) in enumerate(slot_points(data, t, groups, anchors, ev)):
                contact = grasp_slot(data, t, groups[j], c, dims)
                slots = [s["slot_id"] for s in groups[j]]
                ref = source if op == "load_slot" else target
                other = supported_center(data, ref, anchors, dims)
                tcp = other + UP * (dims[1] / 2 + PAD)
                start_normal, end_normal = UP, UP
                extra = {}
                if t.get("oriented_support"):
                    mesh = t["oriented_support"][slots[0]]
                    pose = data["devices"][data["locations"][ref]["owner"]]["locations"][ref]["material_pose"]
                    turn = R.from_quat(pose["orientation_quaternion"])
                    other = other + UP * (mesh["origin_above_surface_m"] - dims[1] / 2)
                    tcp = other + turn.apply(contact - c) + UP * 0.008
                    grasp = work["spec"].get("grasping", {})
                    frame = grasp.get("frames", {}).get(grasp.get("preferred_grasp"))
                    if frame:
                        start_normal = -world_offset(work, frame["approach_axis"])
                    end_normal = turn.apply(start_normal)
                    extra = {
                        "support_offset_m": mesh["origin_above_surface_m"],
                        "size_m": mesh["size_m"],
                        "orientation_xyzw": turn.as_quat().tolist(),
                    }
                elif op == "unload_slot" and data["locations"][ref]["role"] == "entry":
                    # 上方松爪留有 8 mm 下降余量，落稳后的物料中心仍以带面为准。
                    tcp += UP * 0.008
                if t.get("grips") is not None:
                    # 成组码垛时 TCP 定义在组合体上表面，工具没有单件虚拟捕获偏置。
                    contact = c + UP * dims[1] / 2
                    tcp = other + UP * dims[1] / 2
                    lift = min(0.17, lift)
                ev.add(
                    t,
                    "supply" if op == "load_slot" else "deposit",
                    other,
                    "support_transform",
                    reference=ref,
                    slots=slots,
                    **extra,
                )
                x, y = (tcp, contact) if op == "load_slot" else (contact, tcp)
                carry(x, y, start_normal, end_normal, slots=slots, size_m=xyz(dims), grip=j + 1)
        elif op in ("handoff", "place_held"):
            x, y, up, out = handover(data, t, anchors, rotations, ev)
            carry(x, y, up, out, frame=t.get("grasp_regions"), handoff=True)
        elif op in ("tool_take", "tool_return"):
            owner = data["locations"][source]["owner"]
            ref = next((k for k in data["devices"][owner]["locations"] if k.endswith(".coupling")), source)
            p = world_point(data, anchors, ref)
            add([("approach", p + UP * lift), (op, p), ("retreat", p + UP * lift)], reference=ref)
        elif op == "process_tool":
            pt = fixture[t["id"]] if t["id"] in fixture else workstation(data, t, anchors)
            add(
                [("approach", pt + UP * lift), ("process", pt), ("retreat", pt + UP * lift)],
                tool=t.get("tool_role"),
            )
        elif op in ("transfer", "assemble"):
            size = np.asarray(
                work["spec"].get("fixture_fit", {}).get("flat_size_m", work["geometry"]["bounds"]["size"])
            )
            ends = [data["devices"][data["locations"][r]["owner"]] for r in (source, target)]
            if any("spindle_axis" in d for d in ends):
                # 卡盘的轴来自主轴网格的局部坐标。装夹中心与带上物料底面相差半个工件高度。
                u, v = [np.asarray(d.get("spindle_axis", UP)) for d in ends]

                def at(ref, device, normal):
                    base = world_point(data, anchors, ref)
                    depth = height(work) + 0.017 - (size[1] / 2 if "spindle_axis" in device else 0)
                    return base + normal * depth

                x, y = at(source, ends[0], u), at(target, ends[1], v)
                add(
                    [
                        ("approach", x + 0.09 * u),
                        ("pick", x),
                        ("raise", x + 0.12 * u),
                        ("above", y + 0.17 * v),
                        ("release", y),
                        ("retreat", y + 0.09 * v),
                    ],
                    size_m=xyz(size),
                    start_axis=xyz(-u),
                    end_axis=xyz(-v),
                )
                continue
            parent = data["materials"][material_id(t)].get("cut_from")
            if parent:
                mother = data["devices"][parent]
                relative = center(work["geometry"]["bounds"]) - np.asarray(
                    mother["geometry"]["world_position"]
                )
                x = world_point(data, anchors, source) + relative + UP * (size[1] / 2 + PAD)
                for i, batch in enumerate(t["batches"]):
                    y = world_point(data, anchors, target) + UP * ((i + 1) * size[1] + PAD)
                    carry(x, y, batch=batch, size_m=xyz(size))
                continue

            def tcp(ref):
                d = data["devices"][data["locations"][ref]["owner"]]
                if calibrated(d, ref).endswith("grasp_point"):
                    return world_point(data, anchors, ref)
                if d["kind"] == "rotary_table" or calibrated(d, ref) == "mating_point" and ref == target:
                    return workstation(data, t, anchors) + UP * PAD
                if ref == target and data["locations"][ref]["role"] == "entry":
                    return world_point(data, anchors, ref) + UP * (height(work) + PAD)
                return supported_center(data, ref, anchors, size) + UP * (height(work) - size[1] / 2 + PAD)

            x = tcp(source)
            y = fixture[t["id"]] if t["id"] in fixture else tcp(target)
            carry(x, y, size_m=xyz(size))
        else:
            ev.missing(t, f"机械臂动作 {op} 缺少工具帧")
    return plans
