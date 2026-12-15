"""按冻结输入独立核验阶段一服务回执、模型原文、路线投影和图片，并按场景生成结果索引。"""
import argparse
import base64
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from html import escape
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from PIL import Image

from artifact_io import fingerprint, save
from dataset_versions import frozen_dataset
from entity_labels import frozen_labels
from project_paths import SOURCE
from stage1.experiment import WORK_AREA_METHODS as METHODS, WORK_AREA_ROOT as ROOT, PILOT, PILOT_VARIANTS, SCENES, case_path, registry_order
from stage1.planner import CHAIN_METHOD, TASK_FILES, project_scene, read_json
from stage1.validation import inspect_plan, route_projection


def require(ok,message):
    if not ok:
        raise ValueError(message)


def audit(root, *, pilot=False, full=True, inference_only=False):
    """根据冻结副本重建实际消息并比对 SHA；仅通过回执和原文认定是否获得首答。"""
    protocol=read_json(root/"protocol.json")
    chain_run=protocol["schema_version"] in ("transport-chain-experiment/1","transport-chain-experiment/2")
    require(chain_run or protocol["schema_version"] in ("work-area-experiment/1","work-area-experiment/2","work-area-experiment/3"),"协议版本不符")
    if inference_only and not chain_run:
        raise ValueError("离线链路复评需要运输链实验归档")
    examples=protocol.get("example_checks",{})
    if chain_run and not inference_only:
        from stage1.chain_assessment import evaluation_references
        examples=evaluation_references(root,protocol)
        scoring_version=read_json(root/"evaluation.json")["version"]
    files=protocol["files"]
    for name,entries in files.items():
        with ZipFile(root/name) as z:
            require(set(z.namelist())==set(entries),f"快照清单不符 {name}")
            for path,digest in entries.items():
                require(sha256(z.read(path)).hexdigest()==digest,f"快照字节变化 {path}")
    with ZipFile(root/"planner-source.zip") as src:
        registry=json.loads(src.read("experiments/stage1-orders.json"))
        active=CHAIN_METHOD if chain_run else "work-areas"
        # 新实验登记实际使用的文件，较早的协议沿用当时的 SKILL.md。
        skill_file=protocol["methods"][active].get("skill_file",f"docs/skills/plan-{active}/SKILL.md")
        skill=src.read(skill_file).decode("utf-8-sig").replace("\r\n","\n")
        require(skill.split("\n---\n",1)[1].strip()==protocol["methods"][active]["system"],"系统正文与冻结技能不符")
        if chain_run:
            require(json.loads(src.read("experiments/transport-examples.json"))==protocol["example_checks"],"示例对照不符")
    for name,method in protocol["methods"].items():
        require(fingerprint(method["system"])==method["sha256"],f"系统正文指纹失配 {name}")
    wanted = {(s,v,m) for s in PILOT for v in PILOT_VARIANTS for m in METHODS} if pilot or full else set()
    if full and not pilot:
        wanted |= {(s,v,"work-areas") for s in SCENES for v in TASK_FILES}
    if chain_run:
        wanted={(s,v,CHAIN_METHOD) for s,v in protocol["cases"]}
    rows=[]
    with ZipFile(root/"inputs.zip") as inputs:
        for sid in SCENES:
            scene=json.loads(inputs.read(f"{sid}/scene.json"))
            labels=frozen_labels(inputs,sid,scene)
            obs=project_scene(scene)
            pngs={name:inputs.read(f"{sid}/{name}.png") for name in ("top","oblique")}
            for v in registry[sid]:
                for method in ((CHAIN_METHOD,) if chain_run else METHODS):
                    if chain_run and (sid,v,method) not in wanted:
                        continue
                    folder=case_path(root,sid,v,method)
                    stage=folder/"stage1"
                    if not (stage/"status.json").exists():
                        require((sid,v,method) not in wanted,f"缺少首轮终态 {sid}/{v}/{method}")
                        continue
                    if pilot and (sid,v,method) not in wanted:
                        continue
                    row=read_json(stage/"status.json")
                    key=f"{sid}/{v}/{method}"
                    def check(ok,note):
                        require(ok,key+" · "+note)
                    order=read_json(folder/"input.json")
                    entry=registry_order(registry[sid][v],labels)
                    authored=(json.loads(inputs.read(f"{sid}/{TASK_FILES[v]}"))[0] if v in TASK_FILES
                              else {"task_id":f"{sid}-{v}", "instruction":entry["instruction"]})
                    check(order["instruction"]==authored["instruction"] and order["task_id"]==authored["task_id"],"订单失配")
                    check(order["criteria"]==entry["criteria"],"评测登记失配")
                    check((row["scene_id"],row["task_id"],row["variant"],row["method"],row["model"])==
                          (sid,order["task_id"],v,method,protocol["model"]),"身份失配")
                    req=read_json(stage/"request.json")
                    messages=req["messages"]
                    check(len(messages)==2 and messages[0]=={"role":"system","content":protocol["methods"][method]["system"]},"提示词失配")
                    check(req["model"]==protocol["model"] and all(req.get(k)==value for k,value in protocol["options"].items()),"模型参数失配")
                    parts=messages[1]["content"]
                    cue=protocol.get("output_cue")
                    check(messages[1]["role"]=="user" and len(parts)==(6 if cue else 5) and parts[0]["type"]=="text","消息结构失配")
                    if cue:
                        check(parts[-1]=={"type":"text","text":cue},"固定返回格式提示失配")
                    check(json.loads(parts[0]["text"])=={"instruction":order["instruction"],**obs},"观测白名单或订单失配")
                    for i,name in enumerate(("top","oblique")):
                        desc,part=parts[1+i*2:3+i*2]
                        check(desc=={"type":"text","text":name} and part["type"]=="image_file" and
                              part["sha256"]==sha256(pngs[name]).hexdigest(),"图像失配")
                        parts[2+i*2]={"type":"image_url","image_url":{"url":"data:image/png;base64,"+
                                        base64.b64encode(pngs[name]).decode("ascii")}}
                    check(fingerprint(messages)==req["messages_sha256"]==row["messages_sha256"],"实际多模态消息指纹失配")
                    attempts=sorted(stage.glob("attempt-*"),key=lambda p:int(p.name.split("-")[-1]))
                    check(len(attempts)==row["attempts"],"传输尝试数失配")
                    responses=[]
                    receipts=[]
                    for attempt in attempts:
                        receipt=read_json(attempt/"receipt.json")
                        receipts.append(receipt)
                        body=attempt/"response.txt"
                        if body.exists():
                            check(sha256(body.read_bytes()).hexdigest()==receipt["response_sha256"],"原文哈希失配")
                            responses.append((body,receipt))
                    check(len(responses)<=1,"一组出现多份正文")
                    raw=None
                    if responses and not responses[0][1].get("error"):
                        raw=json.loads(responses[0][0].read_text(encoding="utf-8"))
                    if isinstance(raw,dict):
                        envelope=read_json(stage/"plan.json")
                        check({k:v for k,v in envelope.items() if k not in ("schema_version","scene_id","task_id","provenance")}
                              =={k:v for k,v in raw.items() if k not in ("schema_version","scene_id","task_id","provenance")},"完整计划与首答不同")
                        check(envelope["schema_version"]==("transport-chain-plan/1" if chain_run else "work-area-plan/1") and envelope["scene_id"]==sid and envelope["task_id"]==order["task_id"] and
                              envelope["provenance"]=={"source":"model","model":row["model"],"method":method,
                              "messages_sha256":row["messages_sha256"]},"计划来源失配")
                    if inference_only:
                        rows.append({"scene_id":sid,"variant":v,"state":row,"order":order,"answer":raw,
                                     "response_error":receipts[-1].get("error") if receipts else None})
                        continue
                    report=read_json(stage/"validation.json")
                    if chain_run:
                        from stage1.transport import case_reference, downstream_projection, inspect_transport, state_for
                        check(inspect_transport(raw,scene,case_reference(examples,sid,v,labels),evaluation_version=scoring_version)==report,
                              "链路对照无法从首答复现")
                        checker_state=state_for(report)
                        check((row["status"]==checker_state or (not responses and row["status"]=="transport_error")
                               or (raw is None and row["status"]=="interrupted_response")) and
                              row["route_valid"]==report["route_valid"] and row["path_passed"] is report["passed"],
                              "阶段一状态与链路对照不符")
                    elif raw is not None:
                        version=int(protocol["schema_version"].split("/")[-1])
                        check(inspect_plan(raw,scene,method,revision=version)==report,"结构或证据判定无法复现")
                    route_path=stage/f"{sid}-route.json"
                    produced=row["status"]=="produced"
                    if not chain_run:
                        check(produced==(bool(responses) and report["route_valid"] and not report["errors"]),"产出状态失配")
                    exported=(row["status"] in ("produced","awaiting_reference") if chain_run else produced) and report["route_valid"]
                    projection=(downstream_projection(raw) if chain_run else route_projection(raw)) if report["route_valid"] else None
                    check(route_path.exists()==exported,"下游投影状态失配")
                    candidate=stage/"candidate-route.json"
                    if chain_run or protocol["schema_version"]=="work-area-experiment/3":
                        check(candidate.exists()==(report["route_valid"] and not exported),"候选投影状态失配")
                        if candidate.exists():
                            check(read_json(candidate)==projection,"候选投影与首答不同")
                    control=stage/"control-source.json"
                    if control.is_file():
                        reused=read_json(control)
                        check(method=="route-only" and len(responses)==1 and reused["messages_sha256"]==row["messages_sha256"]
                              and reused["response_sha256"]==responses[0][1]["response_sha256"],"基线复用指纹不一致")
                        origin=stage/reused["source"]
                        if origin.is_dir():
                            originals=list(origin.glob("attempt-*/response.txt"))
                            check(len(originals)==1 and originals[0].read_bytes()==responses[0][0].read_bytes()
                                  and read_json(originals[0].parent/"receipt.json")==responses[0][1],"复用基线与来源归档不同")
                    if exported:
                        check(read_json(route_path)==projection and sha256(route_path.read_bytes()).hexdigest()==row["artifact_sha256"],"路线投影失配")
                    if report["route_valid"]:
                        svg=ET.parse(stage/"device-route.svg")
                        check([g.attrib["data-route"] for g in svg.iter() if "data-route" in g.attrib]
                              ==[r["id"] for r in raw["routes"]],"路线图与原文段号不符")
                    with Image.open(stage/"view.png") as pic:
                        check(pic.format=="PNG" and pic.width>1000 and pic.height>700,"快照缺失")
                        pic.verify()
                    rows.append({**row,"relative":folder.relative_to(root).as_posix(),
                                 "raw_received":bool(responses), "complete_answer":bool(responses and
                                  (responses[0][1].get("finish_reason")=="stop" or not responses[0][1].get("error"))),
                                 "request_id":next((r.get("request_id") for r in reversed(receipts) if r.get("request_id")),None),
                                 "elapsed_s":round(sum(r["elapsed_s"] for r in receipts),2),
                                 "routes":len(raw["routes"]) if report["route_valid"] else 0,
                                 "errors":report["errors"],"unresolved":len(raw.get("unresolved",[])) if report["route_valid"] else None})
    return protocol, rows


