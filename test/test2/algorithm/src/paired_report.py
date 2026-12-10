"""离线核验双输入实验。用数据集重建请求并对照模型原文，复算工艺点或校验失败原因，再汇总每组证据。"""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
from zipfile import ZipFile

from PIL import Image
from stage2.catalog_points import SYSTEM as POINT_SYSTEM, make_experiment, plan_points, resolve
from paired_experiment import MODEL_OPTIONS, OUTPUT, SCENES, compact_request, sha
from artifact_io import fingerprint, save
from dataset_versions import historical_dataset
from project_paths import ALGORITHM, SOURCE
from stage1.prepare_scene import read_json
from paired_views import LABELS
from stage2.main_route_views import check_flows
from stage2.rules.motion.shared_pallet_stop import SortingCell
from stage1.legacy import TASK_FILES, make_request
from stage1.route_schema import validate, validate_device_route
from stage2.intent import check_intent, intent_request
from verify_catalog import order_point_coverage, same_value


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_rejection(check, raw, state):
    """将已归档的模型原文再次送入校验器，核对异常类型与错误消息。"""
    try:
        check(json.loads(raw))
    except (ValueError, KeyError, TypeError) as exc:
        require(str(exc)==state["error"] and type(exc).__name__==state["error_type"],
                "Offline validation failure differs from recorded error")
    else:
        raise ValueError("Recorded rejection cannot be reproduced")


def check_call(stage, payload, ds, status, image_scheme):
    """重建归档格式的请求，核对尝试记录、原文哈希及传输重试条件，返回已保存的回答。"""
    require(read_json(stage/"request.json") == compact_request({**payload, **MODEL_OPTIONS},ds,stage,image_scheme=image_scheme),
            f"{stage}: stored prompt differs from the reconstructed input")
    content = None
    for i in range(1,status["attempts"]+1):
        attempt = stage/f"attempt-{i}"
        receipt = read_json(attempt/"receipt.json")
        raw = attempt/"response.txt"
        if raw.is_file():
            require(sha(raw)==receipt["response_sha256"], f"{raw}: response archive changed")
            content = raw.read_text(encoding="utf-8")
        if i < status["attempts"]:
            require("error" in receipt and not raw.exists(), f"{attempt}: unexpected content retry")
    return content


