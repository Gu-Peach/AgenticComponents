"""从静态契约提取装配、库存、工具、分度和组合运动约束。工艺程序与验收任务不参与。"""

from collections import defaultdict
from math import atan2, dist, pi
import re

import numpy as np
from scipy.spatial.transform import Rotation


def stack_inventory(mesh, device, belts):
    """按同名网格根、垂直间距和带面支承识别实物垛，排除离线的预制体样件。"""
    name = device["node_binding"].get("root", {}).get("name", "")
    stem = name.split(" [")[0]
    if not stem:
        return []
    geometry = mesh.load()
    stacks = defaultdict(list)
    for i, node in enumerate(geometry.nodes):
        if node.get("name", "").split(" [")[0] != stem or "$" in node.get("name", ""):
            continue
        x, y, z = geometry.world(i)[12:15]
        stacks[round(x, 2), round(z, 2)].append((y, i))
    height = device["geometry"]["bounds"]["size"][1]
    found = []
    for (x, z), points in stacks.items():
        if len(points) < 2:
            continue
        points.sort()
        if any(abs(high[0] - low[0] - height) > 0.035 for low, high in zip(points, points[1:])):
            continue
        for owner, belt in belts.items():
            start = np.asarray(belt["entry"])
            axis = np.asarray(belt["exit"]) - start
            offset = np.asarray([x, points[0][0], z]) - start
            along = offset @ axis / (axis @ axis)
            if (
                0 <= along <= 1
                and abs(offset[1]) < 0.08
                and np.linalg.norm(offset - axis * along) < belt["width"] / 2
            ):
                found.append(
                    {"support": owner, "nodes": [i for _, i in points], "position": [x, points[0][0], z]}
                )
    return found


def station_cycle(actor, locs, device):
    """从零位工装和正向分度角恢复工位循环；单载座的其他位置随轴旋转推得。"""
    spec = device["contract"]["type_specific_contract"]
    policy = spec.get("indexing_policy", {})
    angles = policy.get("stations_deg", [])
    stations = [
        p
        for p, loc in locs.items()
        if loc["owner"] == actor and loc["role"] == "station" and loc["origin"] != "bounds_candidate"
    ]
    if not stations or not angles:
        return []
    center = spec.get("simulation", {}).get("pivot_world_m", device["geometry"]["world_position"])

    def azimuth(p):
        x, _, z = locs[p]["position"]
        return atan2(z - center[2], x - center[0])

    direction = -1 if policy.get("direction") == "negative" else 1
    home = next((p for p in stations if p.rsplit(".", 1)[1] in ("load", "home")), stations[0])
    if len(stations) == 1:
        x, y, z = locs[home]["position"]
        for angle in angles:
            delta = direction * (angle - policy.get("home_deg", 0)) * pi / 180
            if abs(delta) < 1e-8:
                continue
            c, s = np.cos(delta), np.sin(delta)
            point = [
                center[0] + (x - center[0]) * c + (z - center[2]) * s,
                y,
                center[2] + (z - center[2]) * c - (x - center[0]) * s,
            ]
            name = f"{actor}.index{len(stations)+1}"
            locs[name] = {"owner": actor, "role": "station", "origin": "indexed_fixture", "position": point}
            stations.append(name)
    return sorted(stations, key=lambda p: (direction * (azimuth(home) - azimuth(p))) % (2 * pi))