def render(root, rows):
    """生成场景与方法对照索引，同时列出失败原文、诊断和绘图入口。"""
    if read_json(root/"protocol.json").get("schema_version","").startswith("transport-chain-experiment/"):
        from stage1.chain_report import render as render_chains
        return render_chains(root)
    labels={"deterministic":"原始订单","vague":"目标订单","paraphrase":"等义改写","constraint":"单约束增补"}
    def format_case(r):
        path=r["relative"]+"/stage1"
        state="通过" if r["status"]=="produced" else "仅路线有效" if r["route_valid"] else "路线失败"
        body=next((root/path).glob("attempt-*/response.txt"),None)
        parts=[f"[{state} · {r['routes']} 段]({path}/view.png)",f"[校验]({path}/validation.json)"]
        if (root/path/"plan.json").is_file():
            parts.append(f"[计划]({path}/plan.json)")
        if body:
            parts.append(f"[首答]({body.relative_to(root).as_posix()})")
        return " · ".join(parts)
    official=[r for r in rows if r["method"]=="work-areas" and r["variant"] in TASK_FILES]
    pilot_only=set(r["scene_id"] for r in official)<=set(PILOT)
    pilot=[r for r in rows if r["scene_id"] in PILOT]
    lines=["# 第一阶段工作区规划结果","",
           "模型读取订单原文、同一初态双图、实体能力、载具占用和已声明连接。图和路线投影来自本次服务返回的原文。","",
           f"{'试点中两种数据集订单' if pilot_only else '全量工作区组'}已记录 {len(official)} 份，收到完整首答 {sum(r['complete_answer'] for r in official)} 份，"
           f"路线投影结构有效 {sum(r['route_valid'] for r in official)} 份，完整计划通过校验 {sum(r['status']=='produced' for r in official)} 份。","",
           "点击表中的状态打开场景结果图。每组的 `stage1/plan.json` 保存解析得到的完整对象，"
           "`attempt-*/response.txt` 保存原文。通过校验的组另有可供下游读取的 `Sxx-route.json`。","",
           "| 场景 | 原始订单 | 目标订单 |","| --- | --- | --- |"]
    lines[2:2]=["[打开场景结果图册](index.html)",""]
    for sid in (PILOT if pilot_only else SCENES):
        matches={r["variant"]:r for r in official if r["scene_id"]==sid}
        lines.append("| "+sid+" | "+" | ".join(format_case(matches[v]) if v in matches else "待运行" for v in TASK_FILES)+" |")
    if (root/"实验解读.md").is_file():
        lines[2:2]=["[实验比较与典型失效](实验解读.md) · [逐项订单覆盖](订单覆盖.md)",""]
    lines += ["","## 三场景配对试点","","| 场景 | 订单 | 路线基线 | 工作区方案 |","| --- | --- | --- | --- |"]
    for sid in PILOT:
        for v in PILOT_VARIANTS:
            matches={r["method"]:r for r in pilot if r["scene_id"]==sid and r["variant"]==v}
            lines.append("| "+sid+" | "+labels[v]+" | "+" | ".join(format_case(matches[m]) if m in matches else "待运行" for m in ("route-only","work-areas"))+" |")
    issues=[r for r in rows if r["errors"]]
    lines += ["","## 首答失败与反馈",""]
    for r in issues:
        error=str(r["errors"][0]).replace("\n"," ")
        lines.append(f"- {r['scene_id']} · {labels[r['variant']]} · {r['method']}　{error}。[全部诊断]({r['relative']}/stage1/validation.json)")
    if not issues:
        lines.append("所有已归档首答均通过结构和证据校验。")
    lines+=["","每个通过的路线仍需按订单核对工艺语义。阶段一的视觉接续是候选，阶段二的几何与物理执行需要独立证据。","",
            "[冻结协议](protocol.json) · [输入快照](inputs.zip) · [源码与提示词](planner-source.zip) · [逐组结果](summary.json)"]
    correct_routes = None
    if (root/"order-review.json").is_file():
        correct_routes = write_order_review(root,rows)
        lines+=["","[逐条订单覆盖与试点差异](订单覆盖.md)"]
    if (root/"阶段交接.json").is_file():
        lines+=["","[下游入口离线检查](阶段交接.json)"]
    (root/"README.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    write_gallery(root,official,correct_routes)
    save(root/"summary.json",rows)


def write_gallery(root,official,correct_routes=None):
    """展示每份订单的结果图、完整计划校验状态和逐项审阅通过的工艺路线。"""
    styles="""*{box-sizing:border-box}body{margin:0;background:#f4f7f6;color:#183538;font:16px/1.55 'Microsoft YaHei',system-ui,sans-serif}
    main{max-width:1620px;margin:auto;padding:24px clamp(14px,3vw,46px)}h1{margin:0}h2{margin:24px 0 8px}
    nav{display:flex;flex-wrap:wrap;gap:8px 16px}a{color:#086e68;text-underline-offset:3px}
    .pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}figure{margin:0;background:white;border:1px solid #d5e2df;border-radius:6px;padding:12px;min-width:0}
    figcaption{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:4px 12px;margin-bottom:8px}figure img{width:100%;display:block}
    .order-title{display:inline-flex;flex-wrap:wrap;align-items:center;gap:8px}
    .route-correct{color:#075a3b;background:#e5f5ec;border:1px solid #a7d5ba;border-radius:1em;padding:1px 8px;font-size:.82em;font-weight:600;white-space:nowrap}
    .links{display:flex;gap:12px;flex-wrap:wrap;margin-top:8px}.ok{color:#087367}.err{color:#9e392c}@media(max-width:820px){.pair{grid-template-columns:1fr}}"""
    scenes=sorted({r["scene_id"] for r in official})
    overview = f'{len(scenes)} 个场景 · {len(official)} 份订单 · {sum(r["status"]=="produced" for r in official)} 份完整计划通过校验'
    if correct_routes is not None:
        count = sum(r["relative"] in correct_routes for r in official)
        overview += f" · {count} 份工艺路线经订单审阅判为正确"
    html=['<!DOCTYPE html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">',
          '<title>第一阶段工作区与工艺路线</title><style>'+styles+'</style><main><h1>第一阶段工作区与工艺路线</h1>',
          f'<p>{overview}</p><nav>',
          " ".join(f'<a href="#{s}">{s}</a>' for s in scenes),"</nav>"]
    for sid in scenes:
        html.append(f'<section id="{sid}"><h2>{sid}</h2><div class="pair">')
        for r in (r for r in official if r["scene_id"]==sid):
            path=r["relative"]+"/stage1"
            label="原始订单" if r["variant"]=="deterministic" else "目标订单"
            passed=r["status"]=="produced"
            state="完整计划通过" if passed else ("路线可读，完整计划未通过" if r["route_valid"] else "路线校验失败")
            badge = ""
            if correct_routes and r["relative"] in correct_routes:
                badge = '<span class="route-correct" title="本单每项工艺要求均经逐项审阅，并有对应的载荷、路线段和依赖。">工艺路线正确</span>'
            html.append(f'<figure><figcaption><span class="order-title"><strong>{label}</strong>{badge}</span>'
                        f'<span class="{"ok" if passed else "err"}">{state}</span></figcaption>')
            html.append(f'<a href="{path}/view.png"><img loading="lazy" alt="{sid} {label}工作区与路线" src="{path}/view.png"></a><div class="links">')
            files=[("校验反馈","validation.json"),("原始计划","plan.json"),("分段路线图","device-route.svg")]
            files+= [("模型首答",str(p.relative_to(root/path).as_posix())) for p in (root/path).glob("attempt-*/response.txt")]
            html.extend(f'<a href="{path}/{escape(name)}">{caption}</a>' for caption,name in files if (root/path/name).exists())
            html.append("</div></figure>")
        html.append("</div></section>")
    (root/"index.html").write_text("\n".join([*html,"</main></html>"]),encoding="utf-8")


def write_order_review(root,rows):
    """复核回答哈希、条件与段号，返回所有订单条件均有路线证据的案例。"""
    grades=read_json(root/"order-review.json")
    correct_routes = set()
    counts=Counter()
    content=[]
    for row in rows:
        path=row["relative"]
        folder=root/path
        order=read_json(folder/"input.json")
        entry=grades["cases"][path]
        responses=list((folder/"stage1").glob("attempt-*/response.txt"))
        require(entry["response_sha256"]==(sha256(responses[0].read_bytes()).hexdigest() if responses else None),
                f"语义审阅对应的原文变化 {path}")
        content+=["",f"### {row['scene_id']} · {row['variant']} · {row['method']}","",
                  order["instruction"],"",entry["note"],""]
        require(len(entry["criteria"])==len(order["criteria"]),f"评测条件数失配 {path}")
        ids=set()
        if row["route_valid"]:
            ids={r["id"] for r in read_json(folder/"stage1/plan.json")["routes"]}
        for expected,item in zip(order["criteria"],entry["criteria"]):
            require(item["criterion"]==expected and set(item["route_ids"])<=ids,f"语义审阅引用无效 {path}")
            counted=row["method"]=="work-areas" and row["variant"] in TASK_FILES
            if counted:
                counts[item["status"]]+=1
            refs="、".join(item["route_ids"])
            content.append(f"- {expected}　**{item['status']}**"+(f"　{refs}" if refs else ""))
        criteria = entry["criteria"]
        if row["route_valid"] and criteria and all(
            item["status"] == "有对应载荷和依赖" and item["route_ids"] for item in criteria
        ):
            correct_routes.add(path)
        content+=["",f"[结果图]({path}/stage1/view.png) · [校验记录]({path}/stage1/validation.json)"]
    head=["# 第一阶段订单覆盖","",
          "由 Codex 在推理后按预先登记的各单条件逐项审阅，依据是原始路线的载荷、设备、前序及待核说明。可读路线可参加语义审阅，即使工作区或交接校验失败。缺少有效路线的组单列。","",
          "两种数据集订单的工作区组共 "+str(sum(counts.values()))+" 项。"+"，".join(f"{k} {n} 项" for k,n in counts.items())+"。",
          "判定针对纸面规划，现场可达性、工艺反馈与物理交付另需验证。"]
    (root/"订单覆盖.md").write_text("\n".join(head+content)+"\n",encoding="utf-8")
    return correct_routes


def check_handoff(root,rows):
    """实际调用下游的输入组装函数，记录能否读入。此处只组装请求，不发送、不求点。"""
    from stage2.catalog_points import make_experiment
    from stage2.intent import instruction_request
    output={}
    for row in rows:
        folder=root/row["relative"]
        if row["status"]!="produced":
            output[row["relative"]]={"state":"上游完整计划未通过","route_structure_valid":row["route_valid"]}
            continue
        sid=row["scene_id"]
        ds=frozen_dataset(root,sid)
        order=read_json(folder/"input.json")
        task={k:order[k] for k in ("scene_id","task_id","instruction")}
        route=read_json(folder/"stage1"/f"{sid}-route.json")
        try:
            if sid=="S01":
                payload=instruction_request(read_json(ds/"scene.json"),task["instruction"],route,row["model"])
                obs=json.loads(payload["messages"][1]["content"])
            else:
                _,_,_,_,_,obs,_=make_experiment(ds,SOURCE.parent/sid,task,folder,None)
            require(obs["route"]==route and obs["task"]==order["instruction"],"下游输入不一致")
            record={"state":"已读入原文与投影","route_ids":[r["id"] for r in route["routes"]]}
            if sid=="S01":
                scene=read_json(ds/"scene.json")
                supply={e["source_device"] for e in scene["environment"] if e["kind"]=="finite_loaded_carrier_supply"}
                joined={(link[a]["instanceId"],link[b]["instanceId"]) for link in scene["connections"]
                        for a,b in (("a","b"),("b","a")) if link[a]["role"]==link[b]["role"]=="conveyor_end"}
                triple=any(len(p)==3 and p[0] in supply and tuple(p[1:]) in joined for p in (r["devices"] for r in route["routes"]))
                record["shared_stop_inbound"]=("可识别完整来料段，类别分支和几何仍需验证" if triple else
                                              "共享停位适配受阻：缺少同段的供料设备及两段相接输送带")
            output[row["relative"]]=record
        except (KeyError,TypeError,ValueError,OSError) as exc:
            output[row["relative"]]={"state":"下游输入阻塞","error":str(exc)}
    save(root/"阶段交接.json",output)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=ROOT)
    parser.add_argument("--pilot",action="store_true")
    parser.add_argument("--partial",action="store_true")
    parser.add_argument("--report",action="store_true")
    parser.add_argument("--handoff",action="store_true",help="离线检查下游能否读入成功组的路线")
    args=parser.parse_args()
    _,rows=audit(args.out,pilot=args.pilot,full=not args.partial)
    if args.handoff:
        check_handoff(args.out,rows)
    if args.report:
        render(args.out,rows)
    print(f"核验 {len(rows)} 份记录",dict(Counter(r["status"] for r in rows)))


if __name__=="__main__":
    main()
