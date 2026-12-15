"""将正式核验归档生成可离线查看的总览、场景页、图表及逐点坐标表。"""

from collections import defaultdict
from html import escape
from pathlib import Path
import json
from shutil import copyfile

from artifact_io import save
from dataset_versions import frozen_dataset
from stage1.prepare_scene import read_json
from .ablations import diagnostics
from .assessment import LABELS, NAMES, brief_error
from .charts import charts, ratio
from .efficiency import cost_report
from .map_views import ROLE, GROUP, COLORS, DIR, scene_maps, project, group, title_of, placed_map, key_points
from .statistics_report import tables, csv_table

SOURCE_DIR = Path(__file__).resolve().parent
SCENES = [f"S{i:02}" for i in range(1, 19)]


def e(value):
    return escape(str(value), quote=True)


def pct(value):
    return ratio(value) if value is not None else "—"


def badge(text, kind="info"):
    return f'<span class="badge {kind}">{e(text)}</span>'


def verdict(row):
    return badge(
        row["verdict"], "ok" if row["accepted"] else "bad" if row["verdict"] != "执行待核" else "mid"
    )


def tabs(values, chosen=None):
    return "".join(
        f'<option value="{e(k)}"' + (" selected" if k == chosen else "") + f">{e(label)}</option>"
        for k, label in values
    )


def links(items):
    return " ".join(f'<a href="{e(path)}">{e(label)}</a>' for path, label in items)


def head(title, sub, tag, nav, here=None):
    root = "../" if here else ""
    jump = tabs([("", "跳至场景")] + [(root + s + "/index.html", s + "  " + title_of(s)) for s in SCENES])
    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)}</title>
<link rel="stylesheet" href="{root}assets/atlas.css"></head><body>
<header class="mast"><div class="inner">
<div class="row between"><span class="eyebrow">TEST 02　 /　 STAGE 2　 /　 {e(tag)}</span>
{links([(root+'index.html','返回总览')]) if here else '<a href="summary.md">实验说明</a>'}</div>
<h1>{e(title)}</h1><p>{e(sub)}</p></div></header>
<nav class="nav"><div class="inner">{links(nav)}<select id="jump" aria-label="跳至场景">{jump}</select></div></nav><main>"""


def finish(payload=None, here=False):
    content = json.dumps(payload or {}, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace(
        "<", "\\u003c"
    )
    return f"""</main><script id="metadata" type="application/json">{content}</script>
<script src="{'../' if here else ''}assets/atlas.js"></script></body></html>"""


def kpis(items):
    return (
        '<div class="kpis">'
        + "".join(
            f"<div><span>{e(k)}</span><strong>{e(v)}</strong><span>{e(note)}</span></div>"
            for k, v, note in items
        )
        + "</div>"
    )


def table(titles, rows, css=""):
    return (
        f'<div class="scroll {css}"><table><thead><tr>'
        + "".join("<th>" + e(k) + "</th>" for k in titles)
        + "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table></div>"
    )


def tr(cols, kind="", attrs=None, wrap=()):
    data = " ".join(f'data-{e(k)}="{e(v)}"' for k, v in (attrs or {}).items())
    tags = "".join(
        ('<td class="long">' if i in wrap else "<td>") + str(v) + "</td>" for i, v in enumerate(cols)
    )
    return f'<tr class="{kind}" {data}>{tags}</tr>'


def filterbar(name, options):
    fields = "".join(
        f'<select data-filter="{e(k)}" aria-label="{e(a[0][1])}">{tabs(a)}</select>' for k, a in options
    )
    return f"""<div class="buttonrow filters actionbar" id="{name}">{fields}
