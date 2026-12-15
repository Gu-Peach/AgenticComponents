"""Negative controls on copies of the measured traces. These are evaluator tests, not new physical tasks."""

from __future__ import annotations

import copy
import json
from typing import Callable

from common import WORK, IDS, write
from evaluate import evaluate, read_trial


def inject(d, kind):
    w = d["world"]
    s = d["scene"]
    logs = w.get("records", [])

    def remove_event(name):
        row = next(x for x in w["receipts"] if x["kind"] == name)
        w["receipts"].remove(row)
        return "删除一条 " + name + " 回执"

    if kind == "category_deliveries":
        next(iter(w["deliveries"].values()))["handler"] = "wrong"
        return "改写一件的搬运者"
    if kind == "all_pallets_empty_and_exited":
        return remove_event("carrier_departed")
    if kind == "all_bins_emptied":
        return remove_event("bin_emptied")
    if kind == "tools_empty":
        if s == "S06":
            w["mounts"]["L1"]["held"] = "M01"
        elif w.get("robotClear"):
            w["robotClear"][next(iter(w["robotClear"]))] = False
        elif d.get("toolState"):
            next(iter(d["toolState"].values()))["holding"] = True
        else:
            raise ValueError("Missing held tool signal " + s)
        return "终态夹具或承载台仍持件"
    if kind in ("drives_stopped", "all_drives_stopped"):
        d["drivers"][0][1] = False
        return "撤回第一台驱动的停止确认"
    if kind == "no_active_requests":
        row = next(
            a
            for _, k, a in d["events"]
            if k == "physical" and any(z["status"] == "succeeded" for z in a)
        )
        row.remove(next(z for z in row if z["status"] == "succeeded"))
        return "删除一个成功回执"
    if kind == "no_pending_jobs":
        first = next(q for _, k, q in d["events"] if k == "submit")
        d["events"].append([d["ticks"], "submit", {**first, "requestId": "pending-test"}])
        return "在末帧加入未处理的请求"
    if kind == "operations_released":
        d["resources"]["occupied"] = "held"
        return "保留一项未释放的租约"
    if kind == "all_pallets_loaded_and_departed":
        return remove_event("carrier_departed")
    if kind == "all_delivered_once":
        items = w["receipts"] if s == "S06" else w["delivered"]
        items.append(copy.deepcopy(items[0]))
        return "重复第一件交付"
    if kind == "processed_and_returned":
        w["machining"]["operations"].pop()
        return "去掉末件加工记录"
    if kind == "stored_before_retrieved":
        w["inventory"]["events"][0]["slot"] = "STORE.slot4"
        return "改第一件入库格位"
    if kind == "required_operations":
        w["operations"].pop()
        return "删除一条焊接凭证"
    if kind == "ordered_assembly":
        logs[0], logs[1] = logs[1], logs[0]
        return "交换两条安装证据的先后次序"
    if kind == "tool_cycle":
        w["operations"][0]["interface"] = "unknown"
        return "修改加固接口"
    if kind == "assembly_delivered":
        logs[-1]["target"] = "unknown"
        return "投递终点错误"
    if kind in ("concurrent_infeed", "parallel_infeeds"):
        w["overlapTicks"] = 0
        return "取消进料重叠证据"
    if kind == "complete_assemblies":
        next(x for x in logs if x["behavior"] == "release_material")["members"].pop()
        return "从首套交付记录去掉一个零件"
    if kind == "overlapping_stations":
        w["overlap"] = {}
        return "清除并发区间"
    if kind == "fixtures_empty_and_drives_stopped":
        w["occupancy"][0] = "in-use"
        return "终态工装仍被占用"
    if kind == "loaded_rows_departed":
        next(q for q in logs if q.get("simultaneousPushTicks", 0) > 0)["members"].pop()
        return "首排少一个推送件"
    if kind == "alternating_machine_deliveries":
        next(q for q in logs if q.get("source") == "C1.pick")["target"] = "MC1.chuck"
        return "第一次装机改为第一台"
    if kind == "overlapping_machine_cycles":
        for i, a in enumerate(x for x in logs if x["behavior"] == "machine_material"):
            a["started"] = a["tick"] - 1
        return "缩短加工区间使其不重叠"
    if kind == "finished_unloads_first":
        first = next(q["tick"] for q in logs if q["behavior"] == "machine_material")
        next(q for q in logs if q.get("source") == "C1.pick" and q["material"] == "M03")["started"] = (
            first + 1
        )
        return "有待卸成品时提前接入毛坯"
    if kind == "welded_assembly_delivered":
        logs[-1]["members"].pop()
        return "交付记录缺车顶"
    if kind == "concurrent_processing":
        jobs = [x for x in logs if x["behavior"] == "process_material"]
        jobs[0]["dwellEnd"] = jobs[1]["dwellStart"] - 1
        return "缩短第一个加工驻留区间"
    if kind == "arms_home_at_departure":
        for x in d["armSamples"][1:]:
            x["arms"]["R1"]["q"][0] += 0.5
        return "发车时一轴偏离初始位置"
    if kind == "wrapped_pallets_delivered":
        w0 = d["arrivals"][0]
        w0["film"]["active"] = False
        return "首盘到达时缺少包装膜"
    if kind == "three_contours_per_sheet":
        w["contours"][0]["points"].pop()
        return "破坏切割轮廓闭合"
    if kind == "sorted_groups_delivered":
        w["handoffs"][0]["members"].pop()
        return "去掉一件料组交接成员"
    if kind == "skeletons_removed":
        w["scrap"].pop()
        return "少一件骨架移除"
    if kind == "loaded_pallets_parked":
        w["parked"].pop()
        return "少一盘停靠"
    if kind == "alternating_parallel_picks":
        w["captures"][0]["robot"] = w["captures"][1]["robot"]
        return "连续两件由同臂抓取"
    raise KeyError(kind)


def run(inputs):
    result = []
    for scene, (d, goal) in inputs.items():
        positive = evaluate(d)["assessment"]
        if not positive["complete"]:
            raise RuntimeError("Invalid matched positive " + scene)
        for item in goal["all"]:
            changed = copy.deepcopy(d)
            kind = item["kind"]
            description = inject(changed, kind)
            negative = evaluate(changed)["assessment"]
            result.append(
                dict(
                    scene=scene,
                    variant=d["variant"],
                    goal=kind,
                    change=description,
                    passed=not negative["complete"],
                    failed_checks=[k for k, y in negative["checks"].items() if not y],
                    failed_units=[k for k, y in negative["units"].items() if not y["ok"]],
                )
            )
    return result


if __name__ == "__main__":
    from evaluate import reference
    from common import FOCUS

    files = {}
    for sid in IDS:
        v = "V3" if sid == "S06" else "O"
        choices = (
            (
                ["confirmed", "main", "gateprobe", "bridge1"]
                if sid != "S06"
                else ["confirmed", "main", "orderprobe"]
            )
            if sid in FOCUS
            else ["all18"]
        )
        candidates = [WORK / "runs" / g / f"{sid}-{v}.M0.1.json.gz" for g in choices]
        if sid in FOCUS and sid != "S06":
            candidates.append(WORK / "runs/gateprobe" / f"{sid}-O.M.1.json.gz")
        f = next(k for k in candidates if k.is_file())
        files[sid] = read_trial(f), reference(sid, v)[0]
    result = run(files)
    write(WORK / "micro/ledger-challenges.json", result)
    print("Independent acceptance checks", len(result), "detected", sum(x["passed"] for x in result))
    print([x for x in result if not x["passed"]])
