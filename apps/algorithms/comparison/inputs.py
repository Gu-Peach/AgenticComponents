"""Build a fixed order manifest and a public capability view from the new planning run.
The authors receive no control tree, example program, acceptance records or evaluator code.
"""

from algorithms.contracts import read, digest, require, APPS
from algorithms.scene.assembly import assemble
from .transport import ROOT


def production(kind, plan, execution, geometry):
    r = plan["roles"]
    line = r.get("line", {})
    meta = plan["metadata"]
    inventory = execution["runs"]
    if kind in ("load", "unload", "machine", "sort", "empty_bin", "push", "wrap", "dual_load"):
        task = {"carrier_template": r.get("pallet", r.get("carrier")), "count": plan["batches"]}
        if kind in ("load", "push", "wrap", "dual_load"):
            task["per_carrier"] = meta["per_carrier"]
        return task
    jobs = []
    if kind == "transfer":
        jobs.append(
            dict(material=r["material"], input=r["conveyor"] + ".exit", target=r["support"] + ".center")
        )
    elif kind in ("weld", "storage", "turn", "handoff"):
        for index, row in enumerate(inventory):
            if kind == "weld":
                start = end = r["source"] + ".work"
            elif kind == "turn":
                start, end = line["infeed"] + ".entry", line["exit"]
            else:
                start, end = r["infeed"] + ".entry", r["outfeed"] + ".exit"
            job = dict(
                id=f"J{index+1:02}",
                material=row["items"][0],
                prototype=r.get("material", "Blank"),
                input=start,
                target=end,
            )
            if kind == "turn":
                machine = meta["assignment"][index]
                job.update(machine=machine, station=machine + ".chuck")
            if kind == "storage":
                slot = geometry["slots"][index]
                job["slot"] = slot["reference"]
                for side in ("in", "out"):
                    job[side + "_slot_position"] = slot["rail"]
                    job[side + "_slot_height"] = slot["lift"]
            jobs.append(job)
    elif kind == "assemble":
        for idx, layer in enumerate(line["layers"], 1):
            part = layer["material"]
            jobs.append(
                dict(
                    id=f"J{idx:02}",
                    material=part,
                    input=line["stock"][part],
                    target=line["exit"] if part == line["assembly_root"] else layer["location"],
                )
            )
    elif kind == "index":
        for group in line["groups"]:
            parts = group["parts"]
            for idx, part in enumerate(parts):
                row = dict(
                    material=part, target=line["exit"] if part == group["root"] else line["stations"][0]
                )
                if line.get("feeds"):
                    role = part.rstrip("0123456789")
                    row.update(input=line["feeds"][idx]["source"], prototype=role, lane=role)
                    if part == group["root"]:
                        row["assembly_members"] = {m.rstrip("0123456789"): m for m in parts}
                else:
                    row.update(id="J" + part, input=r["stock"][part], phase="stock")
                jobs.append(row)
    elif kind == "line_weld":
        jobs = [
            dict(
                material=line["root"],
                input=plan["steps"][0]["transitions"][0]["from_loc"],
                target=line["exit"],
            ),
            dict(material=line["member"], input=line["rack"], target=line["dock"]),
        ]
    elif kind == "cut":
        for run in inventory:
            sheet, *parts = run["items"]
            jobs.append(
                dict(
                    material=sheet,
                    prototype="Sheet",
                    kind="sheet",
                    input="Feed.entry",
                    target=line["waste"] + ".exit",
                    **{b["category"].lower(): i for b, i in zip(line["bins"], parts)},
                )
            )
            for item, config in zip(parts, line["bins"]):
                jobs.append(
                    dict(
                        material=item,
                        prototype=config["category"],
                        kind="part",
                        input=line["gauges"]["sort"],
                        target=line["terminal"] + ".exit",
                    )
                )
    else:
        raise ValueError("unsupported task")
    return {"jobs": jobs, "pallets": []}


SKILLS = {
    "transport_to_position",
    "transport_to_exit",
    "release_material",
    "accept_material",
    "stop_conveying",
    "carry_material",
    "process_material",
    "rotate_to_station",
    "move_to_pose",
    "pick_and_place",
    "grip",
    "release",
    "machine_material",
    "move_to_position",
    "move_to_location",
    "lift_to_level",
    "transport_group",
    "pick_and_handoff",
    "place_held_material",
}


