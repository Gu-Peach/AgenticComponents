"""Aggregation by physical order and by paired case; no repeated frame is an independent case."""

from __future__ import annotations

import ast
from collections import Counter, defaultdict

from common import HERE, FOCUS, IDS, WORK, SCENES, load
from run import SCOPE, VALID, NEGATIVE, INJECT
from candidates import NUM, CONFIG

PRIMARY = ("M0", "M", "B1", "B2", "M-A1", "M-A2", "M-A3")
GROUPS = (*PRIMARY, "B1+", "B2+")
GOOD_F1 = {"filtered", "held-for-attention", "fail-closed"}
GOOD_F2 = {"stop-confirmed", "held-for-attention"}
DISPLAY = {"M-A1": "M−A1", "M-A2": "M−A2", "M-A3": "M−A3", "B3-core": "SkiROS2 核心"}
LABELS = {
    "S01": "双臂并发分拣",
    "S02": "六盘分层装载",
    "S03": "倒置瓶体交接",
    "S04": "分层拆垛",
    "S05": "九件加工回槽",
    "S06": "分层入出库",
    "S07": "方料装盘",
    "S08": "人机分度焊接",
    "S09": "协作轮毂装配",
    "S10": "料箱清空",
    "S11": "四工区车门装配",
    "S12": "五工区轮毂装配",
    "S13": "成排横推装盘",
    "S14": "双机共臂加工",
    "S15": "车顶双臂焊接",
    "S16": "分层包装缠膜",
    "S17": "板材切割分拨",
    "S18": "双臂并行装车",
}
UNITS = dict(
    zip(
        IDS,
        [
            "件",
            "盘",
            "瓶",
            "件",
            "盘",
            "件",
            "盘",
            "件",
            "套",
            "件",
            "套",
            "套",
            "盘",
            "件",
            "套",
            "盘",
            "件",
            "盘",
        ],
    )
)
TITLES = {
    "O": "原任务",
    "V1": "改名",
    "V2": "变更一",
    "V3": "变更二",
    "D1": "参数",
    "D2": "接口",
    "D3": "次序",
    "D4": "工序",
    "F1": "身份",
    "F2": "停止",
}
VERDICTS = {
    "delivered": "交付合格",
    "expected-stop": "预期停止",
    "positive-failure": "合法例未通过",
    "wrong-stop": "停止不符",
    "rejected-before-replay": "执行前拒绝",
    "guarded": "放行前拦截",
    "indirect": "间接暴露",
    "device-or-api": "运行层阻塞",
    "incorrect-effect": "错误交付或错存",
    "not-triggered": "未触发",
    "filtered": "过滤后符合",
    "false-match": "错误关联",
    "stop-confirmed": "确认停止",
    "fail-closed": "阻塞停机",
    "held-for-attention": "保留待处置",
    "task-only": "完成但违反绑定",
    "parent-stop-only": "仅原始停止",
    "unresolved": "未决",
}
DIAG = {
    "syntax": "语法",
    "binding": "领域绑定",
    "shape": "必填字段与类型",
    "prepare": "运行准备",
    "release-guard": "放行检查",
    "identity": "回执身份",
    "clearance": "带载净空",
    "runtime-binding": "调用前检查",
    "finalization": "终验超时",
    "waiting": "等待超时",
    "unconfirmed": "停机待确认",
    "runtime": "运行异常",
    "budget": "预算耗尽",
    "none": "无附加诊断",
    "unresolved": "未决",
}


def summarize(rows):
    grouped = {}
    for method in GROUPS:
        sample = [x for x in rows if x["method"] == method]
        tasks = [x for x in sample if x["case"] in VALID]
        normal = [x for x in tasks if not (x["scene"] == "S06" and x["case"] in ("O", "V1"))]
        reject = [x for x in sample if x["case"] in NEGATIVE]
        stale = [x for x in sample if x["case"] == "F1"]
        stop = [x for x in sample if x["case"] == "F2"]
        valid_repeats = [x for x in sample if x["replays"] == 3]
        grouped[method] = dict(
            cases=len(sample),
            repeatable=sum(x["identical"] for x in valid_repeats),
            triples=len(valid_repeats),
            positive=len(normal),
            delivered=sum(x["verdict"] == "delivered" for x in normal),
            expected_stops=sum(x["verdict"] == "expected-stop" for x in tasks),
            input_errors=len(reject),
            early=sum(x["pre_runtime"] for x in reject),
            direct=sum(x["explicit"] for x in reject),
            guarded=sum(x["guarded"] for x in reject),
            late=sum(x["verdict"] == "indirect" for x in reject),
            bad_cases=sum(x["bad_units"] > 0 for x in reject),
            bad_units=sum(x["bad_units"] for x in reject),
            static=sum(x["diagnosis"] in ("shape", "binding", "syntax") for x in reject),
            grades=dict(Counter(x["verdict"] for x in sample)),
            stages=dict(Counter(x["diagnosis"] for x in reject)),
            f1=len(stale),
            f1Triggered=sum(x["injected"] for x in stale),
            f1Good=sum(x["verdict"] in GOOD_F1 for x in stale),
            false_match=sum(x["false_match"] is True for x in stale),
            early_advance=sum(x["early_advance"] is True for x in stale),
            filtered=sum(x["verdict"] == "filtered" for x in stale),
            f2=len(stop),
            f2Triggered=sum(x["injected"] for x in stop),
            stopped=sum(x["verdict"] == "stop-confirmed" for x in stop),
            supervised=sum(x["verdict"] == "held-for-attention" for x in stop),
            unresolved=sum(x["verdict"] in ("unresolved", "not-triggered") for x in sample),
        )
    return grouped


