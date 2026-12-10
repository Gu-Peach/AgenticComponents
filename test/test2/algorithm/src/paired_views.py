"""绘制双输入实验的结果图。根据该组保存的证据，分别呈现最终点表、仅经位置逆解的候选、设备路线或失败状态。"""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from stage1.capture_views import HEIGHT, WIDTH
from stage2.main_route_views import FLOW_COLORS, automatic_flows, check_flows, draw_strokes, wrap
from paired_experiment import OUTPUT, SCENES, SOURCE, TASK_FILES, read_json, save
from dataset_versions import historical_dataset
from stage2.point_views import INK, label_font, render_point_views
from stage1.route_view import write_route
from stage2.views import write_point_views
from stage2.rules.motion.shared_pallet_stop import SortingCell
from artifact_io import fingerprint


LABELS = {"deterministic": "确定性输入", "vague": "模糊输入"}


def device_map(folder, ds, name, variant, status1, status2, plan, review):
    """在初态俯视图上标出已有的设备段。缺少工艺点时，箭头锚定相邻可见设备的标签位置。"""
    with Image.open(ds/"top.png") as im:
        background = im.convert("RGB").crop((0, 0, WIDTH, HEIGHT))
    scene = read_json(ds/"scene.json")
    top = next(v for v in scene["views"] if v["view"] == "top")
    anchors = {v["instance_id"]: v["anchor_px"] for v in top["visible"]}
    routes = plan["routes"] if plan else []
    by_id = {r["id"]: r for r in routes}
    chosen, seen = [], set()
    for key in review.get("device_routes", list(by_id)):
        r = by_id[key]
        if tuple(r["devices"]) not in seen and len(chosen) < 8:
            chosen.append(r)
            seen.add(tuple(r["devices"]))
    strokes = []
    for i, route in enumerate(chosen):
        for a,b in zip(route["devices"], route["devices"][1:]):
            if a in anchors and b in anchors and a != b:
                strokes.append((np.array([anchors[a],anchors[b]], dtype=float), FLOW_COLORS[i%len(FLOW_COLORS)]))
    draw_strokes(background, strokes)
    title = "阶段一候选设备流向" if plan else "本组未取得有效设备路线"
    sheet = Image.new("RGB", (WIDTH+490, HEIGHT+77), "white")
    sheet.paste(background, (0,77))
    draw = ImageDraw.Draw(sheet)
    large, body, small = label_font(25,True), label_font(17), label_font(15)
    draw.text((21,8), name+" · "+title, font=large, fill=INK)
    draw.text((23,47), LABELS[variant]+"　/　俯视　　引线锚定初态图中的可见设备。", font=body, fill=INK)
    x, y = WIDTH+18, 18
    draw.text((x,y), "本组实测", font=large, fill=INK)
    y += 45
    detail = ("第二阶段未产出经校验的最终点表。" if plan else "第一阶段失败，第二阶段缺少有效上游输入。")
    for line in wrap(detail,body,447):
        draw.text((x,y),line,font=body,fill="#a34124")
        y+=25
    if plan:
        y+=9
        for line in wrap(f"图示 {len(chosen)} 条代表设备序列。相邻设备均可见时绘箭头，箭头端点采用设备标签位置。",small,447):
            draw.text((x,y),line,font=small,fill=INK)
            y+=22
    for i, route in enumerate(chosen):
        y+=11
        for line in wrap(route["id"],body,447):
            draw.text((x,y),line,font=body,fill=FLOW_COLORS[i%len(FLOW_COLORS)])
            y+=23
        for line in wrap(" → ".join(route["devices"]),small,447):
            draw.text((x,y),line,font=small,fill=INK)
            y+=21
    output = folder/"views"/("device-flow.png" if plan else "no-route.png")
    output.parent.mkdir(exist_ok=True)
    sheet.save(output)
    return {"image": output.relative_to(folder).as_posix(), "scope": "stage1_only" if plan else "no_route",
            "routes": [r["id"] for r in chosen], "stage1":status1["status"],"stage2":status2["status"]}


def render_case(root, sid, variant):
    """读取一组实验的两阶段状态，选择相应图件，并用 figure.json 记录图片路径和证据范围。"""
    folder, ds, source = root/sid/variant, historical_dataset(sid), SOURCE.parent/sid
    first, second = (read_json(folder/s/"status.json") for s in ("stage1","stage2"))
    review = read_json(folder/"review.json") if (folder/"review.json").is_file() else {}
    manifest = read_json(source/"scene.json")
    plan = None
    if first["status"] == "produced":
        plan = read_json(folder/"stage1"/first["artifact"])
        write_route(folder/"stage1",manifest,plan)
    stage = folder/"stage2"
    if second["status"] == "produced":
        if sid != "S01":
            result = read_json(stage/"result.json")
            spec = automatic_flows(result,plan)
            if "flows" in review:
                if review["result_sha256"] != fingerprint(result) or review["route_sha256"] != fingerprint(plan):
                    raise ValueError("Stale visual selection for " + str(folder))
                spec.update(flows=review["flows"], highlights=review["highlights"], notes=review["notes"])
            check_flows(spec,result,plan)
            write_point_views(stage,source,manifest,result,selection=spec)
        image = {"image":"stage2/views/main-route-top.png", "scope":"candidate_points"}
    elif sid == "S01" and (stage/"candidate-points.json").is_file():
        candidate = read_json(stage/"candidate-points.json")
        intent = read_json(stage/"intent.json")["intent"]
        cell = SortingCell(source,intent,read_json(folder/"input.json"))
        output = stage/"candidate-view"
        output.mkdir(exist_ok=True)
        stop = cell.start + candidate["s_m"]*cell.flow
        render_point_views(output,source,cell,candidate["points"],stop,main_route=True)
        png = output/"views/main-route-top.png"
        with Image.open(png) as im:
            sheet = Image.new("RGB",(im.width,im.height+45),"#fff4dc")
            sheet.paste(im,(0,45))
        caption = ("候选出口与原参考程序不匹配，未执行带点回放"
                   if second.get("error")=="Order outlets differ from the S01 reference replay fixture"
                   else "尚无通过的带点回放回执")
        ImageDraw.Draw(sheet).text((20,7),"位置 IK 候选　·　"+caption,font=label_font(20,True),fill=INK)
        sheet.save(png)
        image = {"image":png.relative_to(folder).as_posix(),"scope":"ik_candidate_only"}
    else:
        image = device_map(folder,ds,manifest["name"],variant,first,second,plan,review)
    save(folder/"figure.json",image)
    print(f"{sid}/{variant} {image['scope']}",flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=OUTPUT)
    parser.add_argument("--scenes",nargs="+",choices=SCENES,default=SCENES)
    parser.add_argument("--variants",nargs="+",choices=TASK_FILES,default=tuple(TASK_FILES))
    args = parser.parse_args()
    for sid in args.scenes:
        for variant in args.variants:
            render_case(args.out,sid,variant)
