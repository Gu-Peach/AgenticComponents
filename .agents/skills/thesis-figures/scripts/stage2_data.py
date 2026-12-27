"""从第二阶段运行明细复算论文统计量，与原报告逐项核对。"""

import csv
import hashlib
import io
import json
import math
from collections import defaultdict
from statistics import mean, median, quantiles

METHODS = ("B0", "B1", "B2", "Ours")
SCOPES = {"original": "原始布局", "known": "独立见证可行", "all": "全部配置"}
TIMES = (5, 30, 120)
FILES = ("protocol.json", "runs.json", "comparison.json", "tables/search-costs.csv")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_rows(runs, protocol):
    def key(row):
        return row["scene"], row["layout"], row["method"], row["seed"]

    jobs = {key(job): job["path"] for job in protocol["jobs"]}
    count = protocol["plan"]["expected_counts"]["main_runs_with_seeds"]
    require(len(runs) == len(jobs) == len(protocol["jobs"]) == count
            and {key(r): r["path"] for r in runs} == jobs,
            "runs.json 与 protocol.json 任务、种子或路径不一致，检查缺行及重复")
    for r in runs:
        path = r["path"]
        require(r["method"] in METHODS and isinstance(r["variables"], dict), f"{path} 方法或变量异常")
        for field in ("accepted", "geometry", "admissible", "diagnostic", "goal"):
            require(type(r[field]) is bool, f"{path} {field} 不是布尔值")
        require(r["accepted"] == (r["geometry"] and r["level"] == "E2" and r["goal"])
                and r["diagnostic"] != r["geometry"], f"{path} 联合判定与几何或执行证据不符")
        require(r["admissible"] == (r["scope"] != "navigation" and r["label"] == "feasible"),
                f"{path} 独立见证标签不符")
        for field in ("solver_s", "ik", "sweep", "first_s"):
            value = r[field]
            if field == "first_s" and value is None:
                continue
            require(type(value) in (float, int) and math.isfinite(value) and value >= 0,
                    f"{path} {field} 无效")
        for seconds in TIMES:
            expected = r["first_s"] is not None and r["first_s"] <= seconds
            require(r["checkpoints"][str(seconds)] is expected, f"{path} {seconds} s 几何可行记录不符")


def compare(rows, method, values, source):
    require(len(rows) == 1, f"{source} {method} 汇总行缺失或重复")
    for key, value in values.items():
        field = rows[0][key]
        # statistics_report.csv_table 将浮点数保留到小数点后 9 位。
        require(not isinstance(field, bool) and math.isclose(float(field), value, abs_tol=1e-9, rel_tol=0),
                f"{source} {method} 的 {key} 与 runs.json 复算不符")


def costs(runs, report):
    """efficiency.cost_report 的 search 层，保留每次搜索，含未找到几何解的运行。"""
    result = {}
    for method in METHODS:
        group = [r for r in runs if r["method"] == method and r["variables"]]
        require(group, f"{method} 缺少含自由变量的配置")
        times = [r["solver_s"] for r in group]
        stats = {
            "配置数": len({(r["scene"], r["layout"]) for r in group}),
            "运行次数": len(group),
            "总求解中位 (s)": median(times),
            "总求解 P95 (s)": quantiles(times, n=100, method="inclusive")[94] if len(times) > 1 else times[0],
            "平均逆解初值数": mean(r["ik"] for r in group),
            "平均扫掠对": mean(r["sweep"] for r in group),
        }
        for seconds in TIMES:
            stats[f"{seconds} 秒内几何可行率"] = mean(r["checkpoints"][str(seconds)] for r in group)
        compare([r for r in report if r["是否有自由变量"] == "search" and r["方法"] == method],
                method, stats, "search-costs.csv/search")
        result[method] = stats
    return result


def first_pass(runs, summary):
    """先在同一配置内平均种子，再按配置或父场景等权，保留失败。"""
    result = {}
    for scope in SCOPES:
        result[scope] = {}
        for method in METHODS:
            pool = [r for r in runs if r["method"] == method
                    and (scope != "original" or r["layout"] == "original")
                    and (scope != "known" or r["admissible"])]
            require(pool, f"{method} 缺少 {scope} 组数据")
            cells = defaultdict(list)
            for r in pool:
                cells[r["scene"], r["layout"]].append(r["accepted"])
            scenes = defaultdict(list)
            for (scene, layout), passes in cells.items():
                scenes[scene].append(mean(passes))
            stats = {
                "cells": len(cells), "scenes": len(scenes), "runs": len(pool),
                "success": sum(r["accepted"] for r in pool),
                "accepted": mean(map(mean, cells.values())),
                "scene_accepted": mean(map(mean, scenes.values())),
            }
            compare([r for r in summary if r["scope"] == scope and r["method"] == method],
                    method, stats, "comparison.json/" + scope)
            result[scope][method] = stats
    return result


def read_archive(folder):
    files = {name: (folder / name).read_bytes() for name in FILES}
    protocol, runs, comparison = (json.loads(files[f]) for f in FILES[:3])
    report = list(csv.DictReader(io.StringIO(files[FILES[3]].decode("utf-8-sig"))))
    verify_rows(runs, protocol)
    return {
        "archive": folder.name,
        "sha256": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()},
        "stage1": protocol["plan"]["stage1"]["run"],
        "runs": len(runs),
        "search": costs(runs, report),
        "first_pass": first_pass(runs, comparison["summary"]),
    }