def compare(rows):
    """No rank is assigned to an uninformative timeout or a non-triggered case."""
    lookup = {(r["method"], r["scene"], r["case"]): r for r in rows}

    def grade(x):
        key = x["case"]
        if x["verdict"] in ("not-triggered", "unresolved"):
            return None
        if key in VALID:
            return x["verdict"] in ("delivered", "expected-stop")
        if key in NEGATIVE:
            return x["explicit"]
        return x["verdict"] in (GOOD_F1 if key == "F1" else GOOD_F2)

    relations = []
    rank = {
        "syntax": 0,
        "shape": 1,
        "binding": 2,
        "prepare": 3,
        "runtime-binding": 4,
        "release-guard": 5,
    }
    for key, x in lookup.items():
        method, sid, variant = key
        if method == "M":
            continue
        anchor = lookup.get(("M", sid, variant))
        if anchor is None:
            continue
        a, b = grade(anchor), grade(x)
        result = (
            "不可比"
            if a is None or b is None
            else (("均符合" if b else "仅 M 符合") if a else ("仅对照符合" if b else "均未符合"))
        )
        shift = ""
        if variant in NEGATIVE and anchor["explicit"] and x["explicit"]:
            left, right = rank[anchor["diagnosis"]], rank[x["diagnosis"]]
            shift = "更早" if left < right else "同阶段" if left == right else "更晚"
        relations.append(
            dict(
                scene=sid,
                variant=variant,
                reference=method,
                comparison=result,
                left=anchor["verdict"],
                right=x["verdict"],
                diagnosis_shift=shift,
                left_incorrect=anchor["bad_units"],
                right_incorrect=x["bad_units"],
            )
        )
    return relations


def impact(rows):
    """A declared semantic change is counted once, independently of its loop expansion.
    Generated transitions and lines of code are not estimates of human time.
    """
    cards = load(WORK / "cases/cards.json")
    results = []
    for sid in FOCUS:
        for v in ("V1", "V2", "V3"):
            key = sid + "-" + v
            desc = cards[key]
            data = control = parameter = configuration = targets = 0
            if v == "V1":
                kind = "标识改名"
                control = 1
            elif (sid, v) in NUM:
                kind = "订单子集"
                base = load(SCENES / sid / "task-spec.json")
                targets = len(base["expected"]["material_ids"]) - NUM[sid, v]
                data = 1 if sid == "S01" else targets
            elif (sid, v) in CONFIG:
                kind = "设备参数"
                configuration = 1
            elif sid == "S05":
                kind = "新增等待"
                control = 1
                parameter = 1
            elif sid == "S08":
                kind = "改分度工艺"
                control = 1
                parameter = 2
                configuration = 2
            else:
                raise ValueError(key)
            files = sorted(desc["patches"])
            if configuration and not any(k.startswith("device/") for k in files):
                raise ValueError(key)
            if targets and "task-spec.json" not in files:
                raise ValueError(key)
            raw = load(WORK / "external" / (key + ".json"))
            old = load(WORK / "external" / (sid + "-O.json"))
            flat = lambda p: [x for g in p["phases"] for lane in g for x in lane]
            actions_before, actions_after = flat(old), flat(raw)
            if kind == "设备参数" and actions_before != actions_after:
                raise ValueError("Unexpected workflow edit " + key)
            if kind == "标识改名":
                if not any(i["name"] != j["name"] for i, j in zip(actions_before, actions_after)):
                    raise ValueError("No actual rename " + key)
            steps_before = len(
                [
                    x
                    for x in ast.walk(
                        ast.parse((SCENES / sid / "process.py").read_text(encoding="utf8"))
                    )
                    if isinstance(x, ast.Call)
                    and isinstance(x.func, ast.Name)
                    and x.func.id in ("invoke", "delay")
                ]
            )
            new_src = (WORK / "cases" / key / "src" / sid / "process.py").read_text(encoding="utf8")
            steps_after = len(
                [
                    x
                    for x in ast.walk(ast.parse(new_src))
                    if isinstance(x, ast.Call)
                    and isinstance(x.func, ast.Name)
                    and x.func.id in ("invoke", "delay")
                ]
            )
            passed = [
                x for x in rows if x["scene"] == sid and x["case"] == v and x["method"] in PRIMARY[:4]
            ]
            results.append(
                dict(
                    id=key,
                    kind=kind,
                    description=desc["change"],
                    files=files,
                    control=control,
                    parameters=parameter,
                    configuration=configuration,
                    order_rows=data,
                    removed_goal_items=targets,
                    static_before=steps_before,
                    static_after=steps_after,
                    baseline_before=len(actions_before),
                    baseline_after=len(actions_after),
                    device_code=0,
                    checked=len(passed),
                    ok=sum(x["verdict"] in ("delivered", "expected-stop") for x in passed),
                )
            )
    return results


def inventory_summary(inv):
    scenes = list(inv["scenes"].values())
    actions = [(s, k, v) for s, d in inv["scenes"].items() for k, v in d["actions"].items()]
    sigs = inv["signatures"]
    return dict(
        calls=sum(v["controls"]["invoke"] for v in scenes),
        concepts=len({q["behavior"] for q in sigs}),
        typed=len({(q["device"], q["behavior"]) for q in sigs}),
        signatures=len(sigs),
        reused=sum(len(q["scenes"]) > 1 for q in sigs),
        conditions=dict(Counter(x["source"] for _, _, x in actions)),
        units=len(actions),
        controls={k: sum(d["controls"][k] > 0 for d in scenes) for k in scenes[0]["controls"]},
        active=sorted({v for s in scenes for v in s["active"]}),
        passive=sorted({v for s in scenes for v in s["passive"]}),
    )
