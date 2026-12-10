"""展示第一阶段逻辑链及预期对照。图上的设备锚点仅用于排版。"""
from collections import Counter
from html import escape

from PIL import Image, ImageDraw

from artifact_io import save
from .capture_views import WIDTH, HEIGHT, label_font
from .chain_review import applicable_review, read_case_reviews
from .plan_view import wrapped
from .prepare_scene import read_json


PALETTE=("#007c73","#ad5921","#78549b","#2c709c","#855b31")
LABELS={True:"链路通过",False:"链路未通过",None:"待预期对照"}


def tier(chain):
    depth=chain.get("depth")
    return "未挂接" if depth is None else "主线" if depth==0 else "支线" if depth==1 else f"副支线（{depth}级）"


def binding(link):
    return f"{link['anchor']} — {link['to']}（父线 {link['from']}）"


def example_text(spec):
    if "required_paths" in spec:
        return "，".join(" — ".join(path) for path in spec["required_paths"])
    lines=["主线 " + " — ".join(spec["main"])]
    for b in spec["bindings"]:
        child=b.get("line") or " — ".join(b["devices"])
        extra=" 或 "+" / ".join(" — ".join(path) for path in b["also_devices"]) if b.get("also_devices") else ""
        lines.append(f"{b['at']} — {child}{extra}")
    return "；".join(lines)


def supply_note(comparison):
    """把本次主线匹配实际采用的供料声明展示在判定旁边。"""
    if comparison:
        for item in comparison["checks"]:
            if "supply_endpoint" in item:
                feed=item["supply_endpoint"]
                return f"现场登记 {feed['source_device']} 向 {feed['target']} 供料。主线可包含或省略此供料端。"
    return ""