def audit(root, sid, variant, frozen):
    """核对单组订单的身份、阶段依赖、原始回答、点表和回放来源，再统计参考订单的具名点覆盖。"""
    ds, source = historical_dataset(sid), SOURCE.parent/sid
    image_scheme = frozen.get("source_input_scheme", "historical")
    folder = root/sid/variant
    task, = read_json(ds/TASK_FILES[variant])
    require(read_json(folder/"input.json")==task, "Archived order mismatch")
    s1,s2 = (read_json(folder/k/"status.json") for k in ("stage1","stage2"))
    for name, state in (("stage1",s1),("stage2",s2)):
        require((state["scene_id"],state["variant"],state["task_id"],state["stage"],state["model"]) ==
                (sid,variant,task["task_id"],name,frozen["model"]), f"{folder}: mismatched run identity")
    scene, req = make_request(ds,task["task_id"],frozen["model"],variant=variant)
    raw = check_call(folder/"stage1",req,ds,s1,image_scheme)
    plan = None
    route_file = folder/"stage1"/f"{sid}-route.json"
    if s1["status"]=="produced":
        plan = read_json(route_file)
        require(json.loads(raw)==plan and sha(route_file)==s1["artifact_sha256"], "Route differs from model output")
        validate(plan,scene,fixtures=False)
    else:
        require(not route_file.exists() and s2["status"]=="blocked_by_stage1" and s2["attempts"]==0
                and not (folder/"stage2/request.json").exists(), "Broken upstream failure propagation")
        if s1["phase"]=="validation":
            verify_rejection(lambda data: validate_device_route(data,scene,fixtures=False),raw,s1)
    if variant=="deterministic":
        baseline=read_json(ALGORITHM/"results"/sid/"stage1/run.json")
        require(fingerprint(req["messages"])==baseline["messages_sha256"], "Original deterministic input changed")
    points, segments = [], []
    stage = folder/"stage2"
    if plan and (stage/"request.json").is_file():
        if sid=="S01":
            request = intent_request(scene,task,plan,False,frozen["model"])
            def check_points(obj):
                check_intent(obj,scene,task,plan)
        else:
            _, _, catalog, groups, _, observation, _ = make_experiment(ds,source,task,folder,variant)
            request = {"model":frozen["model"],"messages":[{"role":"system","content":POINT_SYSTEM},
                       {"role":"user","content":json.dumps(observation,ensure_ascii=False)}]}
            def check_points(obj):
                resolve(plan,catalog,groups,obj)
        raw = check_call(stage,request,ds,s2,image_scheme)
        if s2["status"]=="failed" and s2["phase"]=="validation":
            verify_rejection(check_points,raw,s2)
        if (stage/"intent.json").is_file():
            intent = read_json(stage/"intent.json")
            require(json.loads(raw)==intent["intent"], "Point intent differs from the model response")
    require((stage/"result.json").is_file() == (s2["status"]=="produced"), "Point result/status mismatch")
    if s2["status"]=="produced":
        require(sha(stage/"result.json")==s2["artifact_sha256"],"Point artifact hash mismatch")
        data = read_json(stage/"result.json")
        require(data["scene_id"]==sid and data["task_id"]==task["task_id"],"Point result belongs to another case")
        points,segments = data["points"],data.get("segments",[])
        if sid=="S01":
            check_intent(intent["intent"],scene,task,plan)
            require(same_value(points,SortingCell(source,intent["intent"],task).process_points(data["s_m"])),
                    "Shared-stop point recomputation differs")
            require(read_json(stage/"replays.json")[-1]["passed"],"Missing successful target-injected replay")
        else:
            def compare(path, value):
                require(same_value(read_json(path),value), f"{path}: offline point recomputation differs")
            plan_points(ds,source,task,folder,None,None,compare,stage/"intent.json",variant=variant)
    candidate = stage/"candidate-points.json"
    if candidate.is_file():
        c = read_json(candidate)
        cell = SortingCell(source,intent["intent"],task)
        require(same_value(c["points"],cell.process_points(c["s_m"])), "IK candidate changed")
        if s2.get("error")=="Order outlets differ from the S01 reference replay fixture":
            deliveries=next(g["items"] for g in read_json(source/"task-spec.json")["all"]
                            if g["kind"]=="category_deliveries")
            outlets={b["category"]:b["deliver"] for b in intent["intent"]["branches"]}
            require(any(r["target"]!=outlets[r["category"]] for r in deliveries),
                    "The recorded incompatibility with the reference outlets cannot be reproduced")
    ref = read_json(root/sid/"reference/reference-replay.json")
    bundle = read_json(source/".generated/scene.bundle.json")
    require(ref["source_hashes"]==bundle["source_hashes"] and ref["model_sha256"]==bundle["model_sha256"],
            "Reference replay and source versions differ")
    known, = read_json(ds/"tasks.json")
    total,missing = order_point_coverage(known["requirements"],bundle["devices"],points)
    used = {d for r in plan["routes"] for d in r["devices"]} if plan else set()
    reference_actors = {c["device"] for c in bundle["calls"]}
    figure = read_json(folder/"figure.json")
    with Image.open(folder/figure["image"]) as im:
        require(im.format=="PNG", "Expected PNG diagram")
        im.verify()
    if figure["scope"]=="candidate_points":
        require(s2["status"]=="produced","Unvalidated point table advertised as a final figure")
        if sid!="S01":
            spec=read_json(stage/"main-route.json")
            require(spec["result_sha256"]==fingerprint(data) and spec["route_sha256"]==fingerprint(plan),
                    "Figure selection belongs to another input")
            check_flows(spec,data,plan)
    elif figure["scope"]=="ik_candidate_only":
        require(candidate.is_file() and s2["status"]=="failed","Invalid partial IK evidence")
    elif figure["scope"]=="stage1_only":
        require(plan and s2["status"]=="failed" and set(figure["routes"])<={r["id"] for r in plan["routes"]},
                "Device diagram does not match the actual route")
    else:
        require(figure["scope"]=="no_route" and plan is None,"Invalid failure illustration")
    review_file = folder/"review.json"
    review = read_json(review_file) if review_file.is_file() else {}
    review.setdefault("stage1_comment", f"模型返回 {len(plan['routes'])} 条结构有效的候选设备段。" if plan else
                      "第一阶段没有取得符合路线格式的回答，详见服务回执和错误。")
    review.setdefault("stage2_comment", f"本组几何规则解析出 {len(points)} 条点记录。" if s2["status"]=="produced"
                      else "本组未取得最终点表，已保留上游状态及可用的中间证据。")
    return {"scene":sid,"variant":variant,"stage1":s1,"stage2":s2,"instruction":task["instruction"],
            "route_segments":len(plan["routes"]) if plan else None,"points":len(points) if s2["status"]=="produced" else None,
            "ik_candidate_points":len(c["points"]) if candidate.is_file() else None,
            "route_unresolved":plan.get("unresolved",[]) if plan else [],
            "point_unresolved":{s["route"]:s["unresolved"] for s in segments if s["unresolved"]},
            "reference_location_count":total,"missing_reference_locations":missing if s2["status"]=="produced" else None,
            "missing_reference_actors":sorted(reference_actors-used) if plan else None,
            "reference_status":ref["status"],"reference_error":ref["error"],"figure":figure,"review":review}


