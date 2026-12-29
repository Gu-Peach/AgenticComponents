"""Build acceptance criteria before emitting any candidate. No access to generated code."""

from copy import deepcopy
from algorithms.contracts import require, read


def task_spec(scene, order, roles, metadata):
    count = order["quantity"]
    kind = order["kind"]
    if kind == "transfer":
        return {
            "schema_version": "ac-cell-goal/1",
            "scene_id": scene.sid,
            "material": roles["material"],
            "source": roles["conveyor"] + ".exit",
            "target": roles["support"] + ".center",
            "expected": {
                "material_count": 1,
                "material_ids": [roles["material"]],
                "pallet_count": 0,
                "pallet_ids": [],
            },
            "all": [
                {"kind": name}
                for name in (
                    "observed_arrival",
                    "observed_grasp",
                    "release_at_target",
                    "target_supported",
                    "tools_empty",
                    "operations_released",
                )
            ],
        }
    goal = read(scene.folder / "task-spec.json")
    goal["scene_id"] = scene.manifest["id"]

    def criterion(name):
        return next(c for c in goal["all"] if c["kind"] == name)

    if kind == "sort":
        slots = scene.devices[roles["pallet"]]["prefab"]["slots"]
        rows = []
        for i in range(1, count + 1):
            for j, slot in enumerate(slots, 1):
                cat = slot["appearance"]["semantic_category"]
                rows.append(
                    {
                        "material": f"M{i:02}_{j:02}",
                        "category": cat,
                        "target": order["destinations"][cat],
                        "handler": roles["arms"][cat],
                    }
                )
        pallets = [f"P{i:02}" for i in range(1, count + 1)]
        criterion("category_deliveries")["items"] = rows
        criterion("all_pallets_empty_and_exited").update(ids=pallets, line=roles["main"])
        goal["expected"].update(
            material_ids=[i["material"] for i in rows],
            material_count=len(rows),
            pallet_ids=pallets,
            pallet_count=count,
        )
    elif kind in ("weld", "storage", "handoff"):
        ids = [f"M{i:02}" for i in range(1, count + 1)]
        target = roles["source"] + ".work" if kind == "weld" else roles["outfeed"] + ".exit"
        criterion("all_delivered_once")["items"] = [{"material": value, "target": target} for value in ids]
        goal["expected"].update(material_ids=ids, material_count=count)
        if kind == "storage":
            criterion("stored_before_retrieved")["items"] = [
                {"material": m, "slot": k} for m, k in zip(ids, metadata["slots"])
            ]
    elif kind in {"load", "unload", "machine", "push", "wrap", "dual_load"}:
        require(count == goal["expected"]["pallet_count"], "COUNT", "该装配的独立任务书未覆盖请求盘数")
    elif kind == "turn":
        require(count == goal["expected"]["material_count"], "COUNT", "交替加工的验收目标与订单件数不匹配")
    return goal
