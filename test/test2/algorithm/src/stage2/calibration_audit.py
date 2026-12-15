"""校准效果仅用于诊断。按每版原布局提交的物料中心与完成帧重新计算，不用于搜索或选择种子。"""

from collections import defaultdict
from statistics import median
from stage1.prepare_scene import read_json
from artifact_io import save
from .assessment import measured_landings
from .statistics_report import csv_table


def compare(versions, filename):
    """只列实际变更的原始布局。按版本比较同一执行动作的计划与实测，保留前后原因。"""
    data = []
    for before, after, caption in versions:
        batches = defaultdict(list)
        jobs = read_json(after / "protocol.json")["jobs"]
        for job in jobs:
            if job["layout"] != "original" or job["method"] != "Ours":
                continue
            src = job["path"]
            f = before / src
            g = after / src
            if read_json(f / "request.json") == read_json(g / "request.json"):
                continue
            for variable, target in [("before", f), ("after", g)]:
                replay = read_json(target / "replay.json")
                if not replay["goal_succeeded"]:
                    continue
                observed = measured_landings(
                    target,
                    read_json(target / "request.json"),
                    read_json(target / "actions.json"),
                    read_json(target / "receipts.json")["samples"],
                    read_json(target / "observations.json"),
                )
                for x in observed:
                    batches[(job["scene"], x["material"], x["reference"])].append((variable, x))
        for (sid, instance, ref), pair in batches.items():
            if len(pair) != 2:
                continue
            pairs = dict(pair)
            a, b = pairs["before"], pairs["after"]
            data.append(
                {
                    "version": caption,
                    "scene": sid,
                    "instance": instance,
                    "reference": ref,
                    "prev_error_mm": a["error_m"] * 1000,
                    "error_mm": b["error_m"] * 1000,
                    "old_target": a["target_m"],
                    "new_target": b["target_m"],
                    "old_observed": a["measured_m"],
                    "new_observed": b["measured_m"],
                }
            )
    groups = defaultdict(list)
    for event in data:
        groups[event["scene"]].append(event)
    stats = []
    for sid, rows in sorted(groups.items()):
        stats.append(
            {
                "scene": sid,
                "name": rows[0]["version"],
                "n": len(rows),
                "before_max_mm": max(t["prev_error_mm"] for t in rows),
                "after_max_mm": max(t["error_mm"] for t in rows),
                "before_median_mm": median(t["prev_error_mm"] for t in rows),
                "after_median_mm": median(t["error_mm"] for t in rows),
            }
        )
    csv_table(
        filename / "tables/calibration.csv",
        [
            ("version", "修订"),
            ("scene", "场景"),
            ("instance", "工件实例"),
            ("reference", "工作台点位"),
            ("prev_error_mm", "修订前偏差 (mm)"),
            ("error_mm", "修订后偏差 (mm)"),
            ("old_target", "原目标世界坐标 (m)"),
            ("new_target", "新目标世界坐标 (m)"),
            ("old_observed", "原实测世界坐标 (m)"),
            ("new_observed", "新实测世界坐标 (m)"),
        ],
        data,
    )
    save(filename / "calibration.json", stats)
    return stats