def case_page(root,row):
    """根据核验记录写出单组反馈页，链接该组请求、模型原文、失败诊断和图件。"""
    sid,variant = row["scene"],row["variant"]
    folder=root/sid/variant
    img=row["figure"]["image"]
    detail=[f"# {sid} · {LABELS[variant]}","","[成对实验总表](../../README.md) · [输入原文](input.json) · "
            "[参考程序回执](../reference/reference-replay.json)","",row["instruction"],"",
            f"[打开本组图]({img})","",f"![{sid} {LABELS[variant]}]({img})","","## 第一阶段","",
            row["review"]["stage1_comment"],""]
    for st in ("stage1","stage2"):
        state=row[st]
        if st=="stage2":
            detail+=["## 第二阶段","",row["review"]["stage2_comment"],""]
        links=[f"[运行状态]({st}/status.json)"]
        if (folder/st/"request.json").is_file():links.append(f"[实际请求]({st}/request.json)")
        for i in range(1,state["attempts"]+1):
            base=f"{st}/attempt-{i}"
            if (folder/base/"response.txt").is_file():links.append(f"[模型原文 {i}]({base}/response.txt)")
            links.append(f"[服务回执 {i}]({base}/receipt.json)")
        if state["status"]=="produced":
            links.append(f"[结果 JSON]({st}/{state['artifact']})")
        else:
            detail.extend([f"状态为 `{state['status']}`。原始诊断：{state['error']}",""])
        if st=="stage1" and row["route_segments"] is not None:
            links.append("[分段设备图](stage1/device-route.svg)")
        if st=="stage2":
            for fn,label in (("candidate-points.json","回放前的 IK 候选"),("search.json","搜索记录"),
                             ("截图索引.md","点位图与编号"),("main-route.json","图示选点及来源段")):
                if (folder/st/fn).is_file():links.append(f"[{label}]({st}/{fn})")
        detail+=[" · ".join(links),""]
        if st=="stage1":
            if row["route_unresolved"]:
                detail+=["模型自报的路线缺口","",*["- "+v for v in row["route_unresolved"]],""]
            if row["missing_reference_actors"]:
                detail+=["发布参考程序调用过、候选设备序列未列出的实例："+"、".join(row["missing_reference_actors"])+"。",""]
        elif row["points"] is not None:
            n=row["reference_location_count"];m=row["missing_reference_locations"]
            detail+=[f"点表共 {row['points']} 条。参考订单显式具名点覆盖 "+(f"{n-len(m)}/{n}" if n else "不适用")+"。",""]
            if m:detail+=["未覆盖的参考点："+"、".join(m)+"。",""]
            if row["point_unresolved"]:
                detail+=[f"模型在 {len(row['point_unresolved'])} 个路线段标出了待解决的点位约束，逐段原文见 intent.json。",""]
    detail+=["## 回放口径","",f"同场发布参考程序的独立回放终态为 `{row['reference_status']}`。"
             +(" "+row["reference_error"] if row["reference_error"] else "")+
             " 该回执由同场两组共享。候选路线的点表反映静态几何结果。"]
    (folder/"反馈.md").write_text("\n".join(detail)+"\n",encoding="utf-8")