def write_view(folder,top_image,scene,order,check):
    """在原俯视图叠加线内相邻关系与父线挂点，侧栏给出与网页一致的阶段一判定。"""
    anchors={r["instance_id"]:(r["anchor_px"][0],r["anchor_px"][1]+64) for r in scene["views"][0]["visible"]}
    chains,links=check["transport_chains"],check["links"]
    text_font,head=label_font(16),label_font(18,True)
    ink="#183448"
    verdict=LABELS[check["passed"]]
    verdict_color={True:"#08705f",False:"#a33831",None:"#866014"}[check["passed"]]
    lines=[]
    def line(value,color=ink,font=text_font):
        lines.extend((s,color,font) for s in wrapped(str(value),font,555))
    line("订单需求",ink,head)
    line(order)
    line("运输链",ink,head)
    colors={}
    for i,c in enumerate(chains):
        colors[c["id"]]="#174c78" if c["role"]=="main" else PALETTE[i%len(PALETTE)]
        line(f"{tier(c)}  {c['id']}   "+" — ".join(c["devices"]),colors[c["id"]],head)
    if not chains:
        line("没有可读取的运输链")
    line("支线挂点",ink,head)
    for link in links:
        line(binding(link))
    if not links:
        line("无已识别挂点")
    line(verdict,verdict_color,head)
    if check["errors"]:
        for msg in check["errors"][:6]:
            line(msg,verdict_color)
        if len(check["errors"])>6:
            line(f"其余 {len(check['errors'])-6} 项见结果页")
    elif check["passed"]:
        line("主线、预期支线和挂点均匹配")
    elif check["expected_check"] and check["expected_check"].get("mode")=="necessary":
        line("所查必经链段均出现，完整线路仍待对照")
    else:
        line("链路结构可读，尚无该订单的预期线路")
    note=supply_note(check["expected_check"])
    if note:
        line(note)
    height=max(HEIGHT+110,75+len(lines)*25)
    canvas=Image.new("RGB",(WIDTH+605,height),"white")
    with Image.open(top_image) as img:
        canvas.paste(img.crop((0,0,WIDTH,HEIGHT)),(0,64))
    draw=ImageDraw.Draw(canvas)
    draw.text((23,12),scene["scene_id"]+"  工艺路径与运输链",font=label_font(28,True),fill=ink)
    draw.text((WIDTH-175,21),verdict,font=head,fill=verdict_color)
    labels=[]
    def tag(x,y,value,color):
        w=max(26,int(head.getlength(value))+8)
        for dy in (-22,6,-47,30,-70):
            left,top=max(2,min(WIDTH-w-2,x+4)),max(65,min(HEIGHT+36,y+dy))
            box=(left,top,left+w,top+23)
            if not any(box[0]<p[2] and box[2]>p[0] and box[1]<p[3] and box[3]>p[1] for p in labels):
                labels.append(box)
                draw.rounded_rectangle(box,4,fill="white",outline=color)
                draw.text((left+4,top-1),value,font=head,fill=color)
                break
    for c in chains:
        for a,b in zip(c["devices"],c["devices"][1:]):
            if a in anchors and b in anchors:
                points=[anchors[a],anchors[b]]
                draw.line(points,fill="white",width=6)
                draw.line(points,fill=colors[c["id"]],width=3)
    for j in links:
        if j["anchor"] not in anchors:
            continue
        x,y=anchors[j["anchor"]]
        if len(j["via"])==2 and j["via"][1] in anchors:
            u,v=anchors[j["via"][1]]
            steps=max(1,int(((u-x)**2+(v-y)**2)**.5/12))
            for i in range(0,steps,2):
                end=min(i+1,steps)
                draw.line([(x+(u-x)*i/steps,y+(v-y)*i/steps),(x+(u-x)*end/steps,y+(v-y)*end/steps)],fill="#536575",width=3)
        tag(x,y,f"{j['anchor']}–{j['to']}","#475766")
    for c in chains:
        visible=[anchors[d] for d in c["devices"] if d in anchors]
        if visible:
            tag(*visible[len(visible)//2],c["id"],colors[c["id"]])
    draw.text((20,HEIGHT+75),"彩色线表示设备邻接顺序，挂点标签表示父线设备与子线的绑定。",font=text_font,fill="#455b67")
    draw.line((WIDTH+2,8,WIDTH+2,height-10),fill="#d7e3e4",width=2)
    for i,(s,color,font) in enumerate(lines):
        draw.text((WIDTH+22,22+i*25),s,font=font,fill=color)
    folder.mkdir(parents=True,exist_ok=True)
    canvas.save(folder/"view.png")


def collect_results(root):
    """阶段一结论直接来自链路校验，订单原文和工艺段供查阅。"""
    results=[]
    reviews=read_case_reviews(root)
    for sid,variant in read_json(root/"protocol.json")["cases"]:
        relative=f"{sid}/{variant}"
        folder=root/relative
        stage=folder/"stage1"
        if not (stage/"validation.json").is_file():
            continue
        order=read_json(folder/"input.json")
        check=read_json(stage/"validation.json")
        state=read_json(stage/"status.json")
        plan=read_json(stage/"plan.json") if (stage/"plan.json").is_file() else {}
        results.append({"scene_id":sid,"variant":variant,"relative":relative,"method":state["method"],
                        "evaluation_version":check["evaluation_version"],"instruction":order["instruction"],
                        "requirements":order["criteria"],"selected_devices":check["selected_devices"],
                        "transport_chains":check["transport_chains"],"links":check["links"],
                        "routes":plan.get("routes",[]),"unresolved":plan.get("unresolved",[]),
                        "structure_valid":check["structure_valid"],"topology_passed":check["passed"],
                        "stage2_projection_valid":check["route_valid"],
                        "example_check":check["expected_check"],"passed":check["passed"],
                        "failure_reasons":check["errors"],"source_status":state["status"]})
        review=applicable_review(reviews,relative,check["expected_check"])
        if review:
            results[-1]["case_review"]=review
    return results


def render(root):
    """发布每场 JSON、图册和索引，已匹配、明确错误与缺少预期各自计数。"""
    rows=collect_results(root)
    count=Counter(r["passed"] for r in rows)
    enc=lambda v:escape(str(v))
    css="""*{box-sizing:border-box}body{margin:0;background:#f3f6f5;color:#17313c;font:15px/1.55 'Microsoft YaHei',system-ui,sans-serif}
    main{max-width:1530px;margin:auto;padding:24px clamp(14px,3vw,46px)}h1,h2{margin:0}h3{margin:12px 0 4px;font-size:16px}
    nav,.downloads,header{display:flex;align-items:center;flex-wrap:wrap;gap:8px 14px}a{color:#096d69}
    section{background:white;border:1px solid #cbdcda;border-radius:8px;margin:18px 0;padding:18px}
    .good,.bad,.wait{border-radius:1em;padding:2px 11px;font-weight:600}.good{background:#e1f2e9;color:#105b40}.bad{background:#fce9e5;color:#982e24}.wait{background:#fff0ca;color:#764a12}
    .columns{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:20px}.panel{min-width:0}figure{margin:10px 0}img{width:100%;display:block}
    p,ul{margin:6px 0}ul{padding-left:22px}li,td{overflow-wrap:anywhere}table{border-collapse:collapse;width:100%;font-size:14px}td,th{border-bottom:1px solid #e1e9e9;padding:5px;text-align:left}small{color:#4c6068}
    @media(max-width:920px){.columns{grid-template-columns:1fr}main{padding:14px}section{padding:12px}}"""
    totals=f"{len(rows)} 份订单 · 链路通过 {count[True]} · 未通过 {count[False]} · 待预期对照 {count[None]}"
    html=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
          '<title>第一阶段工艺路径与运输链</title><style>'+css+'</style><main><h1>第一阶段工艺路径与运输链</h1>',
          '<p>'+totals+'</p><p><small>模型给出线路。通过标签由程序逐项比较主线、支线设备及挂点与登记的预期生成。具体工艺落点由第二阶段求解。</small></p><nav>']
    has_review=any("case_review" in r for r in rows)
    if has_review:
        html.append('<a href="逐场链路复核.md">逐场复核总表</a>')
    html += [f'<a href="#{r["scene_id"]}-{r["variant"]}">{r["scene_id"]}</a>' for r in rows]
    html.append("</nav>")
    md=["# 第一阶段链路对照","","[打开结果图册](index.html) · [判定口径与已登记示例](示例与实验说明.md)","",totals,"",
        "| 场景与订单 | 链路判定 | 主线 | 支线挂点 | 结果 |","| --- | --- | --- | --- | --- |"]
    guide=["# 第一阶段判定口径与已登记示例","","模型生成设备链，项目维护者登记预期，确定性程序生成判定。主线仅相差一个已登记的供料端且接收设备和其余线路均匹配时，两种写法等价。程序逐条核对支线设备与父线挂点。","",
           totals,"","只有登记了预期且链路匹配的订单才计入通过。线路中的非设备、独立支线重复使用设备、挂点引用错误或挂接成环可直接判为链路错误。缺少预期、结构可读的订单记为待对照。","",
           "本页使用归档的模型首答。推理协议、实际请求和服务回执可追溯至原采集，当前评测版本和对照表见 [evaluation.json](evaluation.json)。","",
           "| 订单 | 登记预期 | 模型主线与支线 | 实际挂点 | 判定 |","| --- | --- | --- | --- | --- |"]
    review_table=["# 逐场链路复核","",totals,"",
                  "Codex 逐场读取冻结双图、订单、模型首答和已发布的工艺。S01、S02 沿用已确认的口径，其余场景据工艺和任务书在推理后登记对照。用必经接续可以定位路径反例。要确认通过，还需完整线路与挂点对照。","",
                  "[来源版本及文件指纹](review-evidence/manifest.json) · [绑定首答哈希的复核记录](case-reviews.json) · [结果图册](index.html)","",
                  "| 场景 | 复核结论 | 决定性依据 | 现场与工艺出处 |","| --- | --- | --- | --- |"]
    for r in rows:
        rel=r["relative"]; base=rel+"/stage1/"; stage=root/base
        save(stage/"result.json",r)
        verdict=LABELS[r["passed"]]
        style={True:"good",False:"bad",None:"wait"}[r["passed"]]
        name=r["scene_id"]+" · "+("原始订单" if r["variant"]=="deterministic" else "目标订单")
        html.extend([f'<section id="{r["scene_id"]}-{r["variant"]}"><header><h2>{enc(name)}</h2><span class="{style}">{verdict}</span></header>',
                     '<p><b>订单需求</b>　'+enc(r["instruction"])+'</p><div class="columns"><div class="panel">',
                     f'<figure><a href="{base}view.png"><img loading="lazy" alt="{enc(name)}链路图" src="{base}view.png"></a></figure><div class="downloads">'])
        for caption,path in [("线表与判定","result.json"),("逻辑链路校验","validation.json"),("模型计划","plan.json"),("实际请求","request.json")]:
            if (stage/path).is_file():
                html.append(f'<a href="{base}{path}">{caption}</a>')
        for f in stage.glob("attempt-*/response.txt"):
            html.append(f'<a href="{base}{f.parent.name}/response.txt">模型首答</a>')
        html.append('</div></div><div class="panel"><h3>运输链</h3><table><tr><th>层级</th><th>编号</th><th>设备序列</th></tr>')
        for c in r["transport_chains"]:
            html.append(f'<tr><td>{enc(tier(c))}</td><td>{enc(c["id"])}</td><td>{enc(" — ".join(c["devices"]))}</td></tr>')
        if not r["transport_chains"]: html.append('<tr><td colspan="3">无可读线路</td></tr>')
        html.append("</table><h3>支线挂点</h3><ul>")
        html.extend(['<li>'+enc(binding(j))+'</li>' for j in r["links"]] or ["<li>无已识别挂点</li>"])
        html.append('</ul>')
        comp=r["example_check"]
        if comp:
            title="必经接续" if comp.get("mode")=="necessary" else "预期链路"
            html.append('<p><b>'+title+'</b>　'+enc(example_text(comp["expected"]))+'</p>')
            note=supply_note(comp)
            if note:
                html.append('<p><b>供料端对照</b>　'+enc(note)+'</p>')
            actual="；".join(c["id"]+" = "+" — ".join(c["devices"]) for c in r["transport_chains"])
            guide.append(f'| [{name}]({base}result.json) | {example_text(comp["expected"])} | {actual} | '+ "、".join(binding(j) for j in r["links"])+f' | {verdict} {note} |')
        if r["failure_reasons"]:
            html.append("<h3>未通过原因</h3><ul>")
            html.extend('<li>'+enc(s)+'</li>' for s in r["failure_reasons"])
            html.append("</ul>")
        elif r["passed"]:
            html.append("<p><b>对照结果</b>　主线、预期支线及全部挂点均匹配。</p>")
        elif comp and comp.get("mode")=="necessary":
            html.append("<p><b>对照状态</b>　必经接续均出现，完整主支线仍待对照。</p>")
        else:
            html.append("<p><b>对照状态</b>　线路结构可读，尚未登记该订单的预期主支线与挂点。</p>")
        review=r.get("case_review")
        if review:
            conclusion=LABELS[review["passed"]]
            html.append('<h3>逐场复核 · '+enc(review["reviewer"])+'</h3><p>'+enc(review["note"])+'</p>')
            if review["passed"] is not r["passed"]:
                html.append('<p>独立复核结论：'+enc(conclusion)+'。程序判定：'+enc(verdict)+'。</p>')
            html.append('<details><summary>查看发布工艺依据</summary><p>'+enc(comp["expected"]["basis"]["description"])+'</p><ul>')
            for source in review["sources"]:
                label=f'{source["name"]} 第 {source["line"]} 行'
                html.append('<li><a href="'+enc(source["path"])+'">'+enc(label)+'</a>　<code>'+enc(source["text"])+'</code></li>')
            html.append('</ul></details>')
            source_refs=" · ".join(f'[{s["name"]} 第 {s["line"]} 行]({s["path"]})' for s in review["sources"])
            review_table.append(f'| [{name}]({base}result.json) | {conclusion} | {review["note"]} | {source_refs} |')
        html.append("</div></div></section>")
        main=next((" — ".join(c["devices"]) for c in r["transport_chains"] if c["role"]=="main"),"—")
        md.append(f"| {name} | {verdict} | {main} | "+ "、".join(binding(j) for j in r["links"])+f" | [详情]({base}result.json) · [图]({base}view.png) |")
    if has_review:
        md[2]+=" · [逐场链路复核](逐场链路复核.md)"
        (root/"逐场链路复核.md").write_text("\n".join(review_table)+"\n",encoding="utf-8")
    (root/"index.html").write_text("\n".join([*html,"</main></html>"]),encoding="utf-8")
    (root/"README.md").write_text("\n".join(md)+"\n",encoding="utf-8")
    (root/"示例与实验说明.md").write_text("\n".join(guide)+"\n",encoding="utf-8")
    save(root/"summary.json",rows)
    return rows
