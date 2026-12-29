"""Check explicit targets in text against a workcell's published physical constraints."""

import re
from algorithms.contracts import require
from .order import numeral

NUMBER = r"(?:[0-9]+|[一二两三四五六七八九十]+)"


def storage_targets(rack, device, order):
    text = order["instruction"]
    params = device["parameters"]
    requested = order["requirements"].get("slots")
    by_id = re.findall(r"(?<![a-zA-Z0-9_-])" + re.escape(rack) + r"\.slot[0-9]+(?![0-9])", text)
    positions = re.findall(
        rf"第?({NUMBER})\s*列\s*第?({NUMBER})(?:\s*(?:至|到|[-~])\s*第?({NUMBER}))?\s*层", text
    )
    by_cell = []
    if positions:
        rule = device["contract"].get("type_specific_contract", {}).get("cells", {}).get("id_rule")
        require(
            rule == "column_major_positive_x_to_negative_x_bottom_to_top",
            "CLARIFY",
            "本货架未发布列层编号规则，请明确指定库位 ID",
        )
        for col, start, end in positions:
            column = numeral(col)
            first, last = numeral(start), numeral(end or start)
            require(
                1 <= column <= params["columns"]
                and 1 <= first <= params["rows"]
                and 1 <= last <= params["rows"],
                "CAPACITY",
                f"目标库位超过货架容量 · {params['columns']} 列 {params['rows']} 层",
                device=rack,
            )
            direction = 1 if first <= last else -1
            for row in range(first, last + direction, direction):
                by_cell.append(f"{rack}.slot{(column-1)*params['rows']+row}")
    # Never silently substitute a different set of slots for an incomplete or conflicting order.
    if not positions and not by_id and not requested:
        require(
            not re.search(rf"({NUMBER})\s*(?:列|层)|\.slot", text),
            "CLARIFY",
            "请同时指定列和层，或在订单的 slots 中给出完整的库位 ID",
        )
    options = [value for value in (requested, by_id, by_cell) if value]
    if not options:
        return None
    require(
        all(o == options[0] for o in options), "CLARIFY", "订单文字与指定库位不一致，请核对列、层和 slots"
    )
    require(
        isinstance(options[0], list) and all(isinstance(slot, str) for slot in options[0]),
        "CLARIFY",
        "slots 应为库位 ID 列表",
    )
    require(len(options[0]) == order["quantity"], "CLARIFY", "指定库位数与订单件数不一致")
    return options[0]


def weld_angle(order, spec, table):
    text = order["instruction"]
    explicit = order["requirements"].get("process_deg")
    angle = re.search(r"(?:分度(?:至|到)?|转至|转到|旋转|转过)\s*(-?[0-9]+(?:\.[0-9]+)?)\s*(?:°|度)", text)
    if angle:
        value = float(angle[1])
        require(explicit is None or explicit == value, "CLARIFY", "文字角度与 process_deg 不一致")
        explicit = value
    require(
        explicit is None or explicit == spec["process_deg"],
        "CLARIFY",
        f"{table} 的加工工位标定为 {spec['process_deg']}°，请修订订单或重新标定，不能直接替换工位",
        device=table,
    )


def dispatch_order(order, machines):
    explicit = order["requirements"].get("dispatch_order")
    requested = re.search(
        r"(?:先送|先由|首件送|首件由|优先使用)\s*(?:给|到)?\s*(MC\d+|第[一二12]台)",
        order["instruction"],
        re.I,
    )
    if requested:
        label = requested[1].upper()
        first = "MC" + str(numeral(label[1])) if label.startswith("第") else label
        require(first == machines[0], "CLARIFY", "首件派工与当前装配的派工顺序不符 · " + " → ".join(machines))
    require(
        explicit is None or explicit == machines,
        "CLARIFY",
        "请核对当前任务书的机床顺序 · " + " → ".join(machines),
    )


def check_stops(order):
    stops = re.search(rf"(?:停|停靠)\s*({NUMBER})\s*次", order["instruction"])
    require(
        not stops or numeral(stops[1]) == 1,
        "CLARIFY",
        "本装配每盘在分拣区共用一次停位，请核对是否接受单次停靠",
    )