<input placeholder="搜索编号、原因或名称" aria-label="搜索"><button>重置</button><output class="quiet"></output></div>"""


def matrix_table(cells, local=None):
    by = defaultdict(dict)
    for item in cells:
        if local and item["scene"] != local:
            continue
        by[(item["scene"], item["layout"])][item["method"]] = item
    rows = []
    for (sid, label), methods in by.items():
        o = methods["Ours"]
        path = "" if local else sid + "/"
        cols = [
            e(sid) if local else '<a href="' + sid + '/index.html">' + sid + "</a>",
            e(o["layout_label"]),
            e(LABELS[o["label"]] if o["scope"] == "workbench" else "仅导航"),
        ]
        for name in NAMES:
            c = methods[name]
            text = f'{pct(c["geometry"])} / {pct(c["accepted"])}'
            cols.append(badge(text, "ok" if c["accepted"] == 1 else "bad" if c["accepted"] == 0 else "mid"))
        reason = o["first_issues"][0] if o["first_issues"] else "已核验"
        cols.append(e(reason[:150]))
        cols.append(
            links(
                [(path + label + "/Ours/points.json", "点表"), (path + label + "/Ours/replay.json", "回放")]
            )
        )
        rows.append(
            tr(
                cols,
                "matrix" if not local else "",
                {"scene": sid, "scope": o["scope"], "result": "yes" if o["passed"] else "no"},
                wrap=(7,),
            )
        )
    return table(["场景", "配置", "独立标签", "B0", "B1", "B2", "Ours", "Ours 首个未通过原因", "证据"], rows)


def experiment_table(rows):
    options = [
        ("method", [("", "全部方法")] + [(k, k) for k in NAMES]),
        ("result", [("", "全部结果"), ("yes", "已通过"), ("no", "未通过")]),
    ]
    tags = []
    for r in rows:
        base = r["path"].split("/", 1)[1] + "/"
        link = links(
            [
                (base + k, n)
                for k, n in [
                    ("points.json", "点表"),
                    ("trajectory.json", "运动"),
                    ("run.json", "预算"),
                    ("search.json", "搜索流"),
                    ("request.json", "注入"),
                    ("actions.json", "动作"),
                    ("audit.json", "核验"),
                    ("replay.json", "终态"),
                ]
            ]
        )
        name = r["method"] + (f" / {r['seed']}" if r["seed"] is not None else "")
        tags.append(
            tr(
                [
                    e(r["layout_label"]),
                    e(name),
                    verdict(r),
                    r["level"],
                    f'{r["n_feasible"]} / {r["candidates"]}',
                    f'{r["solver_s"]:.3f}',
                    f'{r["ticks"]:,}',
                    e(r["reason"][:130]) or "—",
                    link,
                ],
                "experiments",
                {"method": r["method"], "result": "yes" if r["accepted"] else "no"},
                wrap=(7, 8),
            )
        )
    return filterbar("experiments", options) + table(
        ["配置", "方法和种子", "判定", "证据", "可行 / 已测", "求解 (s)", "仿真步", "首个失败原因", "文件"],
        tags,
    )


def interactive(out, sid, c):
    """将点表、两种投影完全内嵌，浏览器打开本地文件也能搜索、切换高度和旋转视角。"""
    projection = read_json(out / sid / "views/projection.json")
    block = next((x for x in c["errors"] if x.get("point")), None)
    # 只关联可一一追溯的同基准实测，不用接近位或夹爪中心替代物料中心。
    audit = out / sid / "original/Ours/audit.json"
    observed = defaultdict(list)
    if audit.exists():
        evidence = read_json(audit)["evidence"]
        for sample in evidence.get("measured_landings", []):
            observed[sample["id"]].append((sample["measured_m"], sample["error_m"]))
        for sample in evidence.get("control_positions", []):
            for pin in c["points"]:
                if pin["role"] in ("stop", "handoff") and pin["position_m"] == sample["intended_m"]:
                    observed[pin["id"]].append((sample["position_m"], sample["error_m"]))
    ranking = {
        op["transition"]: i
        for i, op in enumerate(read_json(out / sid / "original/Ours/request.json")["operations"])
    }

    # 同一放料接口被多次使用时，在图上汇总同一位置的所有实物，逐件值仍可查原回执。
    def anchor_key(p):
        return (p["actor"], p["role"], p.get("reference"), tuple(round(v, 5) for v in p["position_m"]))

    by_position = defaultdict(list)
    for p in c["points"]:
        by_position[anchor_key(p)].extend(observed[p["id"]])
    info = []
    for p in c["points"]:
        key = group(p)
        if block and p["id"] == block["point"]:
            key = "blocked"
        parts = []
        for k, desc in (
            ("source", "来自"),
            ("target", "目标"),
            ("carrier", "载具"),
            ("layer", "层"),
            ("row", "排"),
            ("batch", "批次"),
        ):
            if k in p:
                parts.append(f"{desc} {p[k]}")
        if "residual_m" in p:
            parts.append(f'逆解残差 {p["residual_m"]*1000:.3f} mm')
        if "stroke_m" in p:
            parts.append(f'行程 {p["stroke_m"]:.4f} m')
        if p.get("angle_deg") is not None:
            parts.append(f'分度 {p["angle_deg"]:g}°')
        if "orientation_xyzw" in p:
            parts.append("四元数 xyzw (" + ", ".join(f"{x:.4f}" for x in p["orientation_xyzw"]) + ")")
        if block and p["id"] == block["point"]:
            parts.insert(0, brief_error(block))
        if block and ranking[p["transition"]] > ranking[block["transition"]]:
            parts.insert(0, "受阻后的计划目标，未执行")
        samples = by_position[anchor_key(p)]
        if samples:
            pos, error = max(samples, key=lambda x: x[1])
            parts.insert(
                0,
                f"同位置实测 {len(samples)} 次，最大偏差 {error*1000:.3f} mm，对应实测 ("
                + ", ".join(f"{v:.5f}" for v in pos)
                + ") m",
            )
        parts.append(p["subject"])
        info.append(
            {
                "id": p["id"],
                "actor": p["actor"],
                "step": p["step"],
                "transition": p["transition"],
                "subject": p["subject"],
                "group": key,
                "role": ROLE.get(p["role"], p["role"]),
                "ref": p.get("reference", ""),
                "slot": p.get("slot", ""),
                "info": "　".join(parts),
                "pos": p["position_m"],
                **{k: project(p["position_m"], projection[k]).round(3).tolist() for k in DIR},
            }
        )
    info.sort(key=lambda x: ranking[x["transition"]])
    kinds = [("main", "主要落点"), ("", "全部记录")] + [
        (k, v) for k, v in GROUP.items() if any(p["group"] == k for p in info)
    ]
    devices = [("", "全部执行设备")] + [(k, k) for k in sorted({p["actor"] for p in info})]
    pins = [("", "按图中编号定位")] + [
        (x["id"], f'{x["number"]:02d}  {x["name"]}  {x["label"]}')
        for x in read_json(out / sid / "views/anchors.json")["points"]
    ]
    content = f"""<section class="interactive"><h2 id="locator">逐点定位</h2>