def audit_archive(root):
    """只读核验源码快照、各场景输入和全部实验组，返回协议、源码差异和逐组核验记录。"""
    frozen=read_json(root/"protocol.json")
    if frozen.get("schema_version","").startswith("transport-chain-experiment/"):
        from stage1.chain_assessment import verify
        protocol,rows=verify(root)
        return protocol, [], rows
    if frozen.get("schema_version","").startswith("work-area-experiment/"):
        from work_area_report import audit as audit_work_areas
        protocol, rows = audit_work_areas(root)
        return protocol, [], rows
    changed=[]
    # 归档沿用实验当时的模块路径，和当前源码比较时要先处理目录迁移。
    moved = {"stage1.py": "stage1/planner.py", "prepare_scene.py": "stage1/prepare_scene.py",
             "stage2.py": "stage2/sorting.py", "stage2_intent.py": "stage2/intent.py",
             "stage2_replay.py": "stage2/replay.py", "catalog_points.py": "stage2/catalog_points.py"}
    with ZipFile(root/"planner-source.zip") as archive:
        for name,h in frozen["planner_sha256"].items():
            require(hashlib.sha256(archive.read(name)).hexdigest()==h,"Frozen code differs: "+name)
            relative = "stage2/" + name if name.startswith("rules/") else moved.get(name, name)
            current=ALGORITHM/"src"/relative
            if not current.is_file() or sha(current)!=h:
                changed.append(name)
    rows=[]
    for sid in SCENES:
        for name,h in frozen["inputs"][sid].items():
            f=SOURCE.parent/sid/".generated/scene.bundle.json" if name=="scene.bundle.json" else historical_dataset(sid)/name
            require(sha(f)==h,f"Frozen input changed: {f}")
        for variant in TASK_FILES:
            row=audit(root,sid,variant,frozen)
            rows.append(row)
    return frozen, changed, rows


