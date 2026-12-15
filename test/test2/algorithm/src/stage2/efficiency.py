"""按真实查询计数和可行解时间绘制分布，区分固定问题与需要搜索停靠位的问题。"""

from statistics import median
from math import log1p

import numpy as np
from PIL import Image
from .charts import pen
from .map_views import BLUE, GREEN, LIGHT, INK, SUB
from .assessment import NAMES
from .statistics_report import csv_table, group


def cost_report(out, records):
    # 只按输入是否含连续自由度分层，不按实验结果挑选样本。
    strata = {
        "all": records,
        "search": [r for r in records if r["variables"]],
        "fixed": [r for r in records if not r["variables"]],
    }
    stats = []
    for code, pool in strata.items():
        for method in NAMES:
            runs = [r for r in pool if r["method"] == method]
            if not runs:
                continue
            groups = group(runs, "scene", "layout")
            count = len(runs)
            solved = [r for r in runs if r["first_s"] is not None]
            all_times = [r["solver_s"] for r in runs]
            # 同一方法每个配置的种子数完全相同，每个配置的权重相等。
            fields = {
                "method": method,
                "subset": code,
                "configs": len(groups),
                "n": count,
                "ok": len(solved),
                "median_s": median(all_times),
                "p95_s": float(np.percentile(all_times, 95)),
                "first_s": median(x["first_s"] for x in solved) if solved else None,
                "ik_mean": sum(x["ik"] for x in runs) / count,
                "sweep_mean": sum(x["sweep"] for x in runs) / count,
                "expansion_mean": sum(x["astar"] for x in runs) / count,
                "bounded": sum(bool(x["limit"]) for x in runs),
                "cache": sum(x["cache_hits"] for x in runs) / count,
            }
            fields.update(
                {f"t{sec}": sum(r["checkpoints"][str(sec)] for r in runs) / count for sec in [5, 30, 120]}
            )
            stats.append(fields)
    csv_table(
        out / "tables/search-costs.csv",
        [
            ("subset", "是否有自由变量"),
            ("method", "方法"),
            ("configs", "配置数"),
            ("n", "运行次数"),
            ("ok", "找到几何解"),
            ("bounded", "触及预算次数"),
            ("first_s", "首次可行中位 (s)"),
            ("median_s", "总求解中位 (s)"),
            ("p95_s", "总求解 P95 (s)"),
            ("ik_mean", "平均逆解初值数"),
            ("sweep_mean", "平均扫掠对"),
            ("expansion_mean", "平均 A* 展开"),
            ("cache", "平均缓存命中"),
            ("t5", "5 秒内几何可行率"),
            ("t30", "30 秒内几何可行率"),
            ("t120", "120 秒内几何可行率"),
        ],
        stats,
    )
    focus = [s for s in stats if s["subset"] == "search"]
    if not focus:
        return
    count = focus[0]["configs"]
    img = Image.new("RGB", (1790, 884), "white")
    d, txt = pen(img)
    txt(45, 57, "可调停位与交接位的求解代价", 37, INK, True)
    txt(
        45,
        113,
        f"只统计含自由变量的 {count} 个配置。时间为单次搜索墙钟时间，回放单独计时。百分比表示达到相应时限前已找到几何解的比例。",
        21,
        SUB,
    )
    x1, x2 = 348, 988
    y0 = 250

    def xmap(v):
        return x1 + (x2 - x1) * log1p(max(0, v)) / log1p(120)

    txt(50, 195, "方法", 23, INK, True)
    txt(x1, 195, "求解时间 (s)   对数刻度 log(1 + t)", 20, SUB)
    for j, l in enumerate(["5 s", "30 s", "120 s", "平均 IK", "平均扫掠"]):
        txt(1108 + j * 140, 195, l, 19, SUB, True, "mm")
    for v in [0, 1, 5, 15, 30, 60, 120]:
        x = xmap(v)
        d.line([x, 236, x, 685], fill=LIGHT, width=2)
        txt(x, 714, str(v), 18, SUB, False, "mm")
    for i, m in enumerate(focus):
        y = y0 + i * 113 + 40
        txt(50, y, m["method"], 25, BLUE, True)
        txt(155, y, NAMES[m["method"]], 21, INK)
        x = xmap(m["median_s"])
        right = xmap(m["p95_s"])
        d.line([x1, y, right, y], fill="#B9D3E4", width=7)
        d.line([right, y - 9, right, y + 10], fill=BLUE, width=3)
        d.ellipse((x - 8, y - 8, x + 8, y + 8), fill=GREEN, outline="white", width=2)
        txt(x, y - 24, f'{m["median_s"]:.2f}', 18, GREEN, True, "mm")
        txt(right, y + 26, f'{m["p95_s"]:.2f}', 18, BLUE, False, "mm")
        for j, sec in enumerate([5, 30, 120]):
            txt(1108 + j * 140, y, f'{m["t"+str(sec)]:.1%}', 21, INK, False, "mm")
        for j, c in enumerate(["ik_mean", "sweep_mean"]):
            txt(1528 + j * 140, y, f"{m[c]:,.0f}", 21, INK, False, "mm")
    d.line([45, 757, 1745, 757], fill=LIGHT, width=2)
    txt(
        45,
        802,
        "绿点为中位数，蓝色端线为第 95 百分位。逆解按每个目标及初值计数。扫掠按运动段与被检对象对计数。",
        20,
        SUB,
    )
    txt(45, 842, "四组共用几何后端和单次预算。并行运行可能影响墙钟时间，建议结合查询数比较。", 20, SUB)
    img.save(out / "charts/search-costs.png")
    return stats
