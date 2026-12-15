"""构建可冻结的 SAG。规划侧仅投影已发布静态实例的契约、几何及初态，参考 IR 在评测侧单独打开。"""

from collections import Counter, defaultdict
from hashlib import sha256
import math
import re

import numpy as np

from artifact_io import fingerprint
from entity_labels import dataset_labels
from project_paths import ALGORITHM
from stage1.prepare_scene import read_json
from .seams import belt_surface
from .transitions import build_transitions
from .mesh_geometry import MeshGeometry
from .capabilities import enrich_observation

OPERATORS = ALGORITHM / "docs/skills/device-skill-operators.json"
INTRINSIC = {
    "entry",
    "exit",
    "out",
    "output",
    "stock",
    "work",
    "rest",
    "coupling",
    "deck",
    "home",
    "pickup",
    "initial",
}
MOVERS = {"robot_arm", "human_operator"}


def build_sag(dataset, source, *, hide_authored=False, operators=None):
    scene = read_json(dataset / "scene.json")
    labels = dataset_labels(dataset, scene)
    alias = labels.ref if labels else lambda x: x
    native = labels.reversed().ref if labels else lambda x: x
    bundle = read_json(source / ".generated/scene.bundle.json")
    if (bundle["id"], bundle["model_sha256"]) != (scene["scene_id"], scene["model_sha256"]):
        raise ValueError("SAG 的发布几何与观测布局不一致")
    # 不遍历工艺脚本、任务书、environment 或从任务展开的 runtime_* 实例。
    for name, expected in bundle["source_hashes"].items():
        if (
            name.startswith(("device/", "contracts/"))
            and sha256((source / name).read_bytes()).hexdigest() != expected
        ):
            raise ValueError(f"SAG 使用的发布设备已变化 {name}")
    catalog = operators if operators is not None else read_json(OPERATORS)
    instances = scene["instances"]
    native_ids = {native(k) for k in instances}
    rows = {alias(d["instance_id"]): d for d in bundle["devices"] if d["instance_id"] in native_ids}
    if rows.keys() != instances.keys():
        raise ValueError("静态设备与数据集身份不匹配")
    devices, locations, belts, aliases, products = {}, {}, {}, {}, {}
    mesh = MeshGeometry(source, scene["model_sha256"])
    for key, ent in instances.items():
        row = rows[key]
        kind = "workbench" if ent["asset_kind"] == "fixture" else ent["device_type"]
        contract = row["contract"]
        behaviors = {b["behavior_id"] for b in contract["transport_behaviors"] if b.get("schedulable")}
        ops = {}
        for item in catalog["operators"].get(kind, []):
            behavior = next(
                (s for s in [item["behavior_id"], *item.get("alt_behaviors", [])] if s in behaviors), None
            )
            if behavior:
                ops[item["op"]] = behavior
        roles = {
            p["capabilities"]["snap"]["role"]: p["capabilities"]["snap"].get("accepts", [])
            for p in contract.get("interfaces", [])
            if "snap" in p.get("capabilities", {})
        }
        geo = row["geometry"]
        devices[key] = {
            "device_type": kind,
            "display_name": ent.get("display_name", kind),
            "position": geo["world_position"],
            "bounds": geo["bounds"],
            "ops": ops,
            "interfaces": roles,
        }
        regions = contract["type_specific_contract"].get("navigation", {}).get("regions", [])
        if kind == "storage_rack":
            cells = contract["type_specific_contract"].get("cells", {})
            per_cell = row["parameters"].get("capacity_per_cell")
            if type(per_cell) is int and per_cell > 0:
                devices[key]["rack_capacity"] = {
                    "per_cell": per_cell,
                    "total": per_cell
                    * int(
                        cells.get("count")
                        or row["parameters"].get("rows", 1) * row["parameters"].get("columns", 1)
                    ),
                }
        if kind == "agv" and regions and all(isinstance(r, str) for r in regions):
            devices[key]["activity_regions"] = mesh.boxes(regions)
        if kind == "human_operator":
            sim = contract["type_specific_contract"].get("simulation", {})
            nodes = [sim.get(f) for f in ("shoulder_node", "elbow_node", "hand_node")]
            if all(nodes):
                geo_model = mesh.load()
                shoulder, elbow, hand = [
                    np.asarray(geo_model.world(geo_model.resolve(node))[12:15]) for node in nodes
                ]
                devices[key]["arm_span"] = {
                    "shoulder": shoulder.tolist(),
                    "length": float(np.linalg.norm(shoulder - elbow) + np.linalg.norm(elbow - hand)),
                }
        if kind == "material_source_station":
            product = row["parameters"].get("product_spec")
            if isinstance(product, str) and alias(product) in instances:
                products[key] = alias(product)
        if kind in ("workpiece", "workpiece_carrier"):
            continue
        points = sorted(row["locations"].items(), key=lambda p: (p[1].get("position", []), p[0]))
        for i, (ref, loc) in enumerate(points, 1):
            xyz = loc.get("position")
            if (
                loc.get("frame") != "scene_world_m"
                or not isinstance(xyz, list)
                or len(xyz) != 3
                or not all(math.isfinite(v) for v in xyz)
            ):
                continue
            suffix = ref.split(".", 1)[-1]
            intrinsic = bool(
                loc.get("interface_id")
                or suffix in INTRINSIC
                or re.fullmatch(r"(slot|cell|level)\d+", suffix)
            )
            name = f"{key}.p{i}" if hide_authored and not intrinsic else alias(ref)
            aliases[alias(ref)] = name
            role = {
                "material_source_station": "stock",
                "rotary_table": "station",
                "storage_rack": "cell",
                "workbench": "fixture",
                "machine_tool": "work",
                "conveyor": "dock",
            }.get(kind, "service")
            if kind == "conveyor" and suffix in ("entry", "exit"):
                role = suffix
            if kind == "workbench" and suffix in ("rest", "coupling"):
                role = "tool_rack"
            if loc.get("material_pose", {}).get("reference") == "grasp_frame_midpoint":
                role = "handoff"
            locations[name] = {
                "owner": key,
                "role": role,
                "position": xyz,
                "origin": "interface" if intrinsic else "authored",
            }
        if kind == "conveyor":
            surface = belt_surface(row)
            if surface:
                mesh.incline(surface, row)
                belts[key] = surface
                for role in ("entry", "exit"):
                    locations.setdefault(
                        f"{key}.{role}",
                        {"owner": key, "role": role, "position": surface[role], "origin": "belt_surface"},
                    )
                if not any(p["owner"] == key and p["role"] == "dock" for p in locations.values()):
                    locations[key + ".belt"] = {
                        "owner": key,
                        "role": "dock",
                        "origin": "belt_surface",
                        "position": np.mean([surface["entry"], surface["exit"]], axis=0).tolist(),
                    }
        if kind not in MOVERS and not any(p["owner"] == key for p in locations.values()):
            bounds = geo["bounds"]
            center = np.mean([bounds["min"], bounds["max"]], axis=0).tolist()
            center[1] = bounds["max"][1]
            role = {
                "material_source_station": "stock",
                "storage_rack": "cell",
                "rotary_table": "station",
                "machine_tool": "work",
                "workbench": "fixture",
            }.get(kind, "service")
            locations[key + ".surface"] = {
                "owner": key,
                "role": role,
                "position": center,
                "origin": "bounds_candidate",
            }
    # 某些联动带由一段带接收整线定位命令，具名点却实际位于另一段带面。
    for loc, p in locations.items():
        if p["role"] != "dock" or p["owner"] not in belts:
            continue
        hits = []
        for owner, band in belts.items():
            start, end = np.array(band["entry"]), np.array(band["exit"])
            axis = end - start
            delta = np.array(p["position"]) - start
            u = float(delta @ axis / (axis @ axis))
            offset = delta - u * axis
            if 0 <= u <= 1 and abs(offset[1]) < 0.12 and np.linalg.norm(offset[[0, 2]]) <= band["width"] / 2:
                hits.append(owner)
        if len(hits) == 1 and hits[0] != p["owner"]:
            p["declared_owner"], p["owner"] = p["owner"], hits[0]
    carriers = {}
    slots = defaultdict(list)
    for s in scene["slots"]:
        slots[s["carrier"]].append(
            {
                k: s[k]
                for k in (
                    "slot_id",
                    "category",
                    "material_template",
                    "variant",
                    "source_device",
                    "source_devices",
                )
                if k in s
            }
        )
    for key, ent in instances.items():
        if ent["asset_kind"] == "carrier_prefab":
            carriers[key] = {"id": key, "capacity": len(slots[key]), "slots": slots[key], "instances": []}
    for ident, c in scene.get("carriers", {}).items():
        carriers[c["prototype_ref"]]["instances"].append(
            {"id": ident, "load_state": c["load_state"], "bindings": c["bindings"]}
        )
    materials = {}
    for key, ent in instances.items():
        if devices[key]["device_type"] != "workpiece":
            continue
        bindings = [
            b for c in scene.get("carriers", {}).values() for b in c["bindings"] if b["prototype_ref"] == key
        ]
        cats = sorted(
            {s["category"] for s in scene["slots"] if s["material_template"] == key}
            | {b["category"] for b in bindings}
        )
        spec = rows[key]["contract"]["type_specific_contract"]
        materials[key] = {
            "id": key,
            "display_name": devices[key]["display_name"],
            "categories": cats,
            "components": [
                alias(m["material"])
                for m in spec.get("assembly", {}).get("members", [])
                if isinstance(m.get("material"), str) and alias(m["material"]) in instances
            ],
            "mating": bool(
                "mate" in spec.get("process_points", {}).get("frames", {})
                or spec.get("fixture_fit")
                or spec.get("assembly")
            ),
            "grasp_frames": len(spec.get("grasping", {}).get("frames", {})),
            "bound_counts": dict(Counter(b["category"] for b in bindings)),
            "initial_count": len(bindings) if bindings else (1 if ent["asset_kind"] == "device" else None),
            "sources": sorted(f for f, p in products.items() if p == key),
        }
    initial = {}
    intakes = [k for k, d in devices.items() if d["device_type"] == "material_source_station"]
    origins = scene.get("initial", {}).get("material_origins", {})
    if (
        len(intakes) == len(materials) == 1
        and intakes[0] not in products
        and origins
        and set(origins.values()) == {"external_input_buffer"}
    ):
        only = next(iter(materials))
        products[intakes[0]] = only
        materials[only]["sources"] = intakes
        materials[only]["initial_count"] = len(origins)
        materials[only]["finite_supply"] = len(origins)
    for ref in [*materials, *carriers]:
        supply = sorted(f for f, p in products.items() if p == ref)
        # 登记的供料型号是来源。场内已有实体则只使用其模型几何与支承面的对应关系。
        if supply:
            initial[ref] = [
                {"location": loc, "basis": "source_product"}
                for loc, p in locations.items()
                if p["owner"] in supply and p["role"] == "stock"
            ]
        else:
            geo = devices[ref]
            candidates = []
            for loc, p in locations.items():
                if p["role"] not in ("stock", "fixture", "tool_rack", "entry", "dock", "station", "work"):
                    continue
                point = np.array(p["position"])
                gap = np.linalg.norm(
                    np.maximum(
                        0,
                        np.maximum(
                            np.array(geo["bounds"]["min"]) - point, point - np.array(geo["bounds"]["max"])
                        ),
                    )
                )
                if gap <= 0.3:
                    candidates.append((float(gap), loc))
            initial[ref] = [
                {
                    "location": loc,
                    "basis": (
                        "sample_support_candidate"
                        if instances[ref]["asset_kind"] == "material_prefab"
                        else "observed_support"
                    ),
                }
                for gap, loc in sorted(candidates)[:1]
            ]
        if ref in carriers and not initial[ref] and carriers[ref]["instances"]:
            loc = ref + ".initial"
            locations[loc] = {
                "owner": ref,
                "role": "fixed_carrier",
                "position": devices[ref]["position"],
                "origin": "initial_binding",
            }
            initial[ref] = [{"location": loc, "basis": "observed_carrier"}]
    # 已装载物料的位置由槽位绑定给出，禁止用同模板的散放样件代替该批库存。
    for ref, m in materials.items():
        if m["bound_counts"]:
            initial[ref] = []
        m["initial_locations"] = [r["location"] for r in initial[ref]]
        rack = next((p for p in m["initial_locations"] if locations[p]["role"] == "tool_rack"), None)
        if rack and "工具" in m["display_name"]:
            m["tool_rack"] = rack
    # 切割母板和内嵌件以同平面及包含关系配对，不读取任务中的产出或件数。
    if any("cutting" in r["contract"]["type_specific_contract"] for r in rows.values()):
        for child, m in materials.items():
            inner = devices[child]["bounds"]
            matches = []
            for parent in materials.keys() - {child}:
                outer = devices[parent]["bounds"]
                if (
                    abs(inner["min"][1] - outer["min"][1]) < 0.015
                    and np.all(np.asarray(inner["min"]) >= np.asarray(outer["min"]) - 0.015)
                    and np.all(np.asarray(inner["max"]) <= np.asarray(outer["max"]) + 0.015)
                    and np.prod(np.asarray(outer["size"])[[0, 2]])
                    > np.prod(np.asarray(inner["size"])[[0, 2]]) * 1.05
                ):
                    matches.append(parent)
            if len(matches) == 1:
                m["cut_from"] = matches[0]
                initial[child] = []
                m["initial_locations"] = []
    sag = {
        "schema_version": "scene-affordances/2",
        "scene_id": scene["scene_id"],
        "model_sha256": scene["model_sha256"],
        "point_policy": "neutral" if hide_authored else "labelled",
        "devices": devices,
        "locations": locations,
        "materials": materials,
        "carriers": carriers,
        "initial": initial,
        "location_aliases": aliases,
        "geometry_sources": {
            k: v for k, v in bundle["source_hashes"].items() if k.startswith(("device/", "contracts/"))
        },
        "operator_hash": fingerprint(catalog),
        "issues": [],
    }
    sag["operators"] = {
        kind: {
            o["op"]: {
                k: o[k]
                for k in (
                    "geometry_rule",
                    "preconditions",
                    "effects",
                    "requires_interface_match",
                    "paired_downstream_behavior",
                )
                if k in o
            }
            for o in ops
        }
        for kind, ops in catalog["operators"].items()
    }
    enrich_observation(sag, rows, scene, mesh, belts, alias)
    sag["edges"] = build_transitions(sag, rows, belts, scene["connections"])
    sag["sha256"] = fingerprint(sag)
    return sag
