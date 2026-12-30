"""Extract platform order constraints without reading a program or an expected answer."""

import re
import json
from algorithms.contracts import APPS, read, require, validate_order_count, Issue, digest
from algorithms.scene.observe import remap

ORDERS = read(APPS / "algorithms/resources/orders.json")
PROFILES = {
    "robot-handoff@1": "handoff",
    "layered-unloading@1": "unload",
    "pallet-machining@1": "machine",
    "warehouse.virtual-linear@1": "storage",
    "human-indexed-processing@1": "weld",
    "collaborative-assembly@1": "assemble",
    "indexed-assembly-pipeline@1": "index",
    "row-pallet-loading@1": "push",
    "parallel-machine-tending@1": "turn",
    "conveyor-assembly@1": "line_weld",
    "layered-packaging@1": "wrap",
    "sheet-cutting-logistics@1": "cut",
    "parallel-pallet-loading@1": "dual_load",
}
DIGITS = "零一二三四五六七八九"


def numeral(s):
    if s.isdigit():
        return int(s)
    if "十" in s:
        a, b = s.split("十", 1)
        return (DIGITS.index(a) if a else 1) * 10 + (DIGITS.index(b) if b else 0)
    return DIGITS.index(s.replace("两", "二"))


def classify(scene):
    manifest = scene.manifest
    profile = manifest.get("runtime_profile")
    if profile in PROFILES:
        return PROFILES[profile]
    kinds = {e["kind"] for e in manifest.get("environment", [])}
    if "stationary_loaded_bin" in kinds:
        return "empty_bin"
    if "external_pallet_exchange" in kinds:
        return "load"
    if "finite_loaded_carrier_supply" in kinds:
        return "sort"
    if scene.of_type("conveyor") and scene.of_type("robot_arm") and scene.of_type("workpiece"):
        return "transfer"
    raise Issue("CAPABILITY", "当前现场没有可用的物流组合，请补齐输送、工件和取放设备")


def numbers(text, unit):
    text = re.sub(r"每\s*(?:一)?(?:托)?盘\s*(?:装|有|含)?\s*(?=[0-9一二三四五六七八九十]+\s*件)", " ", text)
    matches = re.findall(r"([0-9]+|[一二两三四五六七八九十]+)\s*(?:个|张)?(?:空)?(?:" + unit + ")", text)
    return [numeral(v) for v in matches]


