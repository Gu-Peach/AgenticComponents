"""从同一份规划及其证据绘制双栏结果图。俯视锚点和遮挡信息仅供离线绘图。"""
from math import atan2, cos, dist, sin
from PIL import Image, ImageDraw

from .capture_views import WIDTH, HEIGHT, label_font


PALETTE = ("#007d72","#b65323","#365fa3","#875499","#6e781c","#b54667")


def arrow(draw, start, end, color, solid):
    """按证据绘制有向线段。图像候选和待核连线用虚线。"""
    length = dist(start,end)
    if length < 9:
        return
    ux, uy = (end[0]-start[0])/length, (end[1]-start[1])/length
    for d in range(0,int(length),int(length)+1 if solid else 16):
        stop = length if solid else min(d+9,length)
        points = [(start[0]+d*ux,start[1]+d*uy),(start[0]+stop*ux,start[1]+stop*uy)]
        draw.line(points,fill="white",width=6)
        draw.line(points,fill=color,width=3)
    x, y = start[0]+.58*length*ux, start[1]+.58*length*uy
    angle = atan2(uy,ux)
    draw.polygon([(x,y), *( (x-13*cos(angle+t),y-13*sin(angle+t)) for t in (-.45,.45))],fill=color)


def wrapped(text, face, width):
    """按实际字体宽度折行，兼容长设备名和中文。"""
    result, line = [], ""
    for char in str(text):
        if line and face.getlength(line+char)>width:
            result.append(line)
            line=""
        line+=char
    return result+[line]


def write_view(folder, dataset, scene, order, plan, check, method):
    """输出俯视布局、流向、工作区与链路表。诊断图保留失败标识和原因。"""
    top, oblique = scene["views"]
    anchors = {v["instance_id"]:tuple(v["anchor_px"]) for v in top["visible"]}
    oblique_only = {v["instance_id"] for v in oblique["visible"]} - set(anchors)
    ink, muted = "#183448", "#536874"
    large, bold, small = label_font(27,True), label_font(18,True), label_font(16)
    errors = check["errors"]
    routes = plan["routes"] if check["route_valid"] else []
    # 诊断图也展示能从原文读取的区、链和交接；红色状态与错误列表保留其未通过的性质。
    route_ids = {r["id"] for r in routes}
    def records(field, required):
        source = plan.get(field, [])
        if not isinstance(source,list):
            return []
        return [row for row in source if isinstance(row,dict) and isinstance(row.get("id"),str)
                and all(isinstance(row.get(k),t) for k,t in required.items())]
    areas = records("work_areas",{"name":str,"device_skills":dict})
    chains = [c for c in records("transport_chains",{"name":str,"route_ids":list})
              if all(isinstance(r,str) and r in route_ids for r in c["route_ids"])]
    links = [link for link in records("links",{"from":str,"to":str,"subject":str,"via":list})
             if all(isinstance(d,str) for d in link["via"])]
    lines=[]
    def line(text, color=ink, face=small):
        lines.extend((item,color,face) for item in wrapped(text,face,562))
    line("订单",ink,bold)
    line(order)
    if errors:
        line("校验反馈", "#ad3630", bold)
        for err in errors[:6]:
            line(err,"#973b36")
        if len(errors)>6:
            line(f"其余 {len(errors)-6} 项见 validation.json",muted)
    for i,area in enumerate(areas):
        line(f"{area['id']}  {area['name']}",PALETTE[i%len(PALETTE)],bold)
        line("  " + " · ".join(area["device_skills"]))
    if chains:
        line("运输链",ink,bold)
        for chain in chains:
            line(f"{chain['id']}  {chain['name']}  ·  " + " / ".join(chain["route_ids"]))
    if links:
        line("交接方向与载荷",ink,bold)
        for link in links:
            line(f"{link['id']}  {link['from']} → {link['to']}  ·  {link['subject']}")
    if not (areas or chains) and routes:
        line("载荷路线",ink,bold)
        for r in routes:
            line(f"{r['id']}  " + " → ".join(r["devices"]))
    used = {d for r in routes for d in r["devices"]}
    if used & oblique_only:
        line("仅斜视图可见  " + "、".join(sorted(used & oblique_only)),muted)
    if used - set(anchors) - oblique_only:
        line("两图均遮挡  " + "、".join(sorted(used - set(anchors) - oblique_only)),muted)
    issues = plan.get("unresolved",[]) if isinstance(plan,dict) else []
    if isinstance(issues,list) and issues:
        line(f"模型标注 {len(issues)} 项待核条件，详见原文", "#9b541a")
    height = max(HEIGHT+110,78+24*len(lines))
    canvas = Image.new("RGB",(WIDTH+620,height),"#ffffff")
    with Image.open(dataset/top["image"]) as bg:
        canvas.paste(bg.crop((0,0,WIDTH,HEIGHT)),(0,64))
    draw=ImageDraw.Draw(canvas)
    name = "工作区与工艺路线" if method=="work-areas" else "设备路线基线"
    draw.text((24,13),f"{scene['scene_id']}   {name}",font=large,fill=ink)
    draw.text((WIDTH-220,20),"候选计划" if not errors else "校验未通过",font=bold,fill="#007569" if not errors else "#ac3634")
    def anchor(x):
        return anchors[x][0], anchors[x][1]+64
    for i, area in enumerate(areas):
        pts=[anchor(k) for k in area["device_skills"] if k in anchors]
        if not pts:
            continue
        color=PALETTE[i%len(PALETTE)]
        xs,ys=zip(*pts)
        box=(max(4,min(xs)-13), max(68,min(ys)-16), min(WIDTH-4,max(xs)+14), min(HEIGHT+58,max(ys)+14))
        draw.rounded_rectangle(box,radius=10,outline=color,width=3)
        draw.text((box[0]+4,box[1]-18),area["id"],font=bold,fill=color,stroke_width=2,stroke_fill="white")
    segments = {r["id"]:r for r in routes}
    declared = {tuple(e["devices"]) for e in check["evidence"] if e["kind"]=="接缝"}
    shown=set()
    def flow(pair,color):
        if tuple(pair) in shown or any(k not in anchors for k in pair):
            return
        shown.add(tuple(pair))
        arrow(draw,anchor(pair[0]),anchor(pair[1]),color,tuple(pair) in declared)
    for i,chain in enumerate(chains):
        for rid in chain["route_ids"]:
            devices=segments[rid]["devices"]
            for pair in zip(devices,devices[1:]):
                flow(pair,PALETTE[i%len(PALETTE)])
    for link in links:
        ds=link["via"]
        if len(ds)==2:
            flow(ds,"#315c86")
        if ds and ds[-1] in anchors:
            x,y=anchor(ds[-1])
            draw.text((x+5,y+4),link["id"],font=small,fill=ink,stroke_width=2,stroke_fill="white")
    for r in routes:
        for pair in zip(r["devices"],r["devices"][1:]):
            flow(pair,"#667786")
    draw.text((24,HEIGHT+76),"实线为引用的输送接缝，虚线为候选流向。标号对应右侧工作区和交接。",font=small,fill=muted)
    draw.line((WIDTH+3,12,WIDTH+3,height-12),fill="#d6e0e3",width=2)
    for i,(content,color,face) in enumerate(lines):
        draw.text((WIDTH+27,25+i*24),content,font=face,fill=color)
    folder.mkdir(parents=True,exist_ok=True)
    canvas.save(folder/"view.png")