def contracts(scene, kind):
    devices = {}
    definitions = {}
    for name, d in scene.devices.items():
        types = scene.type(name)
        if types not in (
            "conveyor",
            "linear_rail",
            "agv",
            "lift_table",
            "machine_tool",
            "robot_arm",
            "human_operator",
            "rotary_table",
        ):
            continue
        spec = {}
        for skill, entry in scene.skills(name).items():
            if skill not in SKILLS:
                continue
            payload = d.get("command_payloads", {}).get(name + "." + skill)
            if payload:
                spec[skill] = {"payload": payload["fields"], "optional": payload.get("optional_fields", {})}
            else:
                spec[skill] = {
                    "arguments": {
                        key: [arg.get("type"), arg.get("unit"), arg.get("required")]
                        for key, arg in entry.get("arguments_schema", {}).items()
                    }
                }
        ref = types + "-" + digest(spec)[:6]
        definitions[ref] = spec
        devices[name] = {"type": ref, "endpoints": sorted(d.get("locations", {}))}
    if kind == "transfer":
        return {
            "belt": {"transport_to_exit": {"arguments": {"subject_id": ["integer", None, True]}}},
            "arm": {
                "pick_and_place": {
                    "payload": {
                        "material": "material_ref",
                        "source": "location_ref",
                        "target": "location_ref",
                    }
                }
            },
        }
    return {"deviceBindings": devices, "signatures": definitions}


def geometry_data(scene, kind, plan, points):
    values = {}
    if kind == "storage":
        for i, lift in enumerate(plan["roles"]["lifts"]):
            line = plan["roles"]["infeed" if not i else "outfeed"]
            dock = line + (".exit" if not i else ".entry")
            anchor = scene.point(dock)
            base = scene.position(lift)
            rail = next(
                other["instanceId"]
                for edge in scene.manifest["connections"]
                for side, other in ((edge["a"], edge["b"]), (edge["b"], edge["a"]))
                if side["instanceId"] == lift
            )
            values[lift] = {
                "rail": rail,
                "dock": dock,
                "dock_rail_m": round(anchor[0] - float(base[0]), 8),
                "dock_lift_m": round(anchor[1] - float(base[1]), 8),
            }
    if kind in ("push", "wrap", "dual_load"):
        slots = scene.devices[plan["roles"]["carrier"]]["prefab"]["slots"]
        values["slotOrder"] = [[i["id"], i["category"]] for i in slots]
    return {
        "bindings": points["bindings"],
        "calibration": values,
        "pointColumns": ["step", "role", "actor", "reference", "worldXYZ_m"],
        "locations": [
            [p["step"], p["role"], p["actor"], p["reference"], [round(x, 6) for x in p["position_m"]]]
            for p in points["points"]
        ],
    }


def dsl_data(key):
    source = ROOT / "shared" / key
    info = read(source / "ready.json")

    def get(name):
        d = read(source / (name + ".json"))
        require(digest(d) == info["documents"][name], "STALE", "冻结数据变化 " + name)
        return d

    scene = assemble(get("snapshot"), APPS / ".agentic/assets")
    order = get("tasks")[0]
    kind = order["kind"]
    plan = get("stage1/steps")
    points = get("points")
    require(points["geometry_feasible"], "INFEASIBLE", "几何不可行")
    task = production(kind, plan, get("stage1/execution"), points["bindings"])
    # This is finite production data only. The model must supply the complete program.
    target = get("task-spec")["expected"]
    if task.get("jobs"):
        require([r["material"] for r in task["jobs"]] == target["material_ids"], "IDENTITY", "物料身份不符")
    else:
        require(task["count"] == target["pallet_count"] or kind == "empty_bin", "COUNT", "托盘总数不符")
    query = {
        "scene": scene.manifest["id"],
        "order": order["instruction"],
        "production_fields": task,
        "steps": plan["steps"],
        "roles": plan["roles"],
        "groups": plan["parallel_groups"],
        "processData": plan["metadata"],
        "geometry": geometry_data(scene, kind, plan, points),
        "contracts": contracts(scene, kind),
    }
    if "line" in query["roles"]:
        query["roles"]["line"].pop("nav", None)
        for side in query["roles"]["line"].get("sides", []):
            for field in ("box_node", "board_nodes"):
                side.pop(field, None)
    return scene, kind, query