<p class="quiet">滚轮缩放，拖动平移。点击图上的重合点可逐个查看，切换到斜视可分辨不同高度。点表中的机械臂坐标表示工具中心，槽位坐标表示物料中心。</p>
<div class="buttonrow actionbar"><button data-view="top">俯视</button><button data-view="oblique">斜视</button>
<button id="minus" aria-label="缩小">−</button><output id="ratio">100%</output><button id="plus" aria-label="放大">＋</button><button id="reset">复位</button>
<select id="pin" aria-label="按图中编号定位">{tabs(pins)}</select><select id="category" aria-label="点位类型">{tabs(kinds)}</select><select id="actor" aria-label="执行设备">{tabs(devices)}</select>
<input id="keyword" placeholder="搜索设备、槽位或工步" aria-label="查找落点"><button id="unfilter">展开全部</button><output id="showing"></output></div>
<div class="spread"><div><div id="viewer"><svg id="canvas" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1120 730">
<image id="layout" width="1120" height="730" href="views/top-layout.png"/><g id="points"></g><g id="outline" pointer-events="none"></g></svg></div>
<div id="inspect" aria-live="polite"><div class="row between"><strong id="point-title"></strong><code id="point-xyz"></code></div>
<span id="point-extra" class="quiet"></span></div></div><div class="scroll ptlist" id="point-scroll">
<table><thead><tr><th>转移</th><th>设备</th><th>用途</th><th>位置</th><th>Y (m)</th></tr></thead><tbody id="point-body"></tbody></table></div></div></section>"""
    return content, {
        "scene": sid,
        "points": info,
        "groups": GROUP,
        "colors": COLORS,
    }


def trace_panel(folder, row):
    proof = read_json(folder / "audit.json")["evidence"]
    content = ""
    details = proof.get("control_positions", [])
    if details:
        controls = []
        for p in details:

            def vec(x):
                return " / ".join(f"{v:.4f}" for v in x)

            controls.append(
                tr(
                    [
                        e(p["target"]),
                        e(p["material"]),
                        p["tick"],
                        vec(p["intended_m"]),
                        vec(p["position_m"]),
                        f"{p['error_m']*1000:.2f}",
                        f"{p['angle_deg']:.3f}" if p["angle_deg"] is not None else "—",
                    ]
                )
            )
        content += "<h3>停位与交接实测</h3>" + table(
            [
                "控制端接口",
                "实物",
                "完成步",
                "目标 X / Y / Z (m)",
                "实测 X / Y / Z (m)",
                "距离 (mm)",
                "角度误差 (°)",
            ],
            controls,
            "small",
        )
    landings = proof.get("measured_landings", [])
    if landings:
        values = [
            tr(
                [
                    e(p["material"]),
                    e(p["actor"]),
                    e(p["reference"]),
                    p["tick"],
                    *(f"{v:.5f}" for v in p["measured_m"]),
                    f"{p['error_m']*1000:.3f}",
                ]
            )
            for p in landings
        ]
        content += (
            f'<details><summary>物料落稳中心的 {len(values)} 次回读，最大偏差 {max(p["error_m"] for p in landings)*1000:.3f} mm</summary>'
            + table(
                ["实物", "执行者", "控制目标", "完成步", "X (m)", "Y (m)", "Z (m)", "中心偏差 (mm)"],
                values,
                "small",
            )
            + "</details>"
        )
    if proof.get("agv_trips"):
        content += f'<p>核对了 {proof["agv_trips"]} 趟车的空载和带载折线。规划折点与控制器回读位置的最大差值为 {proof["maximum_route_error_m"]*1000:.4f} mm。</p>'
    if row["runtime_reason"]:
        if proof.get("occupied_at_stop") is not None:
            received = proof["received_at_stop"]
            stored = len(proof["occupied_at_stop"])
            content += f'<p class="note block">停止时已入库 {stored} 件，出库交付 {received} 件。完成动作数只统计已下发的请求，被拦截的后续运动不在该计数中。</p>'
            content += table(
                ["物料", "停止时的位置"], [tr([e(k), e(v)]) for k, v in proof["held_at_stop"].items()]
            )
        content += (
            "<details open><summary>工作台记录</summary><pre>" + e(row["runtime_reason"]) + "</pre></details>"
        )
    if not content:
        content = '<p class="quiet">固定接口由设备读取。执行时间、物料、工装持有及交付状态见动作流水和终态回执。</p>'
    return content


def numbering(root, out, sid):
    """附上与本次几何求解同一版本的工步、实物账本和编号映射，避免混读发布端编号。"""
    target = out / sid / "upstream"
    target.mkdir(exist_ok=True)
    base = root / sid / "deterministic"
    for f in ("steps.json", "execution.json"):
        copyfile(base / "stage1" / f, target / f)
    copyfile(base / "input.json", target / "input.json")
    copyfile(frozen_dataset(root, sid) / "id-map.json", target / "id-map.json")
    mapping = read_json(target / "id-map.json")
    graph = read_json(root / sid / "sag.json")
    details = []
    for key, alias in sorted(mapping["entities"].items(), key=lambda pair: pair[1]):
        kind = graph["devices"].get(alias, {}).get("device_type", "")
        label = mapping.get("display_names", {}).get(key, "")
        details.append(tr([e(alias), e(key), e(kind), e(label)]))
    return (
        '<details><summary>核对设备和物料编号</summary><p class="row">'
        + links(
            [
                ("upstream/input.json", "订单"),
                ("upstream/steps.json", "第一阶段工步"),
                ("upstream/execution.json", "批次账本"),
                ("upstream/id-map.json", "完整编号映射"),
            ]
        )
        + "</p>"
        + table(["数据集编号", "工作台实例", "设备类型", "物料名称"], details, "small")
        + "</details>"
    )


def scene_page(root, out, sid, scene_rows, cells):
    row = next(r for r in scene_rows if r["layout"] == "original" and r["method"] == "Ours")
    order = read_json(root / sid / row.get("variant", "deterministic") / "input.json")["instruction"]
    source = out / row["path"]
    c = read_json(source / "points.json")
    nav = [
        ("#map", "落点图"),
        ("#locator", "逐点定位"),
        ("#proof", "回放与实测"),
        ("#comparison", "方法对比"),
        ("#runs", "运行明细"),
    ]
    html = head(sid + "　" + title_of(sid), order, "原始布局", nav, sid)
    html += kpis(
        [
            ("联合判定", row["verdict"], row["level"] + " 证据"),
            ("点表记录", f"{row['points']:,}", f"{row['operations']} 条工步转移，含接近和撤离"),
            ("工作台动作", f"{row['completed']} / {row['actions']}", "成功回执 / 下发动作"),
            (
                "几何求解",
                f'{row["solver_s"]:.2f} s',
                f'{row["candidates"]} 个完整候选，{row["ik"]:,} 次逆解初值',
            ),
        ]
    )
    if row["reason"]:
        html += (
            '<p class="note block">'
            + e(row["reason"])
            + "。图中同时显示计划目标与实际受阻位置，后续目标未确认执行。</p>"
        )
    html += f"""<h2 id="map">原始布局的工艺落点</h2><div class="row between actionbar">
