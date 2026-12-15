"""工步 DAG 图册。按工步展示因果、资源和实际物流边，主载具路径仅用于阅读。"""

from collections import defaultdict
from html import escape
import math

from PIL import Image, ImageDraw
from dataset_versions import frozen_dataset
from .capture_views import WIDTH, HEIGHT, label_font
from .prepare_scene import read_json
from .route_view import write_route
from .symbolic import step_conditions


def percent(value):
    return "—" if value is None else f"{value:.1%}"


def badge(value):
    return '<span class="ok">通过</span>' if value else '<span class="fail">未通过</span>'


def overview(root, rows):
    """总表、单批工步和逐批物料回执分开显示，参考工艺只供交叉核对。"""
    protocol = read_json(root / "protocol.json")
    passed = sum(r["plan_valid"] for r in rows)
    completed = sum(r["order_complete"] for r in rows)
    calls = sum(r["model_calls"] for r in rows)
    reused = sum(r["reused_calls"] for r in rows)
    page = [
        '<header id="top"><h1>第一阶段　工步与物料流向</h1>',
        f'<p>{escape(protocol["model"])}　·　版本 {protocol["workflow_revision"]}　·　{escape(protocol["group"])} 组　·　模型回答 {calls} 轮，其中复用 {reused} 轮</p>',
        f'<p class="summary"><b>{passed}/{len(rows)}</b> 工步计划通过　 <b>{completed}/{len(rows)}</b> 整单数量及身份核验通过</p>',
        "<p>通过表示候选路径、工步依赖和物料状态通过阶段一符号检查。工艺点、避碰和实物回放由后续阶段验证。</p>",
        '<a href="summary.json">逐场指标</a>　<a href="protocol.json">冻结协议</a>　<a href="inputs.zip">输入快照</a>　<a href="planner-source.zip">源码与提示词</a></header>',
        '<div class="wide"><table class="overview"><thead><tr><th>场景</th><th>订单</th><th>路线</th><th>工步</th><th>整单</th><th>设备邻接</th><th>工步 P / R</th><th>反馈修复</th></tr></thead><tbody>',
    ]
    for row in rows:
        sid, variant = row["scene_id"], row["variant"]
        task = read_json(root / sid / variant / "input.json")["instruction"]
        desc = escape(task.split("。")[0])
        comp = row["semantic"]
        label = "原始" if variant == "deterministic" else "目标"
        complete = (
            badge(row["order_complete"])
            if row["batch_complete"] or not row["plan_valid"]
            else '<span class="warn">批量待核</span>'
        )
        page.append(
            f'<tr><td><a href="#{sid}-{variant}">{sid} · {label}</a></td><td>{desc}</td>'
            f'<td>{badge(row["path_valid"])}</td><td>{badge(row["step_valid"])}</td><td>{complete}</td>'
            f'<td>{comp["adjacency_matched"]} / {comp["adjacency_required"]}</td>'
            f'<td>{percent(comp["step_precision"])} / {percent(comp["step_recall"])}</td><td>{row["repair_count"]} 轮</td></tr>'
        )
    page.append(
        "</tbody></table></div><p>设备邻接采用登记的等价支线与联动点归属。工步 P / R 为同类实物、载具装卸和输送动作归一后的精确率与召回率。两项均用于事后对照。各场下方另列原始签名匹配结果。</p>"
    )
    return page


