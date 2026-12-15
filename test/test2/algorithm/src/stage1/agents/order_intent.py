"""把模型提取的订单语义绑定到静态库存、槽位组和装配族。禁止从评测任务补充目标。"""

from collections import defaultdict
from graphlib import TopologicalSorter
import re

from .goal_parser import named, quoted_counts, request
from ..search import process_kind


ACTIONS = {
    "load": "将散件装入载具",
    "unload": "从载具取出",
    "deliver": "交付客户或出线",
    "exit_empty": "空载具出线",
    "keep_empty": "原位留下空容器",
    "return_slot": "同件回到原槽",
    "return_source": "送回原供料处",
    "park": "满载停放并保留支承",
    "handoff": "两人或双臂交接",
    "invert": "翻转工件",
    "store": "入库、分箱暂存",
    "retrieve": "出库取回",
    "cut": "切割分件",
    "assemble": "零件结合成总成",
    "fasten": "加固或紧固",
    "weld": "焊接或点焊",
    "press": "压装",
    "machine": "机床加工",
    "process": "指定工区加工",
    "index": "分度转位",
    "tool_return": "取用工具并归还",
    "wrap": "缠膜",
    "push": "横推装载",
    "group_ship": "成组集齐后交付",
    "lift": "升降对位",
    "mobile": "移动运输车或叉车运送",
}
RULES = {
    "stops": "单盘明确限定的停靠次数",
    "parallel_feeds": "同时开始的独立进料路数",
    "stations": "有明确数量时的作业工位总数",
    "welders": "同时点焊的独立执行者数量",
    "row_size": "一次横推件数",
    "rows": "每盘排数",
    "grip": "单次抓取件数",
    "layers": "每盘层数",
    "per_layer": "每层件数",
    "group_size": "出库后一次运输的件数",
    "alternate": "按实际来料次序交替抓取，布尔值",
    "two_sides": "要求双侧作业，布尔值",
    "separate": "按类别独立分箱或分流，布尔值",
    "levels": "要求不同层入库，布尔值",
    "priority": "完工优先取走，布尔值",
    "machine_order": "按订单指定的机台序号依次循环，整数数组",
    "processing_actors": "原文点名的加工设备编号数组，按操作顺序",
    "unloader": "原文点名的卸件者编号",
    "human_feed": "要求人员上料，布尔值",
    "sequential": "各组依次操作，布尔值；交付后空盘退出本身不要求分拣串行",
}
# 只验收订单里明确出现的业务动作。这里不决定执行者、候选路线或设备顺序。
MANDATORY = {
    "交替抓": ("alternate",),
    "双侧": ("two_sides",),
    "分箱": ("separate",),
    "分层入库": ("levels",),
    "原槽": ("return_slot",),
    "归还工具|工具.*归还": ("tool_return",),
    "加固|紧固": ("fasten",),
    "装配|完整.{0,6}总成": ("assemble",),
    "焊": ("weld",),
    "缠膜": ("wrap",),
    "横推": ("push",),
    "切出|切割": ("cut",),
    "成组": ("group_ship",),
    "空盘.*退出|空托盘退出|空盘.*回收": ("exit_empty",),
    "瓶头朝下": ("invert",),
    "交接.*瓶|两臂.*交接": ("handoff",),
    "分度": ("index",),
    "叉车": ("mobile",),
    "入库": ("store",),
    "出库": ("retrieve",),
    "停在|依次停稳": ("park",),
    "并发进料|同时进料|送料.*同时进行": ("parallel_feeds",),
    "完工.*优先": ("priority",),
    "升降台": ("lift",),
    "层间": ("layers",),
    "并行点焊": ("welders",),
}


def slot_groups(sag, carrier):
    groups = {}
    for slot in sag["carriers"][carrier]["slots"]:
        ref = slot["material_template"]
        key = ref + "#" + slot["category"]
        group = groups.setdefault(
            key, {"ref": ref, "category": slot["category"], "variant": slot.get("variant"), "quantity": 0}
        )
        group["quantity"] += 1
    return groups