def report(root):
    """用核验结果生成双输入对照表、失败清单、逐组反馈和主路线图册。"""
    frozen, changed, rows = audit_archive(root)
    for row in rows:
        case_page(root,row)
    save(root/"summary.json",rows)
    lines=["# S01–S18 双输入两阶段实验","","[主路线图册](结果视图.md) · [冻结协议](protocol.json) · "
           "[推理源码快照](planner-source.zip) · [逐组统计](summary.json)","","## 本轮结果","",
           "| 输入 | 第一阶段结构有效 | 第二阶段产出最终点表 | 第二阶段已调用但失败 | 上游失败未调用 |",
           "| --- | ---: | ---: | ---: | ---: |"]
    for v in TASK_FILES:
        group=[r for r in rows if r["variant"]==v];n=len(group);sums=Counter(r["stage2"]["status"] for r in group)
        lines.append(f"| {LABELS[v]} | {sum(r['stage1']['status']=='produced' for r in group)}/{n} | "
                     f"{sums['produced']}/{n} | {sums['failed']} | {sums['blocked_by_stage1']} |")
    pairs=Counter((a["points"] is not None,b["points"] is not None) for a,b in zip(rows[::2],rows[1::2]))
    requests=[sum(r[stage]["attempts"] for r in rows) for stage in ("stage1","stage2")]
    totals=[sum(r["points"] or 0 for r in rows if r["variant"]==v) for v in TASK_FILES]
    lines+=["",f"实际发出 {requests[0]} 次第一阶段请求、{requests[1]} 次第二阶段请求。最终点表合计为确定性组 {totals[0]} 条、模糊组 {totals[1]} 条。","",
            f"同场两组均产出最终点表的有 {pairs[True,True]} 场，仅确定性组产出的有 {pairs[True,False]} 场，"
            f"仅模糊组产出的有 {pairs[False,True]} 场，两组均无最终点表的有 {pairs[False,False]} 场。每种输入只采样一轮。"
            "点数统计包括目录引用、局部点和数值派生点，点数增加也可能来自重复选择工位。","",
            "确定性指订单中明示的约束。确定性组保留原订单及原场景投影，18 份第一阶段请求消息的哈希均与上一轮一致。模糊组只给生产目标，保留同一双图、设备能力、初态、物理连接及基础供收口，同时屏蔽预设出入库分工、槽位指定供料器和复合场景的已编排路线。比较对象是两种信息条件。","",
            f"每组独立调用 {frozen['model']}，温度 0，思考预算 4096。每个阶段只接纳首个完整回答。"
            "传输异常可在尚无回答片段时重试一次，逐次回执见对应目录。结构校验只核实实例、字段和依赖。"
            "第二阶段使用同组订单及本轮设备路线。参考任务书在事后用于对照，模糊订单允许另选满足目标的设备。","",
            "图册标明每张图采用的证据。具备最终点表的主图按本轮实际引用的世界系点作图；只有设备路线时使用可见设备锚点；上游未通过时展示失败状态。事后判读与绘图选点未回流到模型请求。","",
            "## 逐场对照","","数值依次为路线段数和最终点数。点击数字或失败状态可查看该组原文、原始错误、点表与具体反馈。","",
            "| 场景 | 确定性输入 | 模糊输入 | 发布参考程序回放 |","| --- | --- | --- | --- |"]
    gallery=["# 两种输入的主路线图","","同一行比较同一场景。点击图进入该组反馈，原图链接可打开完整分辨率。","",
             "| 场景 | 确定性输入 | 模糊输入 |","| --- | --- | --- |"]
    for a,b in zip(rows[::2],rows[1::2]):
        sid=a["scene"];name=read_json(SOURCE.parent/sid/"scene.json")["name"]
        cells=[];images=[]
        for row in (a,b):
            base=sid+"/"+row["variant"];page=base+"/反馈.md";pic=base+"/"+row["figure"]["image"]
            text=("路线失败，求点阻塞" if row["route_segments"] is None else
                  f"{row['route_segments']} 段 / "+(f"{row['points']} 点" if row["points"] is not None else "求点失败"))
            if row["ik_candidate_points"] and row["points"] is None:
                text=f"{row['route_segments']} 段 / {row['ik_candidate_points']} 个 IK 候选点，无通过的回放回执"
            cells.append(f"[{text}]({page})")
            images.append(f"[![{text}]({pic})]({page})<br>[原图]({pic}) · [反馈]({page})")
        lines.append("| "+name+" | "+" | ".join(cells)+f" | [{a['reference_status']}]({sid}/reference/reference-replay.json) |")
        gallery.append("| "+sid+" | "+" | ".join(images)+" |")
    highlights=[r for r in rows if r["review"].get("comparison_highlight")]
    if highlights:
        lines+=["","## 从实测输出看到的差异",""]
        for r in highlights:
            lines.append(f"- [{r['scene']} · {LABELS[r['variant']]}]({r['scene']}/{r['variant']}/反馈.md)　"+
                         r["review"]["comparison_highlight"])
    lines+=["","## 失败与部分结果",""]
    for r in rows:
        for st in ("stage1","stage2"):
            status=r[st]
            if status["status"]=="failed":
                lines.append(f"- [{r['scene']} · {LABELS[r['variant']]}]({r['scene']}/{r['variant']}/反馈.md) "
                             f"{st} / {status['phase']}：{status['error']}")
    rules = ALGORITHM / "src/stage2/rules/README.md"
    try:
        rules = Path(os.path.relpath(rules, root))
    except ValueError:
        pass  # Windows 跨盘生成报告时保留绝对路径。
    lines+=["","S01 只有在候选停位、出口、处理臂与原参考程序可配合时才进行带点回放，IK 候选单独存档。S02–S18 的参考回放执行原发布程序，不能据此给候选路线计算端到端成功率。",
            "","各阶段的输入、完整文本或服务中断前的部分文本、请求号和校验结果均可从逐组反馈进入。"
            f"冻结的源码文件以 protocol.json 中的清单及归档为准。[规则分类与适用条件](<{rules.as_posix()}>)"]
    if changed:
        lines+=["","本次核验时，当前工作树与运行归档哈希不同的文件有 "+"、".join(f"`{p}`" for p in changed)+
                "。每条已发送请求均已用当前入口离线重建并与归档请求核对。"]
    (root/"README.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    (root/"结果视图.md").write_text("\n".join(gallery)+"\n",encoding="utf-8")
    print(f"Verified {len(rows)} case variants; report: {root/'README.md'}")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=OUTPUT)
    report(parser.parse_args().out)
