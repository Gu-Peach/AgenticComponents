"""Re-evaluate the generated program with the independent task and physical receipts.
This pass cannot read simulator controller decisions or fill in missing receipts.
"""

from collections import Counter
from pathlib import Path
from algorithms.contracts import require, read, digest, save


def audit(folder):
    result = read(folder / "result.json")
    goal = read(folder / "task-spec.json")
    compiled = result["compiled"]
    run = read(folder / "acceptance.json")
    verification = []

    def check(value, label):
        require(bool(value), "VERIFICATION", str(folder.name) + " · " + label)
        verification.append(label)

    check(run["status"] == "succeeded" and run["verified"] and not run["resources"], "运行完成、资源释放")
    check(
        run["sourceHash"]
        == compiled["hash"]
        == digest((folder / "process.py").read_bytes())
        == result["program"]["hash"],
        "执行源码一致",
    )
    check(run["goalHash"] == compiled["goalHash"] == digest(goal), "独立任务书一致")
    points = read(folder / "points.json")
    check(
        points["candidate_sha256"]
        == run["candidate"]
        == compiled["pointsHash"]
        == digest({k: v for k, v in points.items() if k != "candidate_sha256"}),
        "冻结点表一致",
    )
    check(result["motionHash"] == digest(read(folder / "trajectory.json")), "路径摘要一致")
    check(
        digest(read(folder / "stage1/steps.json")) == result["routeHash"] == points["input_hashes"]["steps"],
        "路线与点表一致",
    )
    check(digest((folder / "program.st").read_bytes()) == compiled["stHash"], "ST 版本一致")
    check(read(folder / "node-map.json")["programHash"] == run["sourceHash"], "源码行与 ST 节点同版")
    selected = {tid for step in result["steps"] for tid in step["transition_ids"]}
    check(selected == {p["transition"] for p in points["points"]}, "选中转移全部有点")
    if compiled.get("bundleHash"):
        check(digest((folder / "scene.bundle.json").read_bytes()) == compiled["bundleHash"], "包摘要一致")
    material = goal["expected"]["material_ids"]
    pallets = goal["expected"]["pallet_ids"]
    criteria = {r["kind"]: r for r in goal["all"]}
    kind = compiled["kind"]
    world = run["proof"]
    w = next(world[k] for k in ("cell/state", "handoff/state", "indexing/state", "world/state") if k in world)
    rows = w.get("records", [])
    receipts = w.get("receipts", [])
    delivered = w.get("deliveries", {})
    unit = "件"
    count = len(material)

    def once(actual, expected, label):
        check(Counter(actual) == Counter(expected) and len(set(expected)) == len(expected), label)

    def receipt(name):
        return [r["subjectId"] for r in receipts if r.get("kind") == name and r.get("runId") == run["runId"]]

    if kind == "transfer":
        check(
            0 < run["arrived"] <= run["held"] < run["released"] <= run["settled"] <= run["ticks"],
            "输送、抓取、松开、停稳顺序",
        )
        check(w["stationary"] and w["targetSupported"] and not w["held"], "目标带实际支承")
        check(
            goal["material"] == compiled["selection"]["material"]
            and goal["target"] == compiled["selection"]["support"] + ".center",
            "目标与订单绑定",
        )
    elif kind in ("sort", "unload", "empty_bin"):
        once(receipt("material_delivered"), material, "物料逐件、仅一次交付")
        check(
            all(
                delivered[q["material"]]["handler"] == q["handler"]
                and delivered[q["material"]]["target"] == q["target"]
                for q in criteria["category_deliveries"]["items"]
            ),
            "搬运者与目标",
        )
        if kind == "empty_bin":
            once(receipt("bin_emptied"), pallets, "空箱确认")
        else:
            once(receipt("carrier_departed"), pallets, "空盘逐盘退出")
        if kind == "sort":
            check(run["overlap"] > 0, "两臂动作存在重叠")
        check(all(w["robotClear"].values()), "机械臂撤离")
    elif kind in ("load", "machine"):
        once(receipt("carrier_departed"), pallets, "满盘退出")
        once(list(delivered), material, "逐件入槽")
        if kind == "machine":
            once([o["material"] for o in w["machining"]["operations"]], material, "加工回执")
            check(
                all(
                    delivered[q["material"]]["target"] == q["slot"]
                    for q in criteria["processed_and_returned"]["items"]
                ),
                "返回原槽",
            )
        else:
            target = {
                item["material"]: item["target"]
                for cart in read(folder / "scene.bundle.json")["process"]["task"]["pallets"]
                for item in cart["items"]
            }
            check(all(target[k] == v["target"] for k, v in delivered.items()), "逐槽匹配")
        count = len(pallets)
        unit = "盘"
    elif kind in ("storage", "handoff", "weld"):
        actual = w["receipts"] if kind == "storage" else w["delivered"]
        once(
            [(x["material"], x["target"]) for x in actual],
            [(x["material"], x["target"]) for x in criteria["all_delivered_once"]["items"]],
            "逐件核对交付位置",
        )
        if kind == "weld":
            once([o["material"] for o in w["operations"]], material, "焊接回执")
            check(
                all(
                    o["process"] == "weld" and o["tool"] == "torch" and o["dwellTicks"] > 0
                    for o in w["operations"]
                ),
                "加工接口与驻留",
            )
            check(
                all(len([r for r in w["rotations"] if r["material"] == m]) == 2 for m in material),
                "每件两次分度",
            )
            check(
                w["humanHome"] and w["robotHome"] and not w["tableMaterial"] and not w["holding"],
                "人机撤回、工装清空",
            )
        if kind == "storage":
            expected = [(i["material"], i["slot"]) for i in criteria["stored_before_retrieved"]["items"]]
            ev = w["inventory"]["events"]
            for event in ["stored", "retrieved"]:
                check(
                    [(e["material"], e["slot"]) for e in ev if e["kind"] == event] == expected,
                    event + " 顺序与库位",
                )
            check(
                len(ev) == 2 * count
                and ev[count - 1]["tick"] < ev[count]["tick"]
                and not w["inventory"]["occupancy"]
                and not w["inventory"]["reservations"]
                and all(w["stopped"].values()),
                "先存后取、清库、停稳",
            )
        if kind == "handoff":
            once([r["material"] for r in w["transfers"]], material, "逐件双臂交接")
    elif kind == "assemble":
        check(
            w["assembled"] and w["toolParked"] and w["overlapTicks"] > 0 and w["operations"],
            "装配、紧固、工具归位和并行来料",
        )
        check(rows[-1]["target"] == criteria["assembly_delivered"]["target"], "总成交付")
        count = 1
        unit = "套"
    elif kind == "index":
        groups = criteria["complete_assemblies"]
        exits = [r for r in rows if r["behavior"] == "release_material"]
        check(
            [row["members"] for row in exits] == groups["sets"]
            and all(row["station"] == groups["receiver"] for row in exits),
            "成套交付、成员与出口",
        )
        check(
            w["deliveredCount"] == len(groups["sets"]) and w["overlap"] and not any(w["occupancy"]),
            "多站重叠与工装清空",
        )
        count = len(groups["sets"])
        unit = "套"
    elif kind == "push":
        check(
            w["delivered"]
            and w["loadedRows"] == len(criteria["loaded_rows_departed"]["rows"])
            and w["overlapTicks"] > 0,
            "成排横推与并行来料",
        )
        once(rows[-1]["members"], material, "整盘箱体交付")
        count = len(pallets)
        unit = "盘"
    elif kind == "turn":
        once(w["delivered"], material, "逐件成品交付")
        assignment = criteria["alternating_machine_deliveries"]["stations"]
        operations = {r["material"]: r["device"] for r in rows if r["behavior"] == "machine_material"}
        check(
            all(operations[m] == assignment[i % len(assignment)] for i, m in enumerate(material))
            and w["overlapTicks"] > 0,
            "交替加工、周期重叠",
        )
    elif kind == "line_weld":
        once(rows[-1]["members"], material, "车身与顶架一同交付")
        expected = criteria["welded_assembly_delivered"]["operations"]
        once(
            [(r["device"], r["point"]) for r in rows if r["behavior"] == "process_material"],
            [(r["robot"], r["point"]) for r in expected],
            "两臂焊点",
        )
        check(w["joined"] and w["delivered"], "焊接总成交付")
        count = 1
        unit = "套"
    elif kind == "wrap":
        proof = world["packaging"]
        once(proof["delivered"], pallets, "叉车交付")
        once([m for group in proof["groups"] for m in group["members"]], material, "箱体与垫板覆盖")
        check(proof["wrapDegrees"] == [360] * len(pallets) and proof["stopContact"], "缠膜与实际挡停")
        count = len(pallets)
        unit = "盘"
    elif kind == "cut":
        groups = criteria["sorted_groups_delivered"]["groups"]
        parts = [m for a in groups.values() for m in a]
        once(w["delivered"], parts, "分箱后零件交付")
        once(w["scrap"], criteria["three_contours_per_sheet"]["sheets"], "余料回收")
        once([r["part"] for r in w["contours"]], parts, "切割轮廓")
        once([r["group"] for r in w["routes"]], list(groups), "AGV 分组集运")
        count = len(parts)
    elif kind == "dual_load":
        once(w["parked"], pallets, "满盘停靠")
        check(
            w["overlapTicks"] > 0
            and all(
                w["pallets"][r["id"]]["items"] == r["items"]
                for r in criteria["loaded_pallets_parked"]["pallets"]
            ),
            "双线重叠与装载清单",
        )
        count = len(pallets)
        unit = "盘"
    else:
        raise ValueError("未登记的验收目标")
    if "telemetry" in run:
        import json

        telemetry = run["telemetry"]
        check(
            telemetry["verified"]
            and telemetry["delivered"] == telemetry["total"] == count
            and telemetry["unit"] == unit,
            "终端计数与实物一致",
        )
        journal = [json.loads(line) for line in (folder / "runtime.jsonl").read_bytes().splitlines()]
        check(
            len(journal) == telemetry["events"] == len({e["eventId"] for e in journal})
            and [e["seq"] for e in journal] == list(range(1, len(journal) + 1))
            and all(e["runId"] == run["runId"] and e["programHash"] == run["sourceHash"] for e in journal),
            "终端事件无重号、缺号或跨版本",
        )
        check(
            sum(e["type"] == "delivery" for e in journal) == count
            and journal[-1]["type"] == "accept"
            and journal[-1]["level"] == "info",
            "交付事件与验收末态",
        )
        if "bindingHash" in result["program"]:
            links = read(folder / "call-map.json")
            check(
                digest(links) == result["program"]["bindingHash"]
                and {tid for row in links.values() for tid in row["transitions"]} == selected,
                "源码索引覆盖全部工步",
            )
            check(
                all(
                    e.get("stepIds") == links[e["node"]]["stepIds"]
                    for e in journal
                    if e["type"] == "submit" and e.get("node") in links
                ),
                "执行事件与源码索引同版",
            )
    report = {
        "status": "passed",
        "runId": run["runId"],
        "checks": verification,
        "delivered": count,
        "unit": unit,
        "ticks": run["ticks"],
        "sourceHash": run["sourceHash"],
        "candidate": run["candidate"],
    }
    save(folder / "audit.json", report)
    return report