def observations(sag, instruction):
    """载具按槽型，固定实物按同型总成归并；保留可用于反查的原始身份。"""
    catalog = {}
    assemblies = []
    families = defaultdict(list)
    for ref, item in sag["materials"].items():
        if item["components"]:
            family = [ref, *item["components"]]
            signature = tuple(sag["materials"][key]["display_name"] for key in family)
            families[signature].append(family)
    members = set()
    for family in families.values():
        first, *others = family
        assemblies.append(
            {
                "root": first[0],
                "parts": first,
                "mates": sag["materials"][first[0]]["mates"],
                "instances": len(family),
            }
        )
        members.update(ref for group in others for ref in group)
    carriers = {}
    for carrier, data in sag["carriers"].items():
        slots = slot_groups(sag, carrier)
        catalog.update(slots)
        carriers[carrier] = {
            "capacity": data["capacity"],
            "slots": list(slots),
            "states": [i["load_state"] for i in data["instances"]],
        }
        if data.get("stock"):
            carriers[carrier]["stock_count"] = len(data["stock"]["nodes"])
    grouped = {g["ref"] for g in catalog.values()}
    materials = {}
    for ref, item in sag["materials"].items():
        if ref in members:
            continue
        materials[ref] = {
            k: item[k]
            for k in (
                "display_name",
                "initial_count",
                "tool_rack",
                "finished_as",
                "cut_from",
                "process_targets",
                "grasp_regions",
                "operation",
            )
            if item.get(k)
        }
        if ref not in grouped and not item.get("tool_rack"):
            catalog[ref] = {"ref": ref, "quantity": 1}
    devices = {
        k: {"type": v["device_type"], "tools": list(v["interfaces"].keys() - {"mount_base"})}
        for k, v in sag["devices"].items()
        if k not in sag["materials"] and k not in carriers
    }
    for key, dev in devices.items():
        dev["tools"].sort()
        if sag["devices"][key].get("cycle"):
            dev["stations"] = len(sag["devices"][key]["cycle"])
        if sag["devices"][key].get("station_operations"):
            dev["station_operations"] = sag["devices"][key]["station_operations"]
        if sag["devices"][key].get("equipped_process"):
            dev["equipped_process"] = sag["devices"][key]["equipped_process"]["kind"]
        if sag["devices"][key].get("equipment_number"):
            dev["equipment_number"] = sag["devices"][key]["equipment_number"]
    return {
        "protocol": "order-intent/2",
        "instruction": instruction,
        "materials": materials,
        "carriers": carriers,
        "assemblies": assemblies,
        "devices": devices,
        "lot_catalog": catalog,
        "explicit_terminals": [p for p in sag["locations"] if named(instruction, p)],
        "explicit_devices": [d for d in devices if named(instruction, d)],
        "actions": ACTIONS,
        "rule_fields": RULES,
    }


def positive(value):
    return type(value) is int and value > 0


def reconcile_roles(instruction, sag, rules, notes):
    """核对硬约束的引用片段。只有面向载具的停车次数计入停靠，人员按同一分句中的动作绑定。"""
    if "stops" in rules:
        match = re.search(r"(?:停靠|停站|停车|停)\s*([零一二三四五六七八九十百千两0-9]+)\s*次", instruction)
        if not match:
            notes.append(f"订单没有明确停车次数，移除推测的 {rules.pop('stops')} 次停靠约束")
        elif rules["stops"] not in quoted_counts(match[1] + "件"):
            raise ValueError("停靠次数与原文不符")
    for clause in re.split(r"[，。；,;]", instruction):
        arms = [a for a, d in sag["devices"].items() if d["device_type"] == "robot_arm" and named(clause, a)]
        if len(arms) != 1 or not re.search(r"卸料|卸件|抓放|取出", clause):
            continue
        actor = arms[0]
        if rules.get("unloader", actor) != actor:
            raise ValueError("卸料执行者与原文不符")
        rules["unloader"] = actor
        if actor in rules.get("processing_actors", []) and not re.search(r"加工|焊接|紧固|加固", clause):
            rules["processing_actors"].remove(actor)
            notes.append(f"按原文“{clause}”将 {actor} 绑定到卸料动作")