<div class="buttonrow"><button data-view="top">俯视</button><button data-view="oblique">斜视</button></div>
<div class="row"><a href="../figures/{sid}.png">俯视原图</a><a href="../oblique/{sid}.png">斜视原图</a>
<a href="views/anchors.json">编号坐标</a><a href="original/Ours/points.json">完整点表</a><a href="original/Ours/trajectory.json">规划运动</a></div></div>
<div class="frame"><a id="main-link" href="../figures/{sid}.png" target="_blank"><img id="main-image" class="anchorimage" src="../figures/{sid}.png" alt="{sid} 工艺落点图"></a></div>"""
    content, payload = interactive(out, sid, c)
    html += content
    if not row["accepted"]:
        for option in scene_rows:
            if (
                option["method"] != "Ours"
                or not option["accepted"]
                or not option["change"]
                or option["change"]["parameter"] != "body_height_m"
            ):
                continue
            # 同一设备布局的载荷高度实验仅作对照，原始受阻点和判定均保持不变。
            sub = out / option["path"]
            alt = read_json(sub / "points.json")
            ctl = read_json(sub / "request.json")
            coords = key_points(alt, ctl)
            src = read_json(out / sid / "views/projection.json")
            layer, _ = placed_map(
                out, sid, "oblique", coords, alt["points"], read_json(sub / "trajectory.json"), src, option
            )
            layer.save(sub / "oblique.png")
            link = option["layout"] + "/Ours/oblique.png"
            html += f'<h2>改变载荷高度后的独立对照</h2><p>以下对照仅适用于{e(option["layout_label"])}。四件入库和出库在这一配置下完成，原布局仍保留受阻判定。</p><div class="frame"><a href="{link}"><img src="{link}" alt="改变箱高后的落点图" loading="lazy"></a></div>'
    html += '<h2 id="proof">回放与实测</h2><div class="panel">'
    html += (
        '<p class="row">'
        + links(
            [
                ("original/Ours/" + k, v)
                for k, v in [
                    ("request.json", "注入请求"),
                    ("actions.json", "动作流水"),
                    ("observations.json", "动作完成帧"),
                    ("receipts.json", "终态回执"),
                    ("replay.json", "回放结论"),
                    ("audit.json", "执行核验"),
                ]
                if (source / k).is_file()
            ]
        )
        + "</p>"
    )
    html += trace_panel(source, row)
    downloads = [
        (name, label)
        for name, label in (("points.csv", "本场点位坐标表"), ("observed.csv", "本场回读明细"))
        if (out / sid / name).exists()
    ]
    if downloads:
        html += '<div class="row actionbar">' + links(downloads) + "</div>"
    html += numbering(root, out, sid)
    html += '<p class="quiet">动作请求和回执沿用发布实例名，图中使用数据集的类型编号。图上的连线表示工艺流向。控制器可重算关节轨迹，图中位置不代表每个控制周期的传感器读数。</p>'
    if c["notes"]:
        html += (
            "<details><summary>几何模型与未验证范围</summary><ul>"
            + "".join("<li>" + e(n) + "</li>" for n in c["notes"])
            + "</ul></details>"
        )
    html += '</div><h2 id="comparison">方法与配置对比</h2><p class="quiet">各格依次为几何通过率和联合通过率，B2 取十个种子的均值。</p>'
    html += matrix_table(cells, sid) + '<h2 id="runs">逐次运行明细</h2>' + experiment_table(scene_rows)
    i = SCENES.index(sid)
    html += (
        '<div class="scenefoot">'
        + links(
            [
                (
                    ("../" + SCENES[i - 1] + "/index.html", "上一场 " + SCENES[i - 1])
                    if i
                    else ("../index.html", "总览")
                ),
                ("../index.html#" + sid, "返回场景索引"),
                (
                    ("../" + SCENES[i + 1] + "/index.html", "下一场 " + SCENES[i + 1])
                    if i + 1 < len(SCENES)
                    else ("../index.html", "回到总览")
                ),
            ]
        )
        + "</div>"
    )
    (out / sid / "index.html").write_text(html + finish(payload, True), encoding="utf-8")


def display_metrics(stats):
    names = [
        "方法",
        "几何通过（次）",
        "联合通过（次）",
        "配置等权",
        "场景等权",
        "首解中位 (s)",
        "总求解中位 (s)",
        "P95 (s)",
        "平均 IK 次数",
        "平均扫掠次数",
    ]
    return table(
        names,
        [
            tr(
                [
                    f"<strong>{k}</strong>　{NAMES[k]}",
                    f'{x["proposed"]} / {x["runs"]}',
                    f'{x["success"]} / {x["runs"]}',
                    pct(x["accepted"]),
                    pct(x["scene_accepted"]),
                    f'{x["first_median_s"]:.3f}' if x["first_median_s"] is not None else "—",
                    f'{x["median_s"]:.3f}',
                    f'{x["p95_s"]:.3f}',
                    f'{x["ik"]:,.0f}',
                    f'{x["sweep"]:,.0f}',
                ]
            )
            for k, x in stats.items()
        ],
    )


def probe_text(out):
    """只解释同一名义解的扰动回放。姿态容差见工作台 DampedPoseIK 的收敛判据。"""
    import re

    probes = read_json(out / "probes.json")
    options = [p for p in probes if p["method"] == "Ours"]
    lines = []
    result = []
    for key, title in (("first", "首个可行解"), ("selected", "最大余量解")):
        subset = [p for p in options if p["selector"] == key]
        if not subset:
            continue
        result.append(f'{title}通过 {sum(p["passed"] for p in subset)}/{len(subset)} 档')
        for p in subset:
            if p["passed"]:
                continue
            hit = re.search(r"姿态残差\s*([0-9.]+)\s*rad", p["reason"])
            if hit and float(hit[1]) > 0.005:
                lines.append(
                    f'{title}偏移 {p["offset_m"]*1000:+.0f} mm 后，姿态误差为 {hit[1]} rad，超过工作台的 0.005 rad 阈值。'
                )
    return "S01 的冻结停位试验中，" + "，".join(result) + "。" + "".join(lines)


def same_pool(out):
    pool = read_json(out / "selection.json")
    probes = read_json(out / "probes.json")
    distinct = [s for s in pool if s["first_margin"] is not None and not s["same"]]
    first = sum(s["first_pass"] for s in pool)
    maximum = sum(s["max_pass"] for s in pool)
    content = f"""<p>在相同候选流里，{len(distinct)} 个配置选出了不同方案。首个全局可行解有 {first}/{len(pool)} 个配置联合通过，最大余量解有 {maximum}/{len(pool)} 个。两种选法提交相同候选时使用同一份执行证据。</p>"""
    r = []
    for method, name in [
        ("B0", "selected"),
        ("B1", "selected"),
        ("B2", "selected"),
        ("Ours", "first"),
        ("Ours", "selected"),
    ]:
        picked = [p for p in probes if p["method"] == method and p["selector"] == name]
        if not picked:
            continue
        scores = []
        for off in (-0.025, 0.0, 0.025):
            items = [p for p in picked if p["offset_m"] == off]
            scores.append(f'{sum(p["passed"] for p in items)} / {len(items)}')
        label = {"first": "首个可行", "selected": "最大余量"}[name] if method == "Ours" else NAMES[method]
        r.append(tr([method + "　" + label, *scores, f'{sum(p["passed"] for p in picked)} / {len(picked)}']))
    return (
        content
        + table(["S01 停位冻结后", "−25 mm", "名义位置", "+25 mm", "合计"], r)
        + "<p>"
        + e(probe_text(out))
        + "</p>"
        + '<p class="quiet">表中为通过次数。只改冻结停位的轴向偏移，不选择新候选。控制器在该目标上重新求关节动作。三点结果不能外推为连续容差。</p>'
    )


def result_cards(original):
    html = (
        filterbar("cases", [("result", [("", "全部场景"), ("yes", "整单通过"), ("no", "未通过")])])
        + '<div class="gallery">'
    )
    for row in original:
        sid = row["scene"]
        landing = (
            f'<span class="dot">{row["landing_count"]} 次中心回读</span>'
            if row["landing_count"]
            else f'<span>{row["completed"]} 条动作完成</span>'
        )
        reason = ('<div class="reason">' + e(row["reason"][:120]) + "</div>") if row["reason"] else ""
        html += f"""<article class="card cases" id="{sid}" data-result="{'yes' if row['accepted'] else 'no'}">