def execution_panel(stage, result, row):
    sections = []
    if "order_complete" not in row:
        return sections
    sections.append(
        f'<p>路径 {badge(row["path_valid"])}　工步 {badge(row["step_valid"])}　整单 '
        + (badge(row["order_complete"]) if row["batch_complete"] or not row["plan_valid"] else "批量待核")
        + "</p>"
    )
    if (stage / "execution.json").is_file():
        exe = read_json(stage / "execution.json")

        def counts(items):
            return "　".join(f"{escape(k)} × {n}" for k, n in items.items())

        sections.append("<p><strong>交付与回收</strong>　" + counts(exe["deliveries"]) + "</p>")
        if exe["loaded"]:
            sections.append("<p><strong>装入或回槽</strong>　" + counts(exe["loaded"]) + "</p>")
        if exe["pickup_order"]:
            sections.append(
                "<p><strong>抓取次序</strong>　" + escape(" → ".join(exe["pickup_order"])) + "</p>"
            )
        if exe["stock_items"]:
            sections.append(f'<p>已核对 {exe["stock_items"]} 件独立库存实物。</p>')
        sections.append("<details><summary>各批交付、槽位与入库记录</summary><ul>")
        for run in exe["runs"]:
            delivered = "、".join(f'{e["lot"]} × {len(e["tokens"])} → {e["target"]}' for e in run["receipts"])
            stored = "、".join(f'{e["cell"]} 库存 {e["balance"]}' for e in run.get("stored", []))
            sections.append(
                f'<li>第 {run["batch"]} 批 · 分支 {run["cycle"]}　{escape(delivered)}　{escape(stored)}</li>'
            )
        sections.append("</ul></details>")
    for notice in result.get("warnings", []):
        sections.append(f'<p class="warn">{escape(notice)}</p>')
    sections.append("<details><summary>订单要求与解析修正</summary><ul>")
    for e in result.get("requirements", []):
        sections.append(f'<li>{badge(e["passed"])}　{escape(e["detail"])}</li>')
    sections.extend(f"<li>{escape(note)}</li>" for note in result.get("normalizations", []))
    sections.append("</ul></details>")
    return sections