def check_quantifiers(instruction, rules, product, sag, ordered, lots, destinations, count):
    """独立交叉核对明确量词、层序和去向，防止模型遗漏要求后以少量目标取得通过。"""
    issues = []
    number = r"([零一二三四五六七八九十百千两0-9]+)"

    def read(token):
        return next(iter(quoted_counts(token + "件")))

    for key, pattern in (
        ("parallel_feeds", number + r"路并(?:发|行)进料"),
        ("stations", r"(?<![第、零一二三四五六七八九十百千两0-9])" + number + r"(?:个)?工(?:区|位)"),
        ("grip", r"每次(?:取|抓取)" + number),
        ("rows", number + r"排装完"),
        ("welders", number + r"台焊接"),
        ("group_size", r"每类" + number + r"件.{0,12}成组"),
        ("per_layer", r"每层" + number + r"盒"),
        ("layers", r"每盘" + number + r"层"),
        ("stops", r"(?:停靠|停)" + number + r"次"),
    ):
        match = re.search(pattern, instruction)
        if match and rules.get(key) != read(match[1]):
            issues.append(f"按原文“{match[0]}”核对 {key}")
    machine_sequence = [read(token) for token in re.findall("第" + number + "台", instruction)]
    if machine_sequence and rules.get("machine_order") != machine_sequence:
        issues.append("机台先后与原文次序不符")
    if product not in sag["carriers"]:
        return issues
    capacity = sag["carriers"][product]["capacity"]
    quota = re.search(r"(?:单盘|每盘|各盘)" + number + r"(?:件|盒|箱)", instruction)
    if quota and read(quota[1]) != capacity:
        issues.append("单盘件数与满盘容量不一致")
    total = re.search(r"共\s*" + number + r"(?:个)?纸箱", instruction)
    if total and count and read(total[1]) != capacity * count:
        issues.append("订单箱数与总盘数、每盘配额不能同时成立")
    keywords = {
        "gray": "灰",
        "brown": "棕",
        "cover": "盖板",
        "plate": "盖板",
        "lower": "下层",
        "upper": "上层",
    }
    layer_positions = []
    for key in ordered:
        lot = lots.get(key, {})
        label = keywords.get(lot.get("variant")) or keywords.get(lot.get("category"))
        if not label:
            continue
        if label in ("下层", "盖板", "上层") and label in instruction:
            layer_positions.append(instruction.index(label))
        for clause in re.split("[；。，]", instruction):
            if label not in clause:
                continue
            named_points = [p for p in sag["locations"] if named(clause, p)]
            if len(named_points) == 1 and destinations.get(key) != named_points[0]:
                issues.append(f"{label} 的交付位置与订单分句不符")
            units = re.search(re.escape(label) + r"\s*" + number + r"(?:件|块)", clause)
            if units and read(units[1]) != lot.get("quantity"):
                issues.append(f"{label} 需求与槽位数不符")
    if layer_positions != sorted(layer_positions):
        issues.append("装卸组顺序与订单层次不符")
    return issues


