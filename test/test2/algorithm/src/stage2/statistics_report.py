"""实验统计。随机组按配置内的十个种子平均，再按配置或父场景等权，所有失败与缺口留在明细。"""

from collections import defaultdict, Counter
from statistics import mean, median
import csv
import json
import numpy as np

from artifact_io import save
from stage1.prepare_scene import read_json
from .assessment import NAMES, change_text
from .map_views import ROLE


def csv_table(path, columns, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    # 每场另外保留一份，单发某场结果也可以查阅其完整三维坐标。
    if path.parent.name == "tables" and path.name in ("points.csv", "observed.csv"):
        for (sid,), subset in group(rows, "scene").items():
            csv_table(path.parent.parent / sid / path.name, columns, subset)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        data = csv.writer(f)
        data.writerow([name for key, name in columns])
        for row in rows:

            def format_value(x):
                if isinstance(x, bool):
                    return int(x)
                if isinstance(x, (list, dict)):
                    return json.dumps(x, ensure_ascii=False, separators=(",", ":"))
                if isinstance(x, float):
                    return round(x, 9)
                return x

            data.writerow([format_value(row.get(key)) for key, _ in columns])


def group(rows, *fields):
    by = defaultdict(list)
    for row in rows:
        by[tuple(row[k] for k in fields)].append(row)
    return by


def average(rows, key):
    vals = [r[key] for r in rows if r[key] is not None]
    return mean(vals) if vals else None


def cell_stats(rows):
    cells = []
    for (scene, layout, method), repeats in group(rows, "scene", "layout", "method").items():
        proto = repeats[0]
        result = {
            k: proto[k]
            for k in ("scene", "layout", "change", "layout_label", "method", "label", "admissible", "scope")
        }
        result.update(
            n=len(repeats),
            passed=sum(r["accepted"] for r in repeats),
            geom_count=sum(r["geometry"] for r in repeats),
            reason=" / ".join(f"{k} ×{n}" for k, n in Counter(r["verdict"] for r in repeats).items()),
            first_issues=list(dict.fromkeys(r["reason"] for r in repeats if r["reason"])),
        )
        for key in (
            "accepted",
            "geometry",
            "goal",
            "ik",
            "sweep",
            "astar",
            "solver_s",
            "first_s",
            "replay_s",
            "common_s",
            "candidates",
            "backtracks",
        ):
            result[key] = average(repeats, key)
        for t in ("5", "30", "120"):
            result["before_" + t] = mean(r["checkpoints"][t] for r in repeats)
        cells.append(result)
    return cells


SCOPES = {
    "known": ("独立见证可行", lambda r: r["admissible"]),
    "original": ("18 个原始布局", lambda r: r["layout"] == "original"),
    "pressure": ("30 个压力配置", lambda r: r["layout"] != "original"),
    "workbench": ("实体工作台配置", lambda r: r["scope"] == "workbench"),
    "navigation": ("限宽导航配置", lambda r: r["scope"] == "navigation"),
    "all": ("全部配置", lambda r: True),
}


def summary(rows, cells=None):
    cells = cells or cell_stats(rows)
    stats = []
    for scope, (title, keep) in SCOPES.items():
        for method in NAMES:
            samples = [c for c in cells if keep(c) and c["method"] == method]
            raw = [c for c in rows if keep(c) and c["method"] == method]
            if not raw:
                continue
            by_scene = group(samples, "scene")
            item = {
                "scope": scope,
                "population": title,
                "method": method,
                "cells": len(samples),
                "scenes": len(by_scene),
                "runs": len(raw),
                "success": sum(r["accepted"] for r in raw),
                "proposed": sum(r["geometry"] for r in raw),
                "goal_succeeded": sum(r["goal"] for r in raw),
                "unverified": sum(r["goal"] and r["level"] != "E2" for r in raw),
                "false_release": sum(r["geometry"] and not r["accepted"] for r in raw),
                "missed": sum(not r["geometry"] and r["goal"] for r in raw),
                "median_s": median(r["solver_s"] for r in raw),
                "p95_s": float(np.percentile([r["solver_s"] for r in raw], 95)),
                "first_median_s": (
                    median([r["first_s"] for r in raw if r["first_s"] is not None])
                    if any(r["first_s"] is not None for r in raw)
                    else None
                ),
            }
            for key in (
                "accepted",
                "geometry",
                "goal",
                "ik",
                "sweep",
                "astar",
                "solver_s",
                "replay_s",
                "common_s",
                "before_5",
                "before_30",
                "before_120",
            ):
                item[key] = average(samples, key)
                item["scene_" + key] = mean(average(g, key) for g in by_scene.values())
            stats.append(item)
    return stats


def pairs(cells):
    """在同一个配置内做配对。各次随机试验已在配置内聚合，不把十次试验当成十个布局。"""
    result = []
    for scope, (name, keep) in SCOPES.items():
        pool = group([r for r in cells if keep(r)], "scene", "layout")
        for method in ("B0", "B1", "B2"):
            diffs = []
            for (sid, layout), rs in pool.items():
                orders = {r["method"]: r for r in rs}
                a, b = orders["Ours"], orders[method]
                diffs.append(
                    {
                        "scene": sid,
                        "layout": layout,
                        "delta": a["accepted"] - b["accepted"],
                        "reach_delta": a["geometry"] - b["geometry"],
                        "time_delta": a["solver_s"] - b["solver_s"],
                        "common": a["accepted"] == b["accepted"] == 1,
                    }
                )
            if not diffs:
                continue
            result.append(
                {
                    "scope": scope,
                    "population": name,
                    "baseline": method,
                    "n": len(diffs),
                    "win": sum(d["delta"] > 0 for d in diffs),
                    "tie": sum(d["delta"] == 0 for d in diffs),
                    "loss": sum(d["delta"] < 0 for d in diffs),
                    "both_full": sum(d["common"] for d in diffs),
                    "cell_delta": average(diffs, "delta"),
                    "geometry_delta": average(diffs, "reach_delta"),
                    "scene_delta": mean(average(g, "delta") for g in group(diffs, "scene").values()),
                    "mean_time_delta_s": average(diffs, "time_delta"),
                }
            )
    return result


def point_data(out, rows):
    records = []
    for r in rows:
        if r["layout"] != "original" or r["method"] != "Ours":
            continue
        folder = out / r["path"]
        p = read_json(folder / "points.json")
        phases = read_json(folder / "request.json")["operations"]
        order = {op["transition"]: i for i, op in enumerate(phases)}
        blocked = min((order[e["transition"]] for e in p["errors"]), default=1.0e8)
        for pt in sorted(p["points"], key=lambda m: order[m["transition"]]):
            x, y, z = pt["position_m"]
            seq = order[pt["transition"]]
            role = ROLE.get(pt["role"], pt["role"])
            state = "受阻" if seq == blocked else ("后续未执行" if seq > blocked else "方案点")
            records.append(
                {
                    "scene": r["scene"],
                    "id": pt["id"],
                    "step": pt["step"],
                    "transition": pt["transition"],
                    "device": pt["actor"],
                    "subject": pt["subject"],
                    "role": role,
                    "status": state,
                    "label": pt.get("reference", pt.get("slot", "")),
                    "slot": pt.get("slot", ""),
                    "batch": pt.get("batch", pt.get("batches", "")),
                    "source": pt.get("source", ""),
                    "target": pt.get("target", ""),
                    "x": x,
                    "y": y,
                    "z": z,
                    "origin": pt["origin"],
                    "quaternion": pt.get("orientation_xyzw"),
                    "angles": pt.get("q_rad"),
                    "ik_mm": pt["residual_m"] * 1000 if "residual_m" in pt else None,
                    "axis_m": pt.get("axis_position_m"),
                    "row": pt.get("row"),
                    "stroke": pt.get("stroke_m"),
                }
            )
    return records


def tables(out, rows, ablations):
    dest = out / "tables"
    dest.mkdir(exist_ok=True)
    cells = cell_stats(rows)
    stats = summary(rows, cells)
    paired = pairs(cells)
    points = point_data(out, rows)
    selectors = read_json(out / "selection.json")
    probes = read_json(out / "probes.json")
    results = {scope: {s["method"]: s for s in stats if s["scope"] == scope} for scope in SCOPES}
    save(out / "comparison.json", {"summary": stats, "cells": cells, "paired": paired})
    basic = [("scene", "场景"), ("layout", "配置"), ("layout_label", "变化"), ("method", "方法")]
    csv_table(
        dest / "runs.csv",
        basic
        + [
            ("seed", "种子"),
            ("geometry", "几何可行"),
            ("accepted", "首次联合通过"),
            ("goal", "工作台成功终态"),
            ("diagnostic", "仅诊断回放"),
            ("status", "回放状态"),
            ("level", "证据"),
            ("verdict", "结论"),
            ("reason", "首个失败原因"),
            ("runtime_reason", "引擎原始错误"),
            ("scope", "验证范围"),
            ("label", "独立标签"),
            ("admissible", "可行集合"),
            ("candidates", "候选数"),
            ("n_feasible", "可行候选数"),
            ("margin", "归一化余量"),
            ("variables", "确定的参数"),
            ("limit", "触及预算"),
            ("common_s", "输入处理 (s)"),
            ("solver_s", "求解 (s)"),
            ("first_s", "首个可行 (s)"),
            ("ik", "逆解初值数"),
            ("sweep", "扫掠查询"),
            ("astar", "A* 展开"),
            ("cache_hits", "缓存命中"),
            ("backtracks", "回溯数"),
            ("replay_s", "回放墙钟 (s)"),
            ("ticks", "仿真步"),
            ("actions", "提交动作"),
            ("completed", "成功动作"),
            ("slot_checks", "实际槽位匹配"),
            ("error_m", "最大停靠偏差 (m)"),
            ("agv_length_m", "已规划车程 (m)"),
            ("agv_gap_m", "车辆最小净空 (m)"),
            ("route_error_m", "路径回读偏差 (m)"),
            ("candidate_sha256", "候选 SHA-256"),
            ("path", "相对目录"),
        ],
        rows,
    )
    csv_table(
        dest / "method-summary.csv",
        [
            ("population", "集合"),
            ("method", "方法"),
            ("scenes", "场景数"),
            ("cells", "配置数"),
            ("runs", "运行数"),
            ("proposed", "几何通过次数"),
            ("success", "联合通过次数"),
            ("goal_succeeded", "工作台成功次数"),
            ("geometry", "配置等权几何通过率"),
            ("accepted", "配置等权联合通过率"),
            ("scene_accepted", "场景等权联合通过率"),
            ("before_5", "5 秒内可行率"),
            ("before_30", "30 秒内可行率"),
            ("before_120", "120 秒内可行率"),
            ("first_median_s", "首次可行中位 (s)"),
            ("median_s", "求解中位 (s)"),
            ("p95_s", "求解 P95 (s)"),
            ("ik", "平均 IK 查询"),
            ("sweep", "平均扫掠查询"),
            ("astar", "平均 A* 展开"),
            ("common_s", "平均输入处理 (s)"),
            ("replay_s", "平均工作台验证 (s)"),
            ("false_release", "有几何解但联合未过"),
            ("missed", "几何拒绝但诊断到终态"),
        ],
        stats,
    )
    csv_table(
        dest / "configurations.csv",
        basic
        + [
            ("n", "种子展开次数"),
            ("geom_count", "几何可行次数"),
            ("passed", "联合通过次数"),
            ("geometry", "几何通过率"),
            ("accepted", "联合通过率"),
            ("reason", "结果分布"),
            ("label", "独立标签"),
            ("admissible", "已知可行集合"),
            ("scope", "范围"),
            ("first_issues", "各次首次失败"),
            ("solver_s", "平均求解 (s)"),
            ("ik", "平均 IK 查询"),
            ("sweep", "平均扫掠查询"),
            ("astar", "平均 A* 展开"),
        ],
        cells,
    )
    csv_table(
        dest / "paired.csv",
        [
            ("population", "集合"),
            ("baseline", "与 Ours 比较的基线"),
            ("n", "配对配置数"),
            ("win", "Ours 较高"),
            ("tie", "相同"),
            ("loss", "Ours 较低"),
            ("both_full", "双方全部通过"),
            ("cell_delta", "配置等权联合通过率差"),
            ("scene_delta", "场景等权联合通过率差"),
            ("geometry_delta", "几何通过率差"),
            ("mean_time_delta_s", "求解均时差 (s)"),
        ],
        paired,
    )
    csv_table(
        dest / "points.csv",
        [
            ("scene", "场景"),
            ("id", "记录编号"),
            ("step", "工步"),
            ("transition", "转移"),
            ("device", "设备"),
            ("subject", "载荷"),
            ("role", "用途"),
            ("status", "计划位置"),
            ("label", "接口"),
            ("slot", "槽位"),
            ("batch", "批次"),
            ("x", "X (m)"),
            ("y", "Y (m)"),
            ("z", "Z (m)"),
            ("source", "来源"),
            ("target", "目标"),
            ("origin", "计算依据"),
            ("quaternion", "四元数 xyzw"),
            ("angles", "关节角 (rad)"),
            ("ik_mm", "末端残差 (mm)"),
            ("axis_m", "轴位置 (m)"),
            ("row", "排"),
            ("stroke", "推板行程 (m)"),
        ],
        points,
    )
    csv_table(
        dest / "selection.csv",
        [
            ("scene", "场景"),
            ("layout", "配置"),
            ("same", "同一候选"),
            ("first_ordinal", "首解序号"),
            ("max_ordinal", "最大余量序号"),
            ("first_margin", "首解余量"),
            ("max_margin", "选解余量"),
            ("first_pass", "首解联合通过"),
            ("max_pass", "选解联合通过"),
            ("reason", "首解未通过原因"),
        ],
        selectors,
    )
    csv_table(
        dest / "fixed-offsets.csv",
        [
            ("method", "方法"),
            ("seed", "种子"),
            ("selector", "选解"),
            ("offset_m", "轴向偏移 (m)"),
            ("nominal", "名义通过"),
            ("passed", "扰动通过"),
            ("reason", "原因"),
            ("source", "冻结候选"),
            ("path", "证据目录"),
        ],
        probes,
    )
    group_rows = []
    for item in ablations:
        entry = {"scene": item["scene"], "layout": item["layout"], "change": change_text(item["change"])}
        for k in ("arm", "carrier", "axes"):
            if k in item:
                entry.update({k + "_" + column: value for column, value in item[k].items()})
        entry["selected"] = item["selected"]
        group_rows.append(entry)
    csv_table(
        dest / "modules.csv",
        [
            ("scene", "场景"),
            ("layout", "配置"),
            ("change", "变化"),
            ("arm_position", "工具位置"),
            ("arm_axis_aligned", "位置与工具轴"),
            ("arm_swept", "工具与关节扫掠"),
            ("arm_tcp_worst_mm", "最差末端残差 (mm)"),
            ("arm_representative", "每臂一个代表抓取"),
            ("arm_workspace_only", "优先工作空间排名"),
            ("arm_default_full", "默认值逐槽检查"),
            ("carrier_assignable", "分配成立"),
            ("carrier_supported", "槽位支承"),
            ("axes_limits", "轴行程和接驳"),
            ("axes_swept", "带载扫掠"),
            ("axes_loaded_gap_m", "门架净空 (m)"),
            ("axes_min_stroke_margin_m", "推程余量 (m)"),
            ("selected", "整体几何"),
        ],
        group_rows,
    )
    nav = []
    for item in ablations:
        if "agv" in item:
            for x in item["agv"]["runs"]:
                nav.append(
                    {
                        "scene": item["scene"],
                        "layout": item["layout"],
                        "width": (item["change"] or {}).get("value"),
                        "continuous_empty": item["agv"]["continuous"]["empty"],
                        "continuous_loaded": item["agv"]["continuous"]["loaded"],
                        **{k: v for k, v in x.items() if k != "paths"},
                    }
                )
    csv_table(
        dest / "navigation.csv",
        [
            ("scene", "场景"),
            ("layout", "配置"),
            ("width", "开口净宽 (m)"),
            ("grid_m", "网格 (m)"),
            ("empty_only", "两程均按空车规划"),
            ("ok", "按真实半径复核通过"),
            ("empty_ok", "空车通过"),
            ("loaded_ok", "带载通过"),
            ("unplanned", "未规划路段数"),
            ("radius_violations", "半径复核失败路段数"),
            ("continuous_empty", "空车连续域"),
            ("continuous_loaded", "带载连续域"),
            ("length_m", "完整车程 (m)"),
            ("min_gap_m", "最小净空 (m)"),
            ("expansions", "A* 展开"),
            ("time_s", "规划 (s)"),
        ],
        nav,
    )
    return results, cells, points, nav
