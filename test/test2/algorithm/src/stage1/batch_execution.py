"""展开工步 DAG 的批次范围。逐件追踪载荷、在架库存、原槽归还及整单只执行一次的工步。"""

from collections import Counter, defaultdict
from itertools import zip_longest

from .routing import require


def expand_steps(plan, *, production=False, closing=False, skip_stack=False):
    """整单出货推迟到最后一张母材完成；逐件加工在取件后立即加工并原槽放回。"""
    for step in plan["steps"]:
        once = step["repeat"] == "once_per_order"
        if production and once != closing or skip_stack and once:
            continue
        moves = step["transitions"]
        if (
            step["repeat"] == "per_item"
            and len(moves) > 1
            and all(t["units"] == moves[0]["units"] for t in moves)
        ):
            runs = moves[0]["units"]
        else:
            runs = 1
        for _ in range(runs):
            for t in moves:
                units = 1 if runs > 1 or production and not closing else t["units"]
                yield step["id"], t, units


def replay_batches(intent, sag, templates, plans):
    """用独立的逐批库存账核对符号仿真中成组表示的操作，不能复制库存来满足出货。"""
    ref = intent["product"]
    rules = intent["rules"]
    count = intent["batches"]["count"]
    period = len(plans)
    scope = templates[0]["candidates"]["execution"]
    cycles = 1 if scope.get("aggregate") and not scope.get("accumulation") else count or period
    log = []
    shipment = Counter()
    moved = Counter()
    groups = Counter()
    reserved = []
    inventory = defaultdict(list)
    stock_taken = set()
    inspected = set()
    parked = set()
    receipts = set()
    slots = sag["carriers"].get(ref, {}).get("slots", [])
    stock = sag["carriers"].get(ref, {}).get("stock", {})
    for batch in range(cycles):
        lane = batch % period
        c = templates[lane]["candidates"]
        plan = plans[lane]
        production = bool(c["execution"].get("accumulation"))
        lots = defaultdict(list)
        seated = {}
        origin = {}
        attachments = []
        execution = {"batch": batch + 1, "cycle": lane + 1, "steps": [], "receipts": [], "picks": []}
        for row in c["initial"]:
            kind, lot, site = row["fact"]
            if kind not in ("at", "supply", "on_carrier"):
                continue
            n = 1 if production else row["count"]
            if kind == "on_carrier":
                template, _, category = lot.partition("#")
                for item in sag["carriers"][site]["instances"]:
                    for binding in item["bindings"]:
                        if (binding["prototype_ref"], binding["category"]) == (template, category):
                            token = f"{batch+1}/{binding['material']}"
                            slot = binding["location"].split(".", 1)[-1]
                            require(slot not in seated, f"槽位 {slot} 初态冲突")
                            seated[slot] = token
                            origin[token] = slot
                            lots[kind, lot, site].append(token)
                require(len(lots[kind, lot, site]) == n, f"{lot} 初态绑定数量不符")
            elif lot in c["inventory_sets"]:
                part = c["inventory_sets"][lot][batch]
                require(part not in stock_taken, f"重复领用库存 {part}")
                stock_taken.add(part)
                lots[kind, lot, site].append(part)
                execution.setdefault("stock", []).append(
                    {"template": lot, "instance": part, "point": sag["materials"][part]["initial_locations"]}
                )
            elif lot == ref and stock:
                if batch == 0:
                    lots[kind, lot, site] = [f"GLB/{node}" for node in stock["nodes"][:n]]
                else:
                    require(reserved, "整垛库存已耗尽")
                    point, token = reserved.pop(0)
                    lots["at", lot, point].append(token)
            else:
                lots[kind, lot, site] = [f"{batch+1}/{lot}/{j+1}" for j in range(n)]
        records = list(expand_steps(plan, production=production, skip_stack=bool(stock and batch)))
        if production and batch == cycles - 1:
            records.extend(expand_steps(plan, production=True, closing=True))
        for sid, t, n in records:
            sub = t["subject"]
            op = t["op"]
            a, b = t["from_loc"], t["to_loc"]
            if not execution["steps"] or execution["steps"][-1] != sid:
                execution["steps"].append(sid)
            consumes = [
                tuple(f) for f in t["consume"] if f[0] in ("at", "on_carrier", "held", "supply", "stored")
            ]
            tokens = []
            for key in consumes:
                items = inventory[key] if key[0] == "stored" else lots[key]
                require(len(items) >= n, f"批 {batch+1} {sid} 的 {key} 库存 {len(items)}，需要 {n}")
                tokens = items[:n]
                del items[:n]
            if not consumes:
                tokens = lots["at", sub, a][:n]
            if op == "unload_slot":
                for token in tokens:
                    require(seated.pop(origin[token], None) == token, "卸件身份与原槽不符")
            if op == "load_slot":
                template, _, category = sub.partition("#")
                free = [
                    s["slot_id"]
                    for s in slots
                    if s["material_template"] == template
                    and s["category"] == category
                    and s["slot_id"] not in seated
                ]
                require(len(free) >= n and len(tokens) == n, f"{sub} 装入与空槽数量不符")
                for j, token in enumerate(tokens):
                    cell = origin.get(token, free[j])
                    require(cell in free and cell not in seated, f"回槽位置 {cell} 不可用")
                    if "return_slot" in intent["operations"]:
                        require(token in inspected and cell == origin.get(token), "原件未经加工或未回原槽")
                    seated[cell] = token
                grip = t.get("grip_size", n if t.get("columns") else 1)
                require(n % grip == 0, "末次抓取件数不足")
                groups[sub] += n // grip
                execution["picks"].extend([t["actor"]] * (n // grip))
                moved[sub] += n
            if op == "process_machine":
                require(len(tokens) == n and not inspected.intersection(tokens), "加工身份重复或来料缺失")
                inspected.update(tokens)
            if op == "store":
                key = ("stored", sub, b)
                inventory[key].extend(tokens)
                actor = t["actor"]
                limit = sag["devices"][actor].get("rack_capacity")
                used = sum(len(v) for k, v in inventory.items() if sag["locations"][k[2]]["owner"] == actor)
                require(not limit or used <= limit["total"], f"{actor} 跨批超容")
                execution.setdefault("stored", []).append(
                    {"lot": sub, "cell": b, "balance": len(inventory[key]), "tokens": tokens}
                )
            if op == "retrieve":
                execution.setdefault("retrieved", []).append({"lot": sub, "cell": a, "tokens": tokens})
            if op == "agv_group" and t.get("rack_pickup"):
                require(n == rules.get("group_size") and len(tokens) == n, "出货未达到规定的成组数量")
            for f in t["effects"]:
                if f[0] == "attached":
                    attachments.extend(tokens)
                if f[0] in ("at", "on_carrier", "held") and f not in t["requires"]:
                    produced = tokens if f[1] == sub else [f"{token}/{f[1]}" for token in tokens]
                    require(len(produced) == n, f"{sid} 缺少物料身份")
                    if stock and any(ff[0] == "stack_ready" for ff in t["effects"]):
                        require(batch == 0 and not reserved, "整垛进料重复执行")
                        reserved = [(f[2], token) for token in produced[1:]]
                        produced = produced[:1]
                    lots[tuple(f)].extend(produced)
                if f[0] in ("delivered", "carrier_exited", "parked", "returned"):
                    if sub == ref and slots:
                        expected = 0 if f[0] == "carrier_exited" else len(slots)
                        require(len(seated) == expected, f"交付时占用 {len(seated)} 槽，目标 {expected}")
                    if "assemble" in intent["operations"] and sub == ref:
                        require(len(set(attachments)) == len(intent["lots"]) - 1, "交付总成未包含全部零件")
                    target = b
                    if f[0] == "parked":
                        positions = c["execution"]["parking_positions"]
                        require(batch < len(positions), "满载载具数量超出已登记停车位")
                        target = positions[batch]
                        require(target not in parked, "停车位已占用")
                        parked.add(target)
                    require(
                        len(tokens) == n and len(set(tokens)) == n and not receipts.intersection(tokens),
                        f"{sid} 存在重复交付或匿名物料",
                    )
                    receipts.update(tokens)
                    shipment[sub] += n
                    execution["receipts"].append(
                        {"lot": sub, "tokens": tokens, "state": f[0], "target": target}
                    )
        if slots:
            execution["slots"] = seated
        if attachments:
            execution["attached"] = attachments
        if "keep_empty" in intent["operations"]:
            require(not seated, "应留在原位的容器没有卸空")
        log.append(execution)
    require(not reserved, "整垛中的托盘未全部分配")
    require(not any(inventory.values()), "整单结束后仍有待出库物料")
    if "cut" in intent["operations"]:
        require(all(shipment[x] == count for x in [ref, *intent["lots"]]), "切割子件或余料交付数量不符")
    elif "store" in intent["operations"]:
        require(sum(shipment.values()) == count, "入库和出库实物数量不一致")
    elif slots and "unload" in intent["operations"] and "return_slot" not in intent["operations"]:
        require(
            all(shipment[x] == cycles * intent["lot_catalog"][x]["quantity"] for x in intent["lots"]),
            "卸载交付总量不符",
        )
        if "exit_empty" in intent["operations"]:
            require(shipment[ref] == cycles, "空盘退出数量不符")
    else:
        require(shipment[ref] == cycles, "产品交付总量与订单不符")
    pickup_order = []
    if rules.get("alternate"):
        # 同波次各侧取一件后轮换。交替约束落在抓取事件上，避免把整盘串行误判为交替。
        for start in range(0, len(log), period):
            for row in zip_longest(*(job["picks"] for job in log[start : start + period])):
                pickup_order.extend(actor for actor in row if actor)
        require(all(a != b for a, b in zip(pickup_order, pickup_order[1:])), "实际抓箱顺序没有交替")
    return {
        "scope": "order" if count else "cycle",
        "runs": log,
        "deliveries": dict(shipment),
        "loaded": dict(moved),
        "grips": dict(groups),
        "pickup_order": pickup_order,
        "stock_items": len(stock_taken),
        "processed_items": len(inspected),
        "unique_receipts": len(receipts),
    }