<div class="top row between"><strong><a href="{sid}/index.html">{sid}　{e(title_of(sid))}</a></strong>{verdict(row)}</div>
<a href="{sid}/index.html"><img src="{sid}/views/preview.png" alt="{sid} 工艺落点图"></a>
<div class="bottom"><div class="row between quiet"><span>{row['points']} 条点记录</span>{landing}<span>{row['level']}</span></div>
{reason}<div class="row"><a href="{sid}/index.html">查看场景</a><a href="figures/{sid}.png">俯视图</a><a href="oblique/{sid}.png">斜视图</a><a href="{sid}/original/Ours/points.json">点表</a></div></div></article>"""
    return html + "</div>"


def file_list(out):
    docs = [
        ("comparison.xlsx", "Excel 对比工作簿"),
        ("figures-and-tables.zip", "下载全部图表"),
        ("tables/method-summary.csv", "方法汇总"),
        ("tables/configurations.csv", "192 个方法配置"),
        ("tables/runs.csv", "624 次运行"),
        ("tables/points.csv", "全部工艺点"),
        ("tables/observed.csv", "实物中心回读"),
        ("tables/calibration.csv", "落点校准对照"),
        ("tables/paired.csv", "配对对比"),
        ("tables/selection.csv", "同池选解"),
        ("tables/fixed-offsets.csv", "冻结偏移"),
        ("tables/modules.csv", "求解器消融"),
        ("tables/search-costs.csv", "分层求解代价"),
        ("tables/navigation.csv", "导航网格"),
        ("navigation-sensitivity.json", "窄口复核路径"),
        ("figures/index.html", "18 场落点图册"),
        ("summary.md", "实验说明"),
        ("protocol.json", "冻结协议"),
        ("preflight.json", "独立标签"),
        ("requirements.json", "工步需求"),
        ("solver-source.zip", "求解源码快照"),
        ("evidence-reuse.json", "回放一致性清单"),
    ]
    return (
        '<div class="panel row">'
        + "".join(f'<a class="linkbutton" href="{f}">{name}</a>' for f, name in docs if (out / f).exists())
        + "</div>"
    )


def navigation_panel(nav, extra):
    success = [t for t in extra if t["ok"]]
    lines = []
    for t in success:
        alt = t["proposal"]
        lines.append(
            tr(
                [
                    t["scene"],
                    f'{t["value"]:.2f}',
                    f'{t["base_grid"]:.3f}',
                    f'{alt["grid_m"]:.6f}',
                    f'{alt["bottleneck_free_m"]*1000:.2f}',
                    f'{t["minimum_clearance_m"]*1000:.3f}',
                    f'{t["length_m"]:.2f}',
                ]
            )
        )
    html = "<p>只改变导航网格的间距，使采样中心落在狭窄通道内。以下路径经过原导航器的连续线段净空复核，属于几何证据 E0，不计入主实验交付。</p>"
    if lines:
        html += table(
            ["场景", "限宽 (m)", "原步长 (m)", "对齐步长 (m)", "剩余宽度 (mm)", "最小净空 (mm)", "全程 (m)"],
            lines,
        )
    return html


def evidence_table(original):
    rows = []
    for r in original:
        code = r["scene"]
        number = lambda v: "—" if v is None else f"{v*1000:.3f}"
        rows.append(
            tr(
                [
                    f'<a href="{code}/index.html#proof">{code}</a>',
                    e(title_of(code)),
                    verdict(r),
                    r["level"],
                    f'{r["completed"]} / {r["actions"]}',
                    f'{r["ticks"]:,}',
                    number(r["error_m"]),
                    r["landing_count"] or "—",
                    number(r["landing_max_m"]),
                    r["agv_trips"] or "—",
                    links([(r["path"] + "/audit.json", "核验"), (r["path"] + "/replay.json", "回放")]),
                ]
            )
        )
    return table(
        [
            "场景",
            "任务",
            "判定",
            "等级",
            "完成 / 下发",
            "仿真步",
            "最大停位偏差 (mm)",
            "中心回读",
            "最大落料偏差 (mm)",
            "AGV 趟数",
            "文件",
        ],
        rows,
    )


def interpretation(rows):
    """把几何与执行分歧逐项展开。诊断性回放成功也保留在失败记录中。"""
    result = []
    focused = [r for r in rows if r["variables"]]
    from statistics import mean

    ref = [r for r in focused if r["method"] == "B2"]
    ours = [r for r in focused if r["method"] == "Ours"]
    if ref and ours and sum(r["ik"] for r in ref) and sum(r["sweep"] for r in ref):

        def change(key):
            return (mean(x[key] for x in ours) / mean(x[key] for x in ref) - 1) * 100

        result.append(
            f'涉及可调停位或交接位的 {len(ours)} 个配置中，Ours 几何通过率 {mean(x["geometry"] for x in ours):.1%}，B2 为 {mean(x["geometry"] for x in ref):.1%}。相对 B2，Ours 的平均逆解初值数变化 {change("ik"):+.1f}%，平均扫掠查询数变化 {change("sweep"):+.1f}%。'
        )
    outgoing = [r for r in rows if r["method"] == "Ours" and r["geometry"] and not r["accepted"]]
    if outgoing:
        identifiers = "、".join(x["scene"] + " " + x["layout_label"] for x in outgoing)
        result.append(f"以下配置有离线几何解，未能完成控制器核验。{identifiers}。各次错误按原文归档。")
    diagnostics = [r for r in rows if not r["geometry"] and r["goal"]]
    if diagnostics:
        labels = sorted({r["scene"] + " " + r["layout_label"] for r in diagnostics})
        result.append(
            f'有 {len(diagnostics)} 次几何检查拒绝的提交在诊断回放中到达交付终态，涉及{"、".join(labels)}。控制器另求运动可绕开部分代理体冲突，这些提交未计入联合通过。'
        )
    return result


def overview(out, results, cells, rows, original, nav, extra):
    o = results["original"]["Ours"]
    all_o = results["all"]["Ours"]
    known = results["known"].get("Ours")
    navlinks = [
        ("#scenes", "18 场落点"),
        ("#methods", "方法对比"),
        ("#matrix-list", "48 个配置"),
        ("#execution", "动作与实测"),
        ("#sensitivity", "消融与限宽"),
        ("#files", "结果文件"),
    ]
    html = head(
        "工艺落点与执行验证",
        "固定第一阶段 v10 原始订单、物料、设备和依赖，比较四种选解方法。点击场景可查看俯视和斜视图、工艺点坐标、回放动作及失败原因。",
        "四类几何求解器",
        navlinks,
    )
    html += kpis(
        [
            ("原布局整单通过", f'{o["success"]} / {o["runs"]}', "Ours，含受阻场景"),
            (
                "独立见证可行集合",
                f'{known["success"]} / {known["runs"]}' if known else "未登记",
                "含原布局及有独立见证的扰动",
            ),
            (
                "全矩阵联合通过",
                f'{all_o["success"]} / {all_o["runs"]}',
                f'几何可行 {all_o["proposed"]} 项，含限宽测试',
            ),
            ("主实验", f"{len(rows)} 次", "18 个原布局，30 个单因素变化"),
        ]
    )
    for row in original:
        if not row["accepted"]:
            html += f'<div class="note block"><strong><a href="{row["scene"]}/index.html">{row["scene"]}　{e(title_of(row["scene"]))}</a></strong>　{e(row["reason"])}。图中的灰色编号对应尚未执行的后续目标。</div>'
    html += '<div class="buttonrow actionbar"><a class="linkbutton" href="figures/index.html">连续浏览全部落点图</a><a class="linkbutton" href="tables/points.csv">工艺点坐标表</a>'
    if (out / "comparison.xlsx").exists():
        html += '<a class="linkbutton" href="comparison.xlsx">Excel 对比表</a>'
    html += '</div><h2 id="scenes">原始布局的工艺落点</h2>' + result_cards(original)
    html += '<h2 id="methods">方法对比</h2><div class="panel"><p>联合通过须同时满足几何检查、参数绑定、动作回执和任务书交付要求。离线检查只使用几何证据，物理回放不反馈选解。B2 按配置内十个种子平均。</p>'
    html += '<a class="frame" href="charts/comparison.png"><img alt="联合通过率" loading="lazy" src="charts/comparison.png"></a>'
    html += "<h3>原始布局</h3>" + display_metrics(results["original"])
    if known:
        html += "<h3>已知可行且有统一回放的配置</h3>" + display_metrics(results["known"])
    html += "<h3>全部配置</h3>" + display_metrics(results["all"])
    html += (
        "<h3>如何理解差异</h3><ul>" + "".join("<li>" + e(s) + "</li>" for s in interpretation(rows)) + "</ul>"
    )
    html += '<p class="quiet">几何与联合通过次数为原始计数。配置等权在各配置内平均随机种子，场景等权再按父场景平均。首次可行时间只统计找到候选的运行，求解时间包含方法预计算，不含工作台回放。</p></div>'
    html += '<div class="split"><a class="frame" href="charts/original.png"><img loading="lazy" src="charts/original.png" alt="原始布局通过率"></a><a class="frame" href="charts/pressure.png"><img loading="lazy" src="charts/pressure.png" alt="压力配置通过率"></a></div>'
    html += '<h2 id="matrix-list">逐配置查阅</h2><p>每格依次为几何通过率和联合通过率。限宽条件只进入导航图，实体工作台分母单独统计。点表和回放链接均指向 Ours 的相应配置。</p>'
    html += filterbar(
        "matrix",
        [
            ("scene", [("", "全部场景")] + [(k, k) for k in SCENES]),
            ("result", [("", "全部判定"), ("yes", "Ours 通过"), ("no", "Ours 未通过")]),
            ("scope", [("", "全部范围"), ("workbench", "实体工作台"), ("navigation", "导航限宽")]),
        ],
    ) + matrix_table(cells)
    html += (
        '<h2 id="execution">原始布局的动作与实测</h2><p class="quiet">只有可以从工件中心直接对照的放料动作才计算落料偏差。停靠与交接对比载具原点或工件交接中点。空项表示该指标不适用或无同基准回读。</p>'
        + evidence_table(original)
    )
    if (out / "calibration.json").is_file():
        measurements = read_json(out / "calibration.json")
        html += '<h3>同一实物的放料中心校准</h3><p class="quiet">按工件身份和接收点配对，比较每版方案与各自完成帧的最大偏差。这里的校准记录不增加主实验样本数。</p>'
        html += table(
            ["场景", "修订", "配对次数", "修订前最大偏差 (mm)", "修订后最大偏差 (mm)"],
            [
                tr(
                    [
                        m["scene"],
                        e(m["name"]),
                        m["n"],
                        f"{m['before_max_mm']:.3f}",
                        f"{m['after_max_mm']:.3f}",
                    ]
                )
                for m in measurements
            ],
        )
    html += (
        '<h2 id="sensitivity">求解代价、同池选解与限宽复核</h2><div class="frame"><a href="charts/search-costs.png"><img loading="lazy" src="charts/search-costs.png" alt="种子与查询开销"></a></div><div class="panel">'
        + same_pool(out)
        + "</div>"
    )
    html += '<a class="frame" href="charts/axis-margins.png"><img loading="lazy" src="charts/axis-margins.png" alt="升降和推料余量"></a>'
    html += (
        '<div class="frame"><a href="charts/navigation.png"><img loading="lazy" src="charts/navigation.png" alt="空载与带载结果"></a></div><div class="panel">'
        + navigation_panel(nav, extra)
        + "</div>"
    )
    html += (
        '<h2 id="files">结果文件与证据范围</h2><p>E0 对应几何检查，E1 对应已注入的工艺参数，E2 还要核对动作和交付记录。工作台可能重新求解关节运动，本次未将任何一场标为 E3 轨迹复现。</p>'
        + file_list(out)
    )
    html += '<p class="quiet">工作台使用发布参考程序执行冻结的工艺参数。工具、载荷和关节几何检查使用代理体。人员只模拟动作。导航器使用平面圆形外廓。</p>'
    (out / "index.html").write_text(html + finish(), encoding="utf-8")


def image_index(out, original):
    frames = []
    for r in original:
        sid = r["scene"]
        frames.append(
            f'<section id="{sid}"><div class="row between"><h2>{sid}　{e(title_of(sid))}</h2><div class="row"><a href="../{sid}/index.html#locator">逐点定位</a><a href="../oblique/{sid}.png">斜视图</a><a href="../{sid}/original/Ours/points.json">完整点表</a></div></div><a class="frame" href="{sid}.png"><img loading="lazy" alt="{sid}" src="{sid}.png"></a></section>'
        )
    page = head(
        "18 场工艺落点图",
        "俯视图按场景顺序排列。打开原图查看编号、坐标与物料流向。",
        "图册",
        [("../index.html", "方法对比"), ("../tables/points.csv", "坐标表")] + [("#" + s, s) for s in SCENES],
        True,
    )
    (out / "figures/index.html").write_text(page + "".join(frames) + finish({}, True), encoding="utf-8")


def measurements(out, original):
    """导出实际动作完成时的同基准物料中心和动态停位回读。"""
    records = []
    for r in original:
        proof = read_json(out / r["path"] / "audit.json")["evidence"]
        for kind in ("control_positions", "measured_landings"):
            for x in proof.get(kind, []):
                if kind == "control_positions":
                    planned, observed = x["intended_m"], x["position_m"]
                    target = x["target"]
                else:
                    planned, observed = x["target_m"], x["measured_m"]
                    target = x["reference"]
                records.append(
                    {
                        "scene": r["scene"],
                        "kind": "停位或交接" if kind == "control_positions" else "物料中心",
                        "material": x["material"],
                        "target": target,
                        "tick": x["tick"],
                        "record": x.get("id", x.get("request")),
                        **dict(zip(["x", "y", "z"], planned)),
                        **dict(zip(["ax", "ay", "az"], observed)),
                        "error_mm": x["error_m"] * 1000,
                        "angle": x.get("angle_deg"),
                    }
                )
    csv_table(
        out / "tables/observed.csv",
        [
            ("scene", "场景"),
            ("kind", "测量对象"),
            ("material", "工件实例"),
            ("target", "发布接口"),
            ("tick", "完成步"),
            ("record", "点编号或请求号"),
            ("x", "目标 X (m)"),
            ("y", "目标 Y (m)"),
            ("z", "目标 Z (m)"),
            ("ax", "实测 X (m)"),
            ("ay", "实测 Y (m)"),
            ("az", "实测 Z (m)"),
            ("error_mm", "距离 (mm)"),
            ("angle", "交接姿态偏差 (°)"),
        ],
        records,
    )
    return records


def markdown(out, results, rows, original, points, measured, extra):
    pop = results["known"].get("Ours")
    order = results["original"]["Ours"]
    all_results = results["all"]["Ours"]
    changes = read_json(out / "evidence-reuse.json") if (out / "evidence-reuse.json").exists() else None
    selectors = read_json(out / "selection.json")
    different = [r for r in selectors if not r["same"]]
    text = [
        "# 第二阶段工艺落点与工作台回放",
        "",
        "[离线总览](index.html)　[俯视图册](figures/index.html)　[方法对比](tables/method-summary.csv)　[各次运行](tables/runs.csv)　[工艺点](tables/points.csv)　[实测回读](tables/observed.csv)",
        "",
        f"在 v10 的 18 个原始布局中，能力引导联合求解有 **{order['success']}/18** 场完成工艺参数与整单执行核验。全部 {all_results['cells']} 个配置中，{all_results['proposed']} 个配置得到几何可行候选，{all_results['success']} 个联合通过。其中 10 个限宽配置仅验证导航。",
        "",
        (
            f"在已有独立交付见证且可按相同方式回放的 {pop['cells']} 个配置中，Ours 联合通过 {pop['success']} 个。"
            if pop
            else "本次没有独立的可行性标签。"
        )
        + "每个配置的独立标签见 [预检记录](preflight.json)。这些配置用于开发和压力测试，无法据此推断新布局的泛化能力。",
        "",
        "## 方法和分母",
        "",
        "四种方法固定设备、物料身份、工步顺序、批次、指定槽位与交付目标。B0 采用几何默认值，B1 按工步锁定第一个局部可行选择，B2 在相同参数域均匀采样，Ours 用设备工作空间排序并对共享变量联合选解。对所有目标均已标定的配置，四种方法可能产生相同候选。",
        "",
        "| 集合 | 方法 | 几何可行次数 | 联合通过次数 | 配置等权 | 父场景等权 | 求解中位 (s) | P95 (s) |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for section in ("original", "known", "pressure", "all"):
        for name, v in results[section].items():
            text.append(
                f"| {v['population']} | {name} | {v['proposed']}/{v['runs']} | {v['success']}/{v['runs']} | {pct(v['accepted'])} | {pct(v['scene_accepted'])} | {v['median_s']:.3f} | {v['p95_s']:.3f} |"
            )
    text.extend(
        [
            "",
            "B2 在同一配置先平均十个随机种子，再按配置或按父场景等权。主实验计 624 次求解，每项至多一次独立回放，零回放反馈。没有几何解时仍记录诊断候选的回放，诊断成功不计主实验通过。编译期拒绝与物理回放失败分开记录。求解耗时包含方法自身预处理，输入准备和工作台执行时间单列。并行运行会影响墙钟时间。",
            "",
            f"同一候选流中，首个可行解与最大余量解有 {len(different)} 个配置的选择不同，分别联合通过 {sum(s['first_pass'] for s in selectors)} 和 {sum(s['max_pass'] for s in selectors)} 个配置。见 [同池选解](tables/selection.csv) 和 [固定停位偏移](tables/fixed-offsets.csv)。",
            "",
            "## 逐场落点",
            "",
            f"原布局 Ours 的 {sum(r['operations'] for r in original)} 条工步转移共保存 {len(points)} 条点记录。相同点可能因工步、工具、层或批次不同出现多次。坐标按世界系 X、Y、Z 输出，单位为米，Y 轴向上。四元数采用 xyzw 顺序。独立观测表有 {len(measured)} 条同基准位置回读。",
            "",
            "| 场景 | 工艺 | 联合判定 | 证据 | 完成动作 | 方案点记录 | 首个问题 |",
            "|---|---|---|---|---:|---:|---|",
        ]
    )
    for r in original:
        sid = r["scene"]
        text.append(
            f"| [{sid}]({sid}/index.html) | [{title_of(sid)}](figures/{sid}.png) | {r['verdict']} | {r['level']} | {r['completed']}/{r['actions']} | {r['points']} | {r['reason'][:120] or '—'} |"
        )
    text.extend(
        [
            "",
            "## 几何与回放各自能证明什么",
            "",
            "- E0 记录候选、逆解和已实施的几何检查。关节空间按每轴至多 0.09 rad 插值，使用非邻接关节代理、工具与带面、水平载荷包围体和共同操作时的臂间距离。带载门架采用包围盒相对扫掠。人员只模拟动作。",
            "- E1 记录目标注入与控制器配置。E2 还需取得动作完成帧、持有或支承及整单交付证据。回放使用工作台参考程序，重新绑定指定库存与工位。未生成新的工艺 DSL。",
            "- 工作台会重新求解机械臂关节路径。AGV 核对控制器记录的规划折线。没有逐时刻校验全部关节、载具与碰撞轨迹，本轮无 E3。S06 横向移载依赖工作台虚拟移载模型。S16 使用工作台叉车圆形外廓。",
            "- 回读位置按请求完成时刻取样。订单达成、工艺锚点到位、派生物料中心偏差分别记录。表中缺项表示无同一基准实物测量，不能当作零偏差。",
            "",
            "## 压力配置",
            "",
        ]
    )
    for sid in sorted({x["scene"] for x in rows if x["layout"] != "original"}):
        test = [r for r in rows if r["scene"] == sid and r["layout"] != "original" and r["method"] == "Ours"]
        text.extend([f"### {sid}　{title_of(sid)}", ""])
        for r in test:
            text.append(
                f"- [{r['layout_label']}]({r['path']}/replay.json)　{r['verdict']}。{r['reason'][:180]}"
            )
        text.append("")
    text += [
        "限宽挡块只进入导航图，未建实体碰撞体。下列敏感性试验改变网格步长，使采样中心对准窄口，单独记为 E0。",
        "",
    ]
    for t in extra:
        if t["ok"]:
            text.append(
                f"- {t['scene']} 净宽 {t['value']:g} m。原网格 {t['base_grid']:g} m，调整到 {t['proposal']['grid_m']:.6f} m 后通过，最小净空 {t['minimum_clearance_m']*1000:.3f} mm。"
            )
    text += [
        "",
        "[导航复核](tables/navigation.csv)　[模块消融](tables/modules.csv)　[压力结果图](charts/pressure.png)　[配对差异](tables/paired.csv)",
        "",
        "## 版本与复查",
        "",
    ]
    text.extend([probe_text(out), "", *interpretation(rows), ""])
    if (out / "calibration.json").exists():
        text.extend(["[同一工件和接收点的校准对照](tables/calibration.csv)", ""])
        for m in read_json(out / "calibration.json"):
            text.append(
                f"- {m['scene']} 配对 {m['n']} 次，放料中心最大偏差由 {m['before_max_mm']:.3f} mm 变为 {m['after_max_mm']:.3f} mm。"
            )
        text.append("")
    if changes:
        if changes.get("calibrations"):
            text.append(
                "本轮保留两次几何校准的分版记录。首次校准修正接收带的内缩与松爪余量。第二次按目标姿态旋转预装件网格，修正侧立转平放时的支承高度。两次修订后都对全矩阵重新求解，既有成功和失败记录按同一规则处理。"
            )
            for v in changes["calibrations"]:
                text.append(
                    f"- {v['name']}。{v['fresh']} 份变更提交和附加试验独立回放，{v['same']} 份请求与上一版逐字节一致。"
                )
            text.append(
                "只有同一场景、配置、方法、种子、引擎和完整执行请求指纹一致才沿用本项先前的回执。详见 [证据清单](evidence-reuse.json)。"
            )
        else:
            text.append(
                f"校准后重算全部主实验。{len(changes['changed'])} 份变更提交和附加试验独立回放，{len(changes['identical'])} 份完全相同的提交沿用各自的执行证据。详见 [证据清单](evidence-reuse.json)。"
            )
    text += [
        "",
        "每次运行保留 points.json、trajectory.json、request.json、run.json、replay.json 和 audit.json。actions.json、observations.json、receipts.json 分别记录动作请求、完成帧和终态。工作台编译时拒绝的提交没有终态物理回执。",
        "",
        "[实验协议](protocol.json)　[需求清单](requirements.json)　[源码快照](solver-source.zip)",
    ]
    (out / "summary.md").write_text("\n".join(text) + "\n", encoding="utf-8")


def render(root, out, rows):
    """完整图册重建不调用模型，也不再执行主实验回放。"""
    from .navigation_sensitivity import run as navigation_sensitivity

    assets = out / "assets"
    assets.mkdir(exist_ok=True)
    for name in ["atlas.css", "atlas.js"]:
        copyfile(SOURCE_DIR / name, assets / name)
    ablations = diagnostics(root, out)
    extra = navigation_sensitivity(root, out, ablations)
    results, cells, points, nav = tables(out, rows, ablations)
    original = [r for r in rows if r["method"] == "Ours" and r["layout"] == "original"]
    measured = measurements(out, original)
    charts(out, results, cells, ablations)
    cost_report(out, rows)
    for r in original:
        sid = r["scene"]
        scene_maps(out, sid, r)
        scene_page(root, out, sid, [z for z in rows if z["scene"] == sid], cells)
        print(f"已生成 {sid} 的两视图和坐标表", flush=True)
    image_index(out, original)
    markdown(out, results, rows, original, points, measured, extra)
    overview(out, results, cells, rows, original, nav, extra)
    save(
        out / "report.json",
        {
            "primary": len(rows),
            "configurations": len({(x["scene"], x["layout"]) for x in cells}),
            "method_cells": len(cells),
            "scenes": len(original),
            "operations": sum(r["operations"] for r in original),
            "points": len(points),
            "same_frame_observations": len(measured),
            "original": original,
            "summary": results,
        },
    )
