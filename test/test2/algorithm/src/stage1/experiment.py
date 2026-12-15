"""运行并冻结工艺路径规划实验。运输链方法和历史对照分别归档。"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
import json
import os
from pathlib import Path
from shutil import copytree
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from zipfile import ZIP_DEFLATED, ZipFile

from dotenv import load_dotenv

from artifact_io import fingerprint, save
from dataset_versions import INPUT_FILES, frozen_dataset
from entity_labels import MAP_FILE, MATERIAL_TERMS, dataset_labels
from paired_experiment import MODEL_OPTIONS, SCENES, compact_request, model_call, sha
from project_paths import ALGORITHM, DATASET, RESULTS, SOURCE
from .planner import CHAIN_METHOD, CHAIN_SKILLS, OPTIONS, OUTPUT_CUE, WORK_AREA_SKILL, TASK_FILES, make_request, read_json, system_text
from .plan_view import write_view
from .route_view import write_route
from .validation import inspect_plan, route_projection


PREVIOUS_ROOT = RESULTS / "stage1-transport-chains-v1"
PREVIOUS_TYPED_ROOT = RESULTS / "stage1-transport-chains-type-ids-v1"
PREVIOUS_NAMED_ROOT = RESULTS / "stage1-transport-chains-type-ids-v2"
ROOT = RESULTS / "stage1-transport-chains-guided-v1"
ORIGINAL_ROOT = RESULTS / "stage1-transport-chains-original-new-data-v1"
WORK_AREA_ROOT = RESULTS / "stage1-work-areas-v3"
REGISTRY = ALGORITHM / "experiments/stage1-orders.json"
EXAMPLES = ALGORITHM / "experiments/transport-examples.json"
PILOT = ("S01","S12","S16")
WORK_AREA_METHODS = ("work-areas","route-only")
METHODS = (CHAIN_METHOD,*WORK_AREA_METHODS)
PILOT_VARIANTS = (*TASK_FILES, "paraphrase", "constraint")


def case_path(root, sid, variant, method):
    """工作区主结果按场景、订单存放。配对基线另设子目录。"""
    return (root/"baseline" if method == "route-only" else root) / sid / variant


def load_order(ds, variant, registry):
    """在调用层读取分组与评测条件，规划器只取得 instruction。"""
    entry = registry_order(registry[ds.name][variant], dataset_labels(ds))
    if variant in TASK_FILES:
        row, = read_json(ds / TASK_FILES[variant])
        if row["scene_id"] != ds.name:
            raise ValueError("Order belongs to another scene")
        identity, text = row["task_id"], row["instruction"]
    else:
        identity, text = f"{ds.name}-{variant}", entry["instruction"]
    return {"scene_id":ds.name, "task_id":identity, "instruction":text, "variant":variant,
            "criteria":entry["criteria"], "reference":entry.get("reference")}


def registry_order(entry, labels):
    """登记表在工作台编号下维护，只有文本中的实体引用需要转换。"""
    if not labels:
        return entry
    order = {**entry, "criteria": [labels.text(text) for text in entry["criteria"]]}
    if "instruction" in entry:
        order["instruction"] = labels.text(entry["instruction"])
    return order


def snapshot(root, model, jobs, *, skill="guided"):
    """冻结源码、实际提示词、订单、双图与仅用于事后链路对照的预期。"""
    chain_run = all(m == CHAIN_METHOD for _,_,m in jobs)
    methods = (CHAIN_METHOD,) if chain_run else WORK_AREA_METHODS
    skill_file = CHAIN_SKILLS[skill] if chain_run else WORK_AREA_SKILL
    source = [ALGORITHM/"main.py", skill_file, REGISTRY]
    if chain_run:
        source.append(EXAMPLES)
    src = ALGORITHM/"src"
    if chain_run:
        source.extend([src/"work_area_report.py",src/"paired_report.py"])
    source.extend(src / n for n in ("artifact_io.py","paired_experiment.py","project_paths.py","model_client.py",
                                    "entity_labels.py","dataset_versions.py"))
    for package in ("stage1","stage2"):
        source.extend(sorted((src/package).rglob("*.py")))
    inputs = [MATERIAL_TERMS]
    for sid in SCENES:
        dataset = DATASET.parent / sid
        names = (*INPUT_FILES, MAP_FILE) if dataset_labels(dataset) else INPUT_FILES
        inputs.extend(dataset / name for name in names)
    archives = {"planner-source.zip": (ALGORITHM, source), "inputs.zip": (DATASET.parent, inputs)}
    files = {name:{p.relative_to(base).as_posix():sha(p) for p in paths} for name,(base,paths) in archives.items()}
    prompts = {}
    for method in methods:
        body = system_text(method, skill=skill)
        prompts[method] = {"system":body, "sha256":fingerprint(body)}
    protocol = {"schema_version":"transport-chain-experiment/2" if chain_run else "work-area-experiment/3", "model":model, "options":OPTIONS,
                "output_cue":OUTPUT_CUE, "stage2_options":MODEL_OPTIONS,
                "semantic_attempts":1, "transport_attempts_per_invocation":2,
                "methods":prompts,
                "pilot_scenes":PILOT, "pilot_variants":PILOT_VARIANTS, "files":files}
    manifest = root/"protocol.json"
    if chain_run:
        protocol["methods"][CHAIN_METHOD]["skill_file"] = skill_file.relative_to(ALGORITHM).as_posix()
        requested={(s,v) for s,v,_ in jobs}
        previous=read_json(manifest) if manifest.exists() else {}
        cases=previous.get("cases",sorted(requested))
        if not requested <= set(map(tuple,cases)):
            raise ValueError("所选订单不在本次冻结实验中，请使用新的实验目录")
        protocol.update(cases=cases,example_checks=read_json(EXAMPLES))
    protocol = json.loads(json.dumps(protocol))
    if manifest.exists() and protocol != read_json(manifest):
        raise ValueError("模型、提示词、源码或输入版本已变化，请使用新的实验目录")
    for name,(base,paths) in archives.items():
        target = root/name
        if target.is_file():
            with ZipFile(target) as archive:
                from hashlib import sha256
                if set(archive.namelist()) != set(files[name]) or any(
                        sha256(archive.read(k)).hexdigest() != h for k,h in files[name].items()):
                    raise ValueError(f"Frozen archive differs: {name}")
            continue
        with NamedTemporaryFile(dir=root,delete=False) as tmp:
            temp = Path(tmp.name)
        try:
            with ZipFile(temp,"w",compression=ZIP_DEFLATED) as archive:
                for p in paths:
                    key = p.relative_to(base).as_posix()
                    data = p.read_bytes()
                    from hashlib import sha256
                    if sha256(data).hexdigest() != files[name][key]:
                        raise ValueError(f"Input changed during capture: {key}")
                    archive.writestr(key,data)
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)
    if not manifest.exists():
        save(manifest,protocol)
    return protocol


@contextmanager
def writer(root):
    """进程持有系统文件锁，意外结束时自动释放，防止两个调度器同时调用同一订单。"""
    root.mkdir(parents=True,exist_ok=True)
    stream=(root/".experiment.lock").open("a+b")
    try:
        if os.name=="nt":
            import msvcrt
            stream.seek(0)
            msvcrt.locking(stream.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:
        stream.close()


def reuse_control(source, stage, ds, request):
    """只复用同模型、同参数、同多模态消息的原始对照回执。新目录重新从首答评分和绘图。"""
    old = read_json(source/"request.json")
    compact = compact_request(request,ds,stage,image_scheme="snapshot")
    settings = lambda r: {k:v for k,v in r.items() if k!="messages"}
    if settings(old)!=settings(compact):
        raise ValueError(f"Control model, options or messages differ: {source}")
    bodies=list(source.glob("attempt-*/response.txt"))
    if len(bodies)!=1 or sha(bodies[0])!=read_json(bodies[0].parent/"receipt.json")["response_sha256"]:
        raise ValueError(f"Control does not have exactly one verified model response: {source}")
    save(stage/"request.json",compact)
    for attempt in source.glob("attempt-*"):
        copytree(attempt,stage/attempt.name)
    save(stage/"control-source.json",{"source":os.path.relpath(source,stage),"response_sha256":sha(bodies[0]),
                                      "messages_sha256":compact["messages_sha256"]})


def infer_case(root, sid, variant, method, model, endpoint, registry, retry_transport, control_from=None, *, system_prompt=None):
    """每个组合只接纳首份正文。进程中断后根据回执恢复，结构或语义失败直接保留。"""
    folder = case_path(root,sid,variant,method)
    stage = folder/"stage1"
    status_path = stage/"status.json"
    prior = read_json(status_path) if status_path.exists() else {}
    if prior and not (retry_transport and prior["status"]=="transport_error"):
        return prior
    ds = frozen_dataset(root,sid)
    order = load_order(ds,variant,registry)
    save(folder/"input.json",order)
    scene, request = make_request(ds,order["instruction"],model,method=method,system_prompt=system_prompt)
    if control_from and method=="route-only" and not any(stage.glob("attempt-*")):
        reuse_control(case_path(control_from,sid,variant,method)/"stage1",stage,ds,request)
    attempts = sorted(stage.glob("attempt-*"),key=lambda p:int(p.name.split("-")[-1]))
    bodies = [p/"response.txt" for p in attempts if (p/"response.txt").is_file()]
    record = {"scene_id":sid,"task_id":order["task_id"],"variant":variant,"method":method,"model":model,
              "stage":"stage1","attempts":len(attempts),"messages_sha256":fingerprint(request["messages"])}
    answer=None
    check={"route_valid":False,"errors":[],"evidence":[]}
    try:
        if len(bodies)>1:
            raise RuntimeError("同组出现多份回答，需核对历史存证")
        if bodies:
            receipt=read_json(bodies[0].parent/"receipt.json")
            if receipt.get("error"):
                raise ValueError(receipt["error"])
            answer=json.loads(bodies[0].read_text(encoding="utf-8"))
        else:
            if attempts and not retry_transport:
                raise ConnectionError("先前尝试无正文；使用 --retry-transport 续传")
            answer = model_call(request,endpoint,ds,stage,record,first_attempt=len(attempts)+1,
                                options=OPTIONS,image_scheme="snapshot")
        if isinstance(answer,dict):
            # 身份与来源最后写入，模型即便误带元数据也无法替换真实身份。原始正文另存。
            save(stage/"plan.json",{**answer, "schema_version":"transport-chain-plan/1" if method==CHAIN_METHOD else "work-area-plan/1","scene_id":sid,
                 "task_id":order["task_id"],"provenance":{"source":"model","model":model,"method":method,
                 "messages_sha256":record["messages_sha256"]}})
        if method==CHAIN_METHOD:
            # 先存采集终态，由与离线复评相同的入口生成判定。
            record.update(status="received")
        else:
            check = inspect_plan(answer,scene,method)
            if check["errors"]:
                raise ValueError("；".join(check["errors"][:3]))
            route_path=stage/f"{sid}-route.json"
            save(route_path,route_projection(answer))
            record.update(status="produced",artifact=route_path.name,artifact_sha256=sha(route_path))
    except (HTTPError, URLError, TimeoutError, ConnectionError) as exc:
        status="interrupted_response" if list(stage.glob("attempt-*/response.txt")) else "transport_error"
        record.update(status=status,error=str(exc))
    except (ValueError, KeyError, TypeError, RuntimeError) as exc:
        record.update(status="failed",error=str(exc))
    if method==CHAIN_METHOD:
        save(status_path,record)
        print(f"{sid}/{variant}/{method}  {record['status']}",flush=True)
        return record
    if record["status"]!="produced" and not check["errors"]:
        check["errors"].append(record["error"])
    save(stage/"validation.json",check)
    if check["route_valid"]:
        if check["errors"]:
            save(stage/"candidate-route.json",route_projection(answer))
        write_route(stage,{"name":sid},route_projection(answer))
    write_view(stage,ds,scene,order["instruction"],answer if isinstance(answer,dict) else {},check,method)
    record["route_valid"]=check["route_valid"]
    record["evidence_count"]=len(check["evidence"])
    save(status_path,record)
    print(f"{sid}/{variant}/{method}  {record['status']}",flush=True)
    return record


def run_stage2(root, sid, variant, method, model, endpoint, registry):
    """仅在显式请求阶段二时，使用阶段一同源原文与经过校验的投影。"""
    folder=case_path(root,sid,variant,method)
    stage=folder/"stage2"
    if method=="process-steps":
        from stage2.planner import plan_steps
        return plan_steps(root,sid,variant,stage)
    from stage2.planner import plan_case
    stage1=read_json(folder/"stage1/status.json")
    if (stage/"status.json").is_file():
        prior=read_json(stage/"status.json")
        if method!=CHAIN_METHOD or prior["status"] not in ("blocked_by_stage1","blocked_by_route_projection"):
            return prior
    order=read_json(folder/"input.json")
    task={k:order[k] for k in ("scene_id","task_id","instruction")}
    state={"scene_id":sid,"variant":variant,"method":method,"model":model,"stage":"stage2","attempts":0}
    ready_states=("produced","awaiting_reference") if method==CHAIN_METHOD else ("produced",)
    if stage1["status"] not in ready_states:
        state.update(status="blocked_by_stage1",error=stage1.get("error") or "预期链路尚待对照")
    elif method==CHAIN_METHOD and not stage1["route_valid"]:
        state.update(status="blocked_by_route_projection",error="链路结构可读，工艺段尚无法导入阶段二")
    else:
        def ask(payload, check):
            answer=model_call(payload,endpoint,ds,stage,state)
            check(answer)
            return answer,state["attempts"]
        try:
            ds=frozen_dataset(root,sid)
            plan_case(ds,SOURCE.parent/sid,task,folder,model,None,ask)
            state.update(status="produced",artifact="result.json",artifact_sha256=sha(stage/"result.json"))
        except Exception as exc:
            state.update(status="failed",error=str(exc))
    save(stage/"status.json",state)
    return state


def run(args, parser):
    """先跑登记的试点或按选项全量执行；每阶段内并行，阶段之间保留成功条件。"""
    if args.workers<1:
        parser.error("--workers must be positive")
    registry=read_json(REGISTRY)
    if args.pilot and args.method!=CHAIN_METHOD:
        jobs=[(s,v,m) for s in PILOT for v in PILOT_VARIANTS for m in WORK_AREA_METHODS]
    else:
        scenes=PILOT if args.pilot else dict.fromkeys(args.scenes)
        jobs=[(s,v,args.method) for s in scenes for v in dict.fromkeys(args.variants)]
    for s,v,_ in jobs:
        if v not in registry[s]:
            parser.error(f"{s} 没有登记订单 {v}")
    root=args.out.resolve()
    if args.stage=="stage2" and any(not (case_path(root,s,v,m)/"stage1/status.json").is_file() for s,v,m in jobs):
        parser.error("先在同一目录运行所选订单的阶段一")
    with writer(root):
        manifest = root/"protocol.json"
        if not manifest.exists() and any(p.name not in (".experiment.lock","inputs.zip","planner-source.zip") for p in root.iterdir()):
            parser.error("选择新实验目录，或继续已有的冻结协议")
        stages=("stage1","stage2") if args.stage=="both" else (args.stage,)
        protocol=read_json(manifest) if manifest.exists() else {}
        skill = args.skill or "guided"
        stored_method = protocol.get("methods", {}).get(CHAIN_METHOD)
        if args.method == CHAIN_METHOD and stored_method:
            original_file = CHAIN_SKILLS["original"].relative_to(ALGORITHM).as_posix()
            stored_file = stored_method.get("skill_file", original_file)
            if args.skill:
                if (stored_file != CHAIN_SKILLS[skill].relative_to(ALGORITHM).as_posix()
                        or stored_method["system"] != system_text(CHAIN_METHOD, skill=skill)):
                    parser.error("所选提示词与本目录冻结的版本不同，请使用对应的实验目录")
            elif stored_file == original_file:
                skill = "original"
        cases=protocol.get("cases",[])
        archived=(args.method==CHAIN_METHOD and protocol.get("schema_version","").startswith("transport-chain-experiment/") and
                  {(s,v) for s,v,_ in jobs}<=set(map(tuple,cases)) and
                  all((root/s/v/"stage1/status.json").is_file() for s,v in cases) and
                  not (args.retry_transport and any(read_json(root/s/v/"stage1/status.json")["status"]=="transport_error" for s,v,_ in jobs)))
        if archived:
            from .chain_assessment import reassess
            rows=reassess(root)
            print(f"已按链路口径复核 {len(rows)} 份归档")
            if args.stage=="stage1":
                return
            stages=("stage2",)
        load_dotenv(ALGORITHM/".env",encoding="utf-8-sig")
        model=os.environ["VLM_MODEL"]
        endpoint=os.getenv("VLM_ENDPOINT") or os.environ["VLM_BASE_URL"].rstrip("/")+"/chat/completions"
        if not archived:
            protocol = snapshot(root,model,jobs,skill=skill)
        for stage in stages:
            with ThreadPoolExecutor(max_workers=args.workers) as pool:
                if stage == "stage1":
                    results = [pool.submit(infer_case,root,s,v,m,model,endpoint,registry,
                                           args.retry_transport,args.control_from,
                                           system_prompt=protocol["methods"][m]["system"]) for s,v,m in jobs]
                else:
                    results = [pool.submit(run_stage2,root,s,v,m,model,endpoint,registry) for s,v,m in jobs]
                records=[f.result() for f in as_completed(results)]
            print(stage,{s:sum(r["status"]==s for r in records) for s in sorted({r["status"] for r in records})})
            if stage=="stage1" and args.method==CHAIN_METHOD:
                from .chain_assessment import reassess
                reassess(root)