def parse(scene, raw, ids):
    if isinstance(raw, str) and raw.strip().startswith(("{", "[")):
        raw = json.loads(raw)
    if isinstance(raw, list):
        require(len(raw) == 1, "CLARIFY", "请每次选择一张订单")
        raw = raw[0]
    if isinstance(raw, str):
        raw = {"instruction": raw}
    require(isinstance(raw, dict), "ORDER", "订单必须是文本或对象")
    require(raw.get("scene_id", scene.sid) == scene.sid, "SCENE", "订单和现场标识不同")
    text = raw.get("instruction", "").strip()
    require(0 < len(text) <= 4000, "CLARIFY", "请补充物料、目标和总量")
    requirements = raw.get("requirements", {})
    require(isinstance(requirements, dict), "ORDER", "订单要求必须为对象")
    if raw.get("namespace") == "observation":
        require(raw.get("map_sha256") == digest(ids), "STALE", "订单编号表已变化")
        requirements = remap(requirements, ids["inverse"])
        text = re.sub(
            r"(?<![A-Za-z0-9_])([A-Z][0-9]+)(?=\.|[^A-Za-z0-9_]|$)",
            lambda m: ids["inverse"].get(m[1], m[1]),
            text,
        )
    else:
        require(raw.get("namespace", "workbench") == "workbench", "CLARIFY", "请标明工作台或观测编号")
    for key, device in scene.devices.items():
        require(
            not device["contract"].get("simulation_blocker"),
            "CAPABILITY",
            key + " · 已提取几何，但尚未发布独立执行签名和物理标定。请使用已标定设备包或整场装配。",
            device=key,
        )
    kind = classify(scene)
    if kind == "transfer":
        for key, device in scene.devices.items():
            contract = device["contract"]
            required = {"conveyor": "1.3", "robot_arm": "1.4", "workpiece": "1.3"}.get(scene.type(key))
            require(
                required and contract.get("contract_version") == required
                and (scene.type(key) != "robot_arm" or "pick_and_place" in scene.skills(key)),
                "CAPABILITY",
                key + " · 当前输送抓放工位需要水平输送带、可抓放机械臂和动态物料。"
                + contract.get("runtime_execution_contract", {}).get("simulation_scope", ""),
                device=key,
            )
    quantity = requirements.get("count", requirements.get("pallet_count", requirements.get("material_count")))
    if quantity is not None:
        validate_order_count(quantity)
    pallet = kind in ("sort", "load", "unload", "machine", "wrap", "push", "dual_load")
    counts = numbers(text, "托盘|盘") if pallet else numbers(text, "件|个|瓶|箱|套|扇|板")
    if kind == "transfer" and not counts and re.search(r"这件|这个|该件|单件", text):
        counts = [1]
    if counts and quantity is not None:
        require(counts[0] == quantity, "CLARIFY", "订单文字与结构化数量冲突，请统一数量")
    quantity = quantity if quantity is not None else counts[0] if counts else None
    if kind in (
        "sort",
        "weld",
        "transfer",
        "storage",
        "handoff",
        "load",
        "machine",
        "unload",
        "turn",
        "empty_bin",
    ):
        require(
            quantity is not None,
            "CLARIFY",
            "请补充本次需要处理的总" + ("盘数" if pallet else "件数"),
            field="count",
        )
    if quantity is not None:
        validate_order_count(quantity)
    params = {"quantity": quantity, "unit": "盘" if pallet else "件", "requirements": requirements}
    if kind == "empty_bin" and quantity == 1 and re.search(r"(?:1|一)\s*(?:个)?(?:料)?箱", text):
        params["unit"] = "箱"
    if kind == "sort":
        destinations = {}
        per = {}
        for cat in ("A", "B"):
            match = re.search(cat + r"(?:\s*类)?[^，,。；;]{0,12}?(C[0-9]+(?:\.exit)?)", text, re.I)
            explicit = requirements.get("delivery_targets", {}).get(cat)
            if match:
                line = match[1].split(".")[0].upper() + ".exit"
                require(not explicit or explicit == line, "CLARIFY", cat + " 类目标冲突")
                explicit = line
            require(
                explicit and scene.point(explicit) is not None, "CLARIFY", cat + " 类件需要明确的输送带交付口"
            )
            destinations[cat] = explicit
            counts_cat = re.search(
                r"([0-9]+|[一二两三四五六七八九十]+)\s*件\s*(?:灰色?|棕色?)?\s*" + cat, text, re.I
            )
            count = requirements.get("items_per_pallet", {}).get(cat)
            if counts_cat:
                val = numeral(counts_cat[1])
                require(count is None or count == val, "CLARIFY", cat + " 类数量冲突")
                count = val
            if count is not None:
                per[cat] = validate_order_count(count)
        require(len(set(destinations.values())) == 2, "CLARIFY", "请为两类件分别指定不同交付口")
        empty = re.search(r"空盘[^，,。；;]{0,8}?(C\d+)(?:\.exit)?", text, re.I)
        target = requirements.get("empty_pallet_target")
        if empty:
            require(not target or target == empty[1].upper() + ".exit", "CLARIFY", "空盘去向冲突")
            target = empty[1].upper() + ".exit"
        require(
            requirements.get("sorting_stops_per_pallet", 1) == 1
            and requirements.get("deliveries_per_item", 1) == 1,
            "ORDER",
            "仅支持每盘一次停靠、每件一次交付",
        )
        params.update(destinations=destinations, items=per, empty=target)
    if kind == "transfer":
        require(quantity == 1, "ORDER", "当前独立取放单元一次接纳一件，请分批提交")
        require(
            re.search(r"放|抓|取|搬|移|转|pick|place", text, re.I), "CLARIFY", "请说明工件输送后的取放目标"
        )
    if kind == "weld":
        require(re.search(r"焊|加工|weld", text, re.I), "CLARIFY", "请说明转台加工目标")
    return {
        "task_id": raw.get("task_id", "order-" + digest(raw)[:12]),
        "scene_id": scene.sid,
        "instruction": text,
        "kind": kind,
        **params,
    }