def render(root, rows):
    page = [
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">',
        '<title>第一阶段工步 DAG</title><style>body{max-width:1450px;margin:auto;padding:24px;background:#f5f7f7;color:#183747;font:16px/1.55 system-ui,"Microsoft YaHei",sans-serif}section{background:white;margin:20px 0;padding:18px;border:1px solid #cbdcda}table{border-collapse:collapse;width:100%}td,th{padding:5px;text-align:left;border-bottom:1px solid #ddd}img{width:min(100%,900px)}a{color:#006b67}code{overflow-wrap:anywhere}</style>',
        "<style>html{scroll-padding:15px}header,section{border-radius:10px}header{background:#123849;color:#eef9f9;padding:22px 26px}header a{color:#b8f5e4}h1,h2{margin:0}h2{font-size:23px}header p{margin:10px 0}.summary b{font-size:1.4em}p{overflow-wrap:anywhere}.wide{overflow:auto}table{font-size:14px;background:#fff}td,th{padding:10px;vertical-align:top;overflow-wrap:anywhere}th,.overview tr:hover{background:#edf5f4}.overview td:not(:nth-child(2)),.overview th{white-space:nowrap}.overview td:nth-child(2){min-width:220px}.ok{color:#00644e}.fail{color:#b53024}.warn{color:#914704}.ok,.fail,.warn{font-weight:650}details{margin:10px 0}summary{cursor:pointer}a{text-underline-offset:3px}img{display:block;margin:16px auto}section:target{border-color:#11746f}.steps{min-width:830px}.steps td:first-child{width:20%}.steps td:nth-child(2){width:24%}.steps td:nth-child(3){width:13%}nav{line-height:2.2}section p{margin:12px 0}.back{float:right}section li{margin:6px 0}@media(max-width:800px){body{padding:9px}section,header{padding:12px}}</style>",
    ]
    if rows and "semantic" in rows[0]:
        page.extend(overview(root, rows))
    else:
        page.append(
            f'<h1 id="top">第一阶段工步 DAG</h1><p>{len(rows)} 份订单，{sum(r["plan_valid"] for r in rows)} 份通过符号前向校验。</p>'
        )
        page.append(
            '<nav aria-label="订单">'
            + "　".join(
                f'<a href="#{r["scene_id"]}-{r["variant"]}">{r["scene_id"]} · {"原始" if r["variant"] == "deterministic" else "目标"}</a>'
                for r in rows
            )
            + "</nav>"
        )
    for r in rows:
        sid, v = r["scene_id"], r["variant"]
        base = f"{sid}/{v}/stage1"
        stage = root / base
        result = read_json(stage / "steps.json")
        order = read_json(stage.parent / "input.json")
        status = read_json(stage / "status.json")
        ds = frozen_dataset(root, sid)
        scene = read_json(ds / "scene.json")
        with Image.open(ds / "top.png") as img:
            pic = img.crop((0, 0, WIDTH, HEIGHT)).convert("RGB")
        draw = ImageDraw.Draw(pic)
        anchors = {x["instance_id"]: x["anchor_px"] for x in scene["views"][0]["visible"]}
        lines = defaultdict(list)
        subjects = {}
        for e in result["flow_edges"]:
            lines[e["from"], e["to"]].append(e["step"])
            subjects[e["from"], e["to"]] = e["subject"]
        colors = ("#15689a", "#0d8366", "#ad5719", "#79599f", "#b53b59")
        palette = {key: colors[j % len(colors)] for j, key in enumerate(dict.fromkeys(subjects.values()))}
        for (a, b), steps in lines.items():
            if a not in anchors or b not in anchors:
                continue
            x, y = anchors[a]
            u, w = anchors[b]
            color = palette[subjects[a, b]]
            draw.line((x, y, u, w), fill="white", width=6)
            draw.line((x, y, u, w), fill=color, width=3)
            angle = math.atan2(w - y, u - x)
            cx, cy = (x + u) / 2, (y + w) / 2
            draw.polygon(
                [
                    (cx, cy),
                    *((cx - 11 * math.cos(angle + t), cy - 11 * math.sin(angle + t)) for t in (-0.45, 0.45)),
                ],
                fill=color,
            )
        if palette:
            diagram = Image.new("RGB", (pic.width, pic.height + 40), "white")
            diagram.paste(pic)
            draw = ImageDraw.Draw(diagram)
            offset = 10
            face = label_font(16, True)
            for lot, color in palette.items():
                draw.line((offset, pic.height + 20, offset + 23, pic.height + 20), fill=color, width=4)
                draw.text((offset + 32, pic.height + 8), lot, font=face, fill=color)
                offset += int(face.getlength(lot)) + 54
            pic = diagram
        pic.save(stage / "view.png")
        route = stage / f"{sid}-route.json" if result["valid"] else stage / "candidate-route.json"
        if route.exists():
            write_route(stage, {"name": sid}, read_json(route))
        esc = lambda x: escape(str(x))
        page.extend(
            [
                f'<section id="{sid}-{v}"><a class="back" href="#top">返回总览 ↑</a><h2>{sid} · {"原始订单" if v == "deterministic" else "目标订单"} · {"计划通过" if result["valid"] else "计划未通过"}</h2>',
                f'<p>{esc(order["instruction"])}</p>',
                *execution_panel(stage, result, r),
                f'<a href="{base}/view.png"><img loading="lazy" src="{base}/view.png" alt="{sid} 物流图"></a>',
                '<div class="wide"><table class="steps"><tr><th>工步</th><th>载荷及设备顺序</th><th>前序</th><th>启动条件</th><th>完成效果</th></tr>',
            ]
        )
        for s in result["steps"]:
            conditions = step_conditions(s["transitions"])
            before, after = [
                "<br>".join(esc(f"{f[0]}({', '.join(x for x in f[1:] if x)})") for f in group)
                for group in conditions
            ]
            page.append(
                f'<tr><td>{esc(s["id"])} {esc(s["name"])}</td><td>{esc(s["subject"])}<br>{esc(" → ".join(s["devices"]))}</td><td>{esc("、".join(s["after"]) or "—")}</td><td>{before}</td><td>{after}</td></tr>'
            )
        page.append("</table></div>")
        if status.get("reused_calls"):
            page.append(
                f'<p>共 {len(status["calls"])} 轮模型回答，其中 {len(status["reused_calls"])} 轮复用了请求完全相同的原答。</p>'
            )
        if not result["steps"]:
            page.append("<p>本次没有生成可展开的工步。</p>")
        if result["goal_coverage"]:
            coverage = "、".join(
                f'{esc(g)} {"已达成" if ok else "未达成"}' for g, ok in result["goal_coverage"].items()
            )
            page.append(f"<p>单批目标　{coverage}</p>")

        invalid_ids = r.get("id_hallucinations") or {}
        if "semantic" in r:
            metric = r["semantic"]
            page.append(
                f'<p>归一工步精确率 {percent(metric["step_precision"])}，召回率 {percent(metric["step_recall"])}，'
                f'设备邻接召回 {percent(metric["adjacency_recall"])}，模型在 {r["decision_count"]} 组候选中进行选择。</p>'
            )
        page.append(
            f'<p>原始签名精确率 {percent(r["step_precision"])}，召回率 {percent(r["step_recall"])}'
            f'（匹配 {r["matched"]}，预测 {r["predicted"]}，参考 {r["reference"]}）。'
            f'依赖一致率 {percent(r["dependency_consistency"])}（{r["dependency_pairs"]} 对），'
            f'设备邻接召回 {percent(r["adjacency_recall"])}，非法编号率 {percent(invalid_ids.get("rate"))}。</p>'
        )
        if result.get("pending_geometry"):
            page.append(f'<p>另有 {len(result["pending_geometry"])} 个名义接驳或活动区候选需几何验证。</p>')
        flow = read_json(stage / "flow.json")
        if flow["transport_chains"]:
            page.append("<details><summary>由工步导出的展示线路</summary><ul>")
            for c in flow["transport_chains"]:
                page.append(f'<li>{esc(c["id"])}　{esc(" — ".join(c["devices"]))}</li>')
            page.append("</ul></details>")
        if result["errors"]:
            page.append(
                "<ul>"
                + "".join(
                    f'<li>{esc(e["code"])} · {esc(e["step"] or "")}　{esc(e["detail"])}</li>'
                    for e in result["errors"]
                )
                + "</ul>"
            )
        for name, label in (
            ("intent.json", "订单解析"),
            ("goals.json", "目标"),
            ("candidates.json", "候选转移"),
            ("steps.json", "工步与因果"),
            ("execution.json", "逐批物料记录"),
            ("validation.json", "校验"),
            (f"{sid}-route.json", "阶段二路线"),
            ("result.json", "参考评测"),
            ("flow.json", "物流边"),
            ("device-route.svg", "工步路线图"),
            ("goal-feedback.json", "目标修复反馈"),
        ):
            if (stage / name).is_file():
                page.append(f'<a href="{base}/{name}">{label}</a>　')
        page.append("<details><summary>模型请求、原答和修复反馈</summary>")
        for f in sorted(stage.glob("*/request.json")):
            page.append(f'<a href="{f.relative_to(root).as_posix()}">{esc(f.parent.name)} 请求</a>　')
        for f in sorted(stage.glob("*/attempt-*/response.txt")):
            page.append(f'<a href="{f.relative_to(root).as_posix()}">{esc(f.parent.parent.name)} 原文</a>　')
        for f in sorted(stage.glob("*/attempt-*/receipt.json")):
            page.append(f'<a href="{f.relative_to(root).as_posix()}">{esc(f.parent.parent.name)} 回执</a>　')
        for f in sorted([*stage.glob("check-*.json"), *stage.glob("goal-feedback-*.json")]):
            page.append(f'<a href="{base}/{f.name}">{esc(f.stem)}</a>　')
        page.append("</details></section>")
    (root / "index.html").write_text("\n".join(page) + "\n", encoding="utf-8")