def decode_intent(raw, observation, sag, *, revision=10):
    """消除可追溯的别名差异。硬约束缺失、物料计数矛盾和未覆盖的工艺要求均需返回修复。"""
    if not isinstance(raw, dict):
        raise ValueError("订单解析需要 JSON 对象")
    instruction = observation["instruction"]
    count, unit = raw.get("count"), raw.get("unit")
    lots, refs = observation["lot_catalog"], sag["materials"]
    product = raw.get("product")
    requirements = []
    notes = []
    if unit not in ("pallet", "item", "assembly", "sheet") or count is not None and not positive(count):
        raise ValueError("unit 或 count 无效")
    if product not in sag["carriers"] and product not in observation["materials"]:
        raise ValueError("请从载具或物料中选择主载荷模板")
    if product in refs and refs[product].get("tool_rack"):
        raise ValueError("随工工具不能作为主产品")

    def normalize_lot(key):
        if key in lots:
            return key
        matches = [n for n, lot in lots.items() if key in (lot.get("ref"), lot.get("category"))]
        return matches[0] if len(matches) == 1 else key

    ops = raw.get("operations")
    ordered = raw.get("lots")
    rules = raw.get("rules", {})
    if not isinstance(ops, list) or not ops or not all(isinstance(op, str) for op in ops):
        raise ValueError("operations 须列出订单要求的动作")
    ops = list(dict.fromkeys(op if op in ACTIONS else process_kind(op) for op in ops))
    if set(ops) - ACTIONS.keys():
        requirements.append("未知动作 " + str(sorted(set(ops) - ACTIONS.keys())))
    if not isinstance(ordered, list) or not all(isinstance(k, str) for k in ordered):
        raise ValueError("lots 应为载荷键数组")
    ordered = [normalize_lot(k) for k in ordered]
    if not isinstance(rules, dict) or set(rules) - RULES.keys():
        raise ValueError("rules 只使用 rule_fields 中的键")
    rules = {k: v for k, v in rules.items() if v not in (None, False, [], "")}
    for key, val in list(rules.items()):
        if key == "machine_order":
            if not isinstance(val, list) or not all(positive(n) for n in val):
                raise ValueError("machine_order 填原文的机台序号整数数组")
        elif key in ("processing_actors", "unloader"):
            actors = [val] if isinstance(val, str) else val
            if not isinstance(actors, list) or not all(
                isinstance(a, str) and a in observation["devices"] for a in actors
            ):
                raise ValueError("执行者引用了现场不存在的设备")
            hard = [a for a in actors if a in observation["explicit_devices"]]
            if hard != actors:
                notes.append(f"未点名的候选执行者 {sorted(set(actors)-set(hard))} 交由检索确认")
            if not hard:
                del rules[key]
            elif key == "unloader":
                if len(hard) != 1:
                    raise ValueError("unloader 须为单一设备编号")
                rules[key] = hard[0]
            else:
                rules[key] = hard
        elif "布尔值" in RULES[key]:
            if type(val) is not bool:
                raise ValueError(f"{key} 应为布尔值")
        elif not positive(val):
            raise ValueError(f"{key} 应为正整数")
    if "parallel_feeds" in rules and not re.search(
        "同时.*(上料|入线|进料)|进料.*同时|送料.*同时|并发|并行.*进料", instruction
    ):
        rules.pop("parallel_feeds")
        notes.append("并行加工与并行进料分别核对")
    if "two_sides" in rules and not re.search("双侧|两侧|两边", instruction):
        rules.pop("two_sides")
        notes.append("双臂交接与双侧装载分别核对")
    if revision >= 7:
        reconcile_roles(instruction, sag, rules, notes)
        if revision >= 9 and rules.get("processing_actors") and "加工" in instruction:
            if not re.search(r"焊|压装|冲压|加固|紧固|钻|车削|切割", instruction):
                inferred = {"weld", "press", "fasten", "process"}
                if inferred.intersection(ops):
                    # 原文只点名执行者时，按该执行者的实际接口生成加工动作。其他设备的工具不能替它绑定。
                    generic = []
                    for op in ops:
                        actual = "process" if op in inferred else op
                        if actual not in generic:
                            generic.append(actual)
                    if generic != ops:
                        notes.append("订单只指定加工者，具体工艺按该设备和工件配对接口确定")
                    ops = generic
        if "machine" in ops and product in refs and not sag["initial"][product]:
            stock = [k for k, m in refs.items() if m.get("finished_as") == product and sag["initial"][k]]
            if len(stock) == 1:
                (source,) = stock
                notes.append(f"按加工契约从成品 {product} 反查毛坯 {source}，全程沿用实物身份")
                ordered = [source if k == product else k for k in ordered]
                product = source
    if product not in sag["carriers"] and set(ops) & {"load", "unload"}:
        matching = [p for p in sag["carriers"] if product in {r["ref"] for r in slot_groups(sag, p).values()}]
        if len(matching) == 1 and unit == "item" and count == sag["carriers"][matching[0]]["capacity"]:
            product, unit, count = matching[0], "pallet", 1
            notes.append("按唯一载具的整组槽位折算一批，保留原件数")
    destinations = {}
    if not isinstance(raw.get("destinations", {}), dict):
        raise ValueError("destinations 须为载荷到终点的对象")
    for key, dest in raw.get("destinations", {}).items():
        if not dest:
            continue
        if (
            dest not in sag["locations"]
            and dest not in sag["devices"]
            and dest not in [i["id"] for c in sag["carriers"].values() for i in c["instances"]]
        ):
            raise ValueError(f"现场无此终点 {dest}")
        if not named(instruction, dest):
            notes.append(f"{dest} 未在订单点名，作为待推导位置处理")
            continue
        if (
            dest in sag["devices"]
            and dest + ".exit" in sag["locations"]
            and re.search(re.escape(dest) + r"\s*(?:的)?出口", instruction)
        ):
            dest += ".exit"
        key = normalize_lot(key)
        if key not in lots and key != product:
            raise ValueError(f"无法将交付位置绑定到 {key}")
        destinations[key] = dest
    for site in observation["explicit_terminals"]:
        if site not in destinations.values():
            requirements.append(f"遗漏明确终点 {site}")
    for pattern, keys in MANDATORY.items():
        if re.search(pattern, instruction):
            requirements.extend(f"缺少 {k}" for k in keys if k not in ops and not rules.get(k))
    if product in sag["carriers"]:
        required = set(slot_groups(sag, product))
        if unit != "pallet":
            requirements.append("装卸载具按 pallet 计批，一个固定料箱按一个载具计")
        if not set(ops) & {"load", "unload", "return_slot"}:
            requirements.append("载具作业须表明装载 load、卸载 unload 或回原槽 return_slot")
        if "load" in ops and "unload" in ops and "return_slot" not in ops:
            requirements.append("不应把载具自身进出线写成载荷装卸")
        if "return_slot" in ops and "machine" not in ops:
            requirements.append("回原槽需注明加工动作 machine")
    elif "assemble" in ops:
        matches = [a for a in observation["assemblies"] if product in a["parts"]]
        if len(matches) != 1:
            raise ValueError("总成交付需要唯一装配族")
        (family,) = matches
        for dev in observation["devices"].values():
            for service in dev.get("station_operations", []):
                action = service["operation"]
                if service["part"] in family["parts"] and action not in ops:
                    if re.search("无需|不要|跳过|不做", instruction):
                        requirements.append("需要核对订单省略工序与专用工位的关系")
                        continue
                    ops.insert(ops.index("assemble") + 1, action)
                    notes.append(f"{service['site']} 与 {service['part']} 的加工接口匹配，补充 {action}")
        if product != family["root"]:
            notes.append(f"成员 {product} 反查总成根 {family['root']}")
            product = family["root"]
        required = set(family["parts"])
        # 配合关系给出几何依托。订单另列装配层序时保留模型对原文的解释。
        if (
            set(ordered) == required
            and family["mates"]
            and not re.search("按.+[、，].*装配|依次装配|先.+再", instruction)
        ):
            order = TopologicalSorter()
            for parent, child in family["mates"]:
                order.add(child, parent)
            inferred = list(order.static_order())
            if set(inferred) == required and inferred != ordered:
                notes.append(f"按配合关系排列零件 {ordered} → {inferred}")
                ordered = inferred
        if unit != "assembly":
            requirements.append("按完整总成 assembly 计批")
    elif "cut" in ops:
        required = {k for k, m in refs.items() if m.get("cut_from") == product}
        if product in ordered and len(ordered) == len(required) + 1:
            ordered.remove(product)
            notes.append("余料与母材同一身份，分别核对母材和切割子件")
        if not required or unit != "sheet":
            requirements.append("切割以 sheet 计批，母材为主载荷，列出所有子件")
    else:
        required = {product}
        if any(product in a["parts"] for a in observation["assemblies"]) and (
            "整" in instruction or unit == "assembly"
        ):
            requirements.append("目标为总成，缺少 assemble 和成员")
    if not ordered or set(ordered) != required or len(set(ordered)) != len(ordered):
        requirements.append("lots 须按业务顺序列出 " + str(sorted(required)) + "，每类一次")
    if set(ordered) - lots.keys():
        requirements.append("存在目录外的物料键")
    if not set(ops) & {"deliver", "return_source", "park", "exit_empty", "keep_empty"}:
        requirements.append("缺少最终交付、停放或回送状态")
    if "group_ship" in ops and (
        not rules.get("group_size") or rules["group_size"] not in quoted_counts(instruction)
    ):
        requirements.append("成组运输需填写原文一次交付数量 group_size")
    if rules.get("processing_actors"):
        movers = [a for a in rules["processing_actors"] if sag["devices"][a]["device_type"] == "agv"]
        if movers:
            rules["transport_actors"] = movers
            rules["processing_actors"] = [a for a in rules["processing_actors"] if a not in movers]
            notes.append("移动运输设备绑定在交付环节")
    if "push" in ops and not {"rows", "row_size"} <= rules.keys():
        requirements.append("横推需给出每排件数和总排数")
    if re.search("每次取|每次抓", instruction) and not rules.get("grip"):
        requirements.append("需填写单次抓取量 grip")
    if re.search("先第.+台.*再第.+台", instruction) and not rules.get("machine_order"):
        requirements.append("机台先后顺序须用 machine_order 表示")
    # 数量是业务输入。只用订单中的量词检查批数，不能把单盘配额当成总批数。
    quantity = {
        "pallet": r"(?:个(?:装好的|空)?托盘|只(?:空)?托盘|盘)",
        "sheet": r"张(?:板|原料)",
        "assembly": r"套",
        "item": r"(?:件|个瓶体)",
    }[unit]
    matches = re.findall(r"(?<![A-Za-z0-9_])([0-9]+|[零一二三四五六七八九十百千两]+)" + quantity, instruction)
    if matches:
        values = quoted_counts(matches[0] + "件")
        if values and count not in values:
            requirements.append(f"请核实原文批数 {matches[0]}，当前 count={count}")
    if count is None and re.search(r"同一只?托盘|装配一次|单盘|一只|料箱中|托盘与", instruction):
        count = 1
        notes.append("单个作业对象，按一批处理")
    if count is None and unit != "pallet":
        requirements.append("核对单件任务和显式批量，仍然未知可说明缺口")
    if revision >= 10:
        requirements.extend(
            check_quantifiers(instruction, rules, product, sag, ordered, lots, destinations, count)
        )
    evidence = raw.get("evidence", [])
    if (
        not isinstance(evidence, list)
        or not evidence
        or not all(isinstance(s, str) and s.strip() and s in instruction for s in evidence)
    ):
        requirements.append("evidence 每项须为原文连续引文")
    gaps = raw.get("unresolved", [])
    if not isinstance(gaps, list) or not all(isinstance(s, str) for s in gaps):
        requirements.append("unresolved 须为字符串数组")
    if requirements:
        raise ValueError("；".join(requirements))
    return {
        **({"schema_version": "grounded-order/2"} if revision >= 8 else {}),
        "batches": {"unit": unit, "count": count, "repeat_same_workflow": True},
        "product": product,
        "operations": ops,
        "lots": ordered,
        "lot_catalog": lots,
        "destinations": destinations,
        "rules": rules,
        "evidence": evidence,
        "unresolved": gaps,
        "normalizations": notes,
        "explicit_devices": observation["explicit_devices"],
        "instruction": instruction,
    }


def parse_intent(sag, instruction, model, system, ask, persist, *, repairs, revision=10):
    data = observations(sag, instruction)
    persist("goal-input.json", data)
    prompt = data
    for i in range(repairs + 1):
        raw = ask("goal-parser" if i == 0 else f"goal-repair-{i}", request(model, system, prompt))
        try:
            return decode_intent(raw, data, sag, revision=revision), i
        except (TypeError, ValueError, KeyError) as exc:
            if i == repairs:
                raise ValueError(f"目标解析未通过：{exc}") from exc
            feedback = {"code": "invalid_order_intent", "detail": str(exc)}
            persist(f"goal-feedback-{i}.json", feedback)
            prompt = {**data, "previous_intent": raw, "repair_feedback": feedback}
