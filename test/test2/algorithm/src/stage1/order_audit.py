"""根据订单条款和所选原子转移复核数量、装配、分组、优先级与并行性，不读取参考工艺。"""

from collections import Counter
from .agents.goal_parser import quoted_counts


def audit_order(intent, sag, templates, plans):
    errors = []
    checks = []
    ledger = []

    def check(condition, key, detail, step=None):
        checks.append({"requirement": key, "passed": bool(condition), "detail": detail})
        if not condition:
            errors.append({"code": key, "step": step, "detail": detail})

    rules = intent["rules"]
    ops = set(intent["operations"])
    product = intent["product"]
    count = intent["batches"]["count"]
    all_steps = [s for plan in plans for s in plan["steps"]]
    all_moves = [t for s in all_steps for t in s["transitions"]]
    devices = {k for s in all_steps for k in s["devices"]}
    for key in intent["explicit_devices"]:
        check(key in devices, "named_device", f"订单点名设备 {key}")
    for lot, p in intent["destinations"].items():
        check(
            any(
                t["subject"] == lot
                and p in (t["to_loc"], sag["locations"][t["to_loc"]]["owner"])
                and t["op"] in ("deliver_exit", "park")
                for t in all_moves
            ),
            "named_destination",
            f"{lot} 交付到 {p}",
        )
    if not all_steps:
        check(False, "empty_plan", "没有可模拟的工步")
        return checks, errors, ledger
    for index, (template, result) in enumerate(zip(templates, plans)):
        candidates = template["candidates"]
        scope = candidates["execution"]
        moves = [t for s in result["steps"] for t in s["transitions"]]
        actual = {t["op"] for t in moves}
        by_action = {verb: [t for t in moves if t["op"] == verb] for verb in actual}
        facts = [f for t in moves for f in t["effects"]]
        conditions = {f[0] for f in facts}
        processed = {f[2] for f in facts if f[0] == "processed"}
        delivery = [t for t in moves if t["op"] == "deliver_exit"]
        arms = {
            t["actor"]
            for t in moves
            if t["op"] in ("transfer", "assemble", "load_slot", "unload_slot", "handoff")
        }
        required = {
            "load": "load_slot" in actual or ("index" in actual and "human_transfer" in actual),
            "unload": bool(actual & {"unload_slot", "transfer", "human_transfer"}),
            "deliver": bool(delivery),
            "park": "parked" in conditions,
            "keep_empty": scope.get("stationary_empty") == product
            and not any(t["subject"] == product for t in moves),
            "exit_empty": "carrier_exited" in conditions,
            "return_slot": "returned_to_origin_slot" in conditions,
            "return_source": "returned" in conditions,
            "handoff": {"handoff", "place_held"} <= actual,
            "invert": "inverted" in conditions,
            "assemble": "assembled" in conditions,
            "tool_return": {"tool_take", "tool_return"} <= actual,
            "process": bool(processed),
            "index": "index" in actual,
            "store": "store" in actual,
            "retrieve": "retrieve" in actual,
            "mobile": "agv_group" in actual,
            "group_ship": "agv_group" in actual,
            "lift": "lift" in actual,
            "push": any(t.get("columns") and t["op"] == "load_slot" for t in moves),
            **{k: k in processed for k in ("wrap", "cut", "weld", "fasten", "press", "machine")},
        }
        for op in intent["operations"]:
            check(required.get(op, False), "operation", f"{product} 工艺动作 {op}")
        for actor in rules.get("processing_actors", []):
            check(
                any(t["actor"] == actor and t["op"] in ("process_tool", "process_machine") for t in moves),
                "actor_role",
                f"{actor} 执行加工",
            )
        if rules.get("unloader"):
            check(rules["unloader"] in arms, "unloader", f"{rules['unloader']} 执行卸料")
        if rules.get("human_feed"):
            check(
                any(sag["devices"][a]["device_type"] == "human_operator" for a in arms)
                or "human_transfer" in actual,
                "human_feed",
                "人员参与上料",
            )
        if rules.get("parallel_feeds"):
            check(
                any(len(r["steps"]) >= rules["parallel_feeds"] for r in result["parallel_groups"]),
                "parallel_feeds",
                f"同时进料 {rules['parallel_feeds']} 路",
            )
        if rules.get("welders"):
            workers = {
                t["actor"] for t in moves if t["op"] == "process_tool" and "weld" in t["process_kinds"]
            }
            check(
                len(workers) == rules["welders"]
                and any(len(r["steps"]) == len(workers) for r in result["parallel_groups"]),
                "parallel_weld",
                f"{rules['welders']} 台焊接设备可并行",
            )
        if "assemble" in ops:
            order = [f[1] for f in facts if f[0] == "assembled"]
            check(
                order == intent["lots"], "assembly_sequence", "按层装配同一套 " + " → ".join(intent["lots"])
            )
            check(
                all(
                    len(set(row)) == len(row) and len(row) == count
                    for row in candidates["inventory_sets"].values()
                ),
                "stock_identity",
                "核对实物库存身份与总成数量",
            )
            if rules.get("stations"):
                stations = {
                    p
                    for t in moves
                    for p in (t["from_loc"], t["to_loc"])
                    if sag["locations"][p]["role"] == "station"
                }
                check(
                    len(stations) == rules["stations"], "workstations", f"经过 {rules['stations']} 个不同工位"
                )
        if "handoff" in ops:
            check(
                any(
                    t["actor"] != t.get("partner") and len(set(t.get("grasp_regions", []))) >= 2
                    for t in by_action.get("handoff", [])
                ),
                "handoff_regions",
                "交接臂不同且具有两个抓取接口",
            )
        if product in sag["carriers"]:
            capacity = sag["carriers"][product]["capacity"]
            for action in ("load_slot", "unload_slot"):
                events = by_action.get(action, [])
                if not events:
                    continue
                counts = Counter()
                for t in events:
                    counts[t["subject"]] += t["units"]
                for lot in intent["lots"]:
                    expected = intent["lot_catalog"][lot]["quantity"]
                    check(counts[lot] == expected, "lot_quantity", f"{action} {lot} 每盘 {expected} 件")
                check(sum(counts.values()) == capacity, "carrier_capacity", f"共 {capacity} 个槽位")
            if "return_slot" in ops:
                entries = [row for row in result["simulation"] if "slots" in row]
                check(
                    len(entries) == 2
                    and entries[0]["slots"] == entries[1]["slots"]
                    and entries[0]["tokens"] == entries[1]["tokens"],
                    "slot_identity",
                    "加工前后每件身份和槽位一致",
                )
            if rules.get("rows"):
                groups = by_action.get("load_slot", [])
                check(
                    len(groups) == rules["rows"] and all(t["units"] == rules["row_size"] for t in groups),
                    "row_size",
                    f"{rules['rows']} 排 × {rules['row_size']} 件",
                )
            if rules.get("grip"):
                grip = rules["grip"]
                loads = by_action.get("load_slot", []) or (
                    by_action.get("unload_slot", []) if rules.get("unloader") else []
                )
                check(
                    any(t.get("grip_size", 1) == grip for t in loads)
                    and all(t["units"] % t.get("grip_size", 1) == 0 for t in loads),
                    "grip",
                    f"每次抓取 {grip} 件，余数为零",
                )
            if rules.get("layers") and rules.get("per_layer"):
                expected = rules["layers"] * rules["per_layer"]
                lots = Counter()
                for t in by_action.get("load_slot", []):
                    lots[t["subject"]] += t["units"]
                check(
                    sum(n for n in lots.values() if n >= rules["per_layer"]) == expected,
                    "layers",
                    f"{rules['layers']} 层 × {rules['per_layer']} 件",
                )
        if "cut" in ops:
            cut = [t for t in moves if t["op"] == "process_machine" and "cut" in t["process_kinds"]]
            check(len(cut) == 1 and cut[0]["units"] == count, "cut_count", f"母材共 {count} 件")
            bins = {}
            for lot in intent["lots"]:
                events = [t for t in moves if t["subject"] == lot]
                store = [t for t in events if t["op"] == "store"]
                release = [t for t in events if t["op"] == "retrieve"]
                take = [t for t in events if t.get("rack_pickup")]
                good = len(store) == len(release) == len(take) == 1
                if good:
                    put, leave, pick = store[0], release[0], take[0]
                    bins[lot] = put["actor"]
                    size = rules.get("group_size", count)
                    good = (
                        put["actor"] == leave["actor"]
                        and put["units"] == leave["units"] == pick["units"] == size == count
                    )
                    logs = {row["transition"]: row for row in result["simulation"]}
                    identities = logs.get(put["id"], {}).get("tokens", [])
                    shipped = logs.get(pick["id"], {}).get("tokens", [])
                    good = good and len(set(identities)) == count and identities == shipped
                    for batch, token in enumerate(identities, 1):
                        ledger.append(
                            {
                                "lot": lot,
                                "storage": put["actor"],
                                "input_batch": batch,
                                "received": token,
                                "balance": batch,
                            }
                        )
                    ledger.append(
                        {
                            "lot": lot,
                            "storage": put["actor"],
                            "withdrawn": shipped,
                            "balance": len(identities) - len(shipped),
                        }
                    )
                check(good, "group_inventory", f"{lot} 逐批入库、整组出库、身份守恒")
            if rules.get("separate"):
                check(len(set(bins.values())) == len(intent["lots"]), "separate_bins", "每种物料占用不同料箱")
        if rules.get("levels"):
            check(
                len(set(scope.get("storage_levels", []))) == count, "storage_levels", "入库层数覆盖每件来料"
            )
        if rules.get("priority"):
            check(bool(scope.get("machine", {}).get("completed_first")), "priority", "空闲时优先取完工件")
    if rules.get("alternate") or rules.get("two_sides"):
        picks = []
        for plan in plans:
            picked = [
                t["actor"] for step in plan["steps"] for t in step["transitions"] if t["op"] == "load_slot"
            ]
            if picked:
                picks.append(picked[0])
        check(len(set(picks)) >= 2, "independent_sides", "两侧分别具有可执行的抓取者")
        if rules.get("alternate"):
            n = sag["carriers"][product]["capacity"]
            order = [picks[i % len(picks)] for i in range(n * (count or len(plans)))] if picks else []
            check(
                bool(order) and all(a != b for a, b in zip(order, order[1:])),
                "alternating_picks",
                "按到料序号轮换抓取",
            )
            ledger.append(
                {"operation": "alternate", "pickup_actors": order, "scope": "order" if count else "cycle"}
            )
    if rules.get("machine_order"):
        observed = [
            sag["devices"][t["candidates"]["execution"]["machine"]["actor"]]["equipment_number"]
            for t in templates
        ]
        check(observed == rules["machine_order"], "machine_order", "机台序号与指定循环一致")
    if rules.get("per_layer") and count and "wrap" in ops:
        boxes = rules.get("layers", 1) * rules["per_layer"] * count
        pads = (rules.get("layers", 1) - 1) * count
        declared = quoted_counts(intent["instruction"])
        check(
            all(n in declared for n in (boxes, pads)) if "共" in intent["instruction"] else True,
            "order_quantity",
            f"整单 {boxes} 盒，{pads} 张垫板",
        )
    return checks, errors, ledger