def enrich_observation(graph, rows, scene, mesh, belts, alias):
    """只投影能力相关的结构化字段，保留声明设备与实际支承设备的双重身份。"""
    graph["schema_version"] = "scene-affordances/4"
    graph["drive_groups"] = scene.get("drive_groups", {})
    graph["belts"] = belts
    locs = graph["locations"]
    materials = graph["materials"]
    for key, device in graph["devices"].items():
        row = rows[key]
        spec = row["contract"]["type_specific_contract"]
        kind = device["device_type"]
        device["behaviors"] = sorted(
            b["behavior_id"] for b in row["contract"]["transport_behaviors"] if b.get("schedulable")
        )
        if key in materials:
            material = materials[key]
            # 实物库存优先使用与静态物料绑定同名的料架点。相邻支架的包围盒可能同时覆盖两个库位。
            stock = [
                p
                for p, v in locs.items()
                if v["role"] == "stock" and p.rsplit(".", 1)[-1] == row["instance_id"]
            ]
            if (
                len(stock) == 1
                and not material["bound_counts"]
                and not material["sources"]
                and row.get("asset_kind") != "material_prefab"
            ):
                graph["initial"][key] = [{"location": stock[0], "basis": "bound_stock_point"}]
                material["initial_locations"] = stock
            material["grasp_regions"] = list(spec.get("grasping", {}).get("frames", {}))
            material["process_targets"] = device["interfaces"].get("process_target", [])
            material["prefab"] = row.get("asset_kind") == "material_prefab"
            material["mates"] = [
                [alias(member["match"]["other_material"]), alias(member["material"])]
                for member in spec.get("assembly", {}).get("members", [])
                if member.get("match", {}).get("other_material")
            ]
            finish = spec.get("processing", {}).get("finished_template")
            if finish and alias(finish) in materials:
                material["finished_as"] = alias(finish)
            if spec.get("processing", {}).get("interface"):
                material["operation"] = spec["processing"]["interface"]
        if kind == "machine_tool":
            serial = re.search(r"(\d+)$", row["instance_id"])
            if serial:
                device["equipment_number"] = int(serial[1])
            if "cutting" in spec:
                device["cutting_axes"] = [alias(k) for k in spec["cutting"].get("axes", [])]
        if kind == "rotary_table":
            device["cycle"] = station_cycle(key, locs, row)
            device["indexing"] = spec.get("indexing_policy", {})
            # 专用工位、执行工具和物料接口三者共同决定工序，不因“可加工”强加一道工艺。
            for station in device["cycle"]:
                activity = station.rsplit(".", 1)[-1].lower()
                tool = {"fasten": "fastening_tool", "weld": "weld_tool", "press": "press_tool"}.get(activity)
                if tool and any(tool in d["interfaces"] for d in graph["devices"].values()):
                    for material in materials:
                        if tool in graph["devices"][material]["interfaces"].get("process_target", []):
                            device.setdefault("station_operations", []).append(
                                {"site": station, "operation": activity, "part": material}
                            )
        if kind in ("lift_table", "linear_rail"):
            sim = spec.get("simulation", {})
            device["axis"] = {
                k: sim[k]
                for k in (
                    "axis_world",
                    "limits_m",
                    "loading_height_m",
                    "receive_height_m",
                    "departure_height_m",
                    "deck_height_m",
                )
                if k in sim
            }
            device["transfer_kind"] = spec.get("transfer", {}).get("kind")
            if sim.get("blade_mesh"):
                device["transfer_kind"] = "pusher"
            device["ports"] = [
                [alias(a), alias(b)]
                for r in row.get("transfer_routes", [])
                for a in r["sources"]
                for b in r["targets"]
            ]
        if kind == "agv":
            device["load_mode"] = spec.get("load_mode")
    # 共用 TCP 或显式安装接口的轴构成联合运动设备，轨道自身不提供抓放能力。
    for link in scene["connections"]:
        pair = {v["role"]: v["instanceId"] for v in (link["a"], link["b"])}
        if pair.get("carriage_mount") in rows and pair.get("mount_base") in rows:
            graph["devices"][pair["mount_base"]]["mounted_on"] = pair["carriage_mount"]
    for actor, device in graph["devices"].items():
        if device["device_type"] == "lift_table":
            node = rows[actor]["contract"]["type_specific_contract"].get("simulation", {}).get("tool_node")
            if node:
                for rail, row in rows.items():
                    if row["contract"]["type_specific_contract"].get("simulation", {}).get("tcp") == node:
                        device["mounted_on"] = rail
        if device["device_type"] == "rotary_table" and not device["cycle"]:
            nearby = [
                p
                for p, v in locs.items()
                if v["owner"] in belts
                and v["role"] == "dock"
                and dist(v["position"][::2], device["position"][::2]) < 0.15
            ]
            if len(nearby) == 1:
                device["support"] = nearby[0]
    for ref, carrier in graph["carriers"].items():
        # 料箱中心在带旁时，不能仅因包围盒擦边将其登记为线上来料。
        initial = graph["initial"][ref]
        if initial and initial[0]["basis"] == "observed_support":
            site = locs[initial[0]["location"]]
            if abs(site["position"][1] - graph["devices"][ref]["position"][1]) > 0.1:
                fixed = ref + ".initial"
                locs[fixed] = {
                    "owner": ref,
                    "role": "fixed_carrier",
                    "origin": "initial_binding",
                    "position": graph["devices"][ref]["position"],
                }
                graph["initial"][ref] = [{"location": fixed, "basis": "observed_carrier"}]
        if (
            graph["initial"][ref]
            and graph["initial"][ref][0]["basis"] == "observed_carrier"
            and not any(x["bindings"] for x in carrier["instances"])
        ):
            stacks = stack_inventory(mesh, rows[ref], belts)
            if len(stacks) == 1:
                (stack,) = stacks
                carrier["stock"] = stack
                graph["initial"][ref] = [
                    {"location": stack["support"] + ".entry", "basis": "glb_supported_stack"}
                ]
    # 车身等大件的装配高度由基件局部配合点决定，带面只代表支承，不代表抓放高度。
    for ref, m in materials.items():
        if not m["components"] or not graph["initial"][ref]:
            continue
        row = rows[ref]
        start = graph["initial"][ref][0]["location"]
        if locs[start]["owner"] not in belts:
            continue
        mate = (
            row["contract"]["type_specific_contract"].get("process_points", {}).get("frames", {}).get("mate")
        )
        if mate:
            offset = Rotation.from_quat(row["geometry"]["world_rotation"]).apply(mate["position_m"])
            for p in locs.values():
                if p["owner"] in belts and p["role"] == "dock":
                    p["assembly_probe"] = (np.asarray(p["position"]) + offset).tolist()
    # 共用机架的定位点与垂直轴的工具点对应。同轴横移不等于用滑轨直接取料。
    for key, device in graph["devices"].items():
        rail = device.get("mounted_on")
        if not rail or device.get("transfer_kind") != "vertical_suction":
            continue
        for point, anchor in list(locs.items()):
            if anchor["owner"] != rail:
                continue
            matched = [
                p
                for p, v in locs.items()
                if v["owner"] in belts and dist(v["position"], anchor["position"]) < 0.05
            ]
            if not matched:
                continue
            deck = key + ".at" + str(len(device["ports"]) // 2 + 1)
            locs[deck] = {
                "owner": key,
                "role": "tool",
                "origin": "shared_tcp",
                "position": anchor["position"],
                "axis_position": point,
            }
            for site in matched:
                device["ports"].extend([[site, deck], [deck, site]])
    if any(c.get("stock") for c in graph["carriers"].values()):
        graph["support_meshes"] = mesh.conveyor_boxes()
        geo = mesh.load()
        parents = {child: i for i, node in enumerate(geo.nodes) for child in node.get("children", [])}
        for actor, device in graph["devices"].items():
            if device.get("support") and device["device_type"] == "rotary_table":
                index = rows[actor]["node_binding"]["root"]["index"]
                while index in parents:
                    node_name = geo.nodes[index].get("name", "")
                    if "wrap" in node_name.lower():
                        device["equipped_process"] = {"kind": "wrap", "model_node": index, "name": node_name}
                        break
                    index = parents[index]
