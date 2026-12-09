"""运行并冻结工作区规划实验。试点与全量共用相同请求，已有首答直接复用。"""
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
from paired_experiment import MODEL_OPTIONS, SCENES, compact_request, model_call, sha
from project_paths import ALGORITHM, DATASET, RESULTS, SOURCE
from .planner import OPTIONS, OUTPUT_CUE, SKILL, TASK_FILES, make_request, read_json, system_text
from .plan_view import write_view
from .route_view import write_route
from .validation import inspect_plan, route_projection


ROOT = RESULTS / "stage1-work-areas-v3"
REGISTRY = ALGORITHM / "experiments/stage1-orders.json"
PILOT = ("S01","S12","S16")
METHODS = ("work-areas","route-only")
PILOT_VARIANTS = (*TASK_FILES, "paraphrase", "constraint")


def case_path(root, sid, variant, method):
    """工作区主结果按场景、订单存放。配对基线另设子目录。"""
    return (root if method == "work-areas" else root/"baseline") / sid / variant


def load_order(ds, variant, registry):
    """在调用层读取分组与评测条件，规划器只取得 instruction。"""
    entry = registry[ds.name][variant]
    if variant in TASK_FILES:
        row, = read_json(ds / TASK_FILES[variant])
        if row["scene_id"] != ds.name:
            raise ValueError("Order belongs to another scene")
        identity, text = row["task_id"], row["instruction"]
    else:
        identity, text = f"{ds.name}-{variant}", entry["instruction"]
    return {"scene_id":ds.name, "task_id":identity, "instruction":text, "variant":variant,
            "criteria":entry["criteria"], "reference":entry.get("reference")}


def snapshot(root, model):
    """冻结实际源码、两份系统正文、评测登记、36 条原始订单、现场 JSON 和双图字节。"""
    source = [ALGORITHM/"main.py", SKILL, REGISTRY]
    src = ALGORITHM/"src"
    source.extend(src / n for n in ("artifact_io.py","paired_experiment.py","project_paths.py","model_client.py"))
    for package in ("stage1","stage2"):
        source.extend(sorted((src/package).rglob("*.py")))
    inputs = [DATASET.parent/s/name for s in SCENES for name in
              ("scene.json","top.png","oblique.png",*TASK_FILES.values())]
    archives = {"planner-source.zip": (ALGORITHM, source), "inputs.zip": (DATASET.parent, inputs)}
    files = {name:{p.relative_to(base).as_posix():sha(p) for p in paths} for name,(base,paths) in archives.items()}
    protocol = {"schema_version":"work-area-experiment/3", "model":model, "options":OPTIONS,
                "output_cue":OUTPUT_CUE, "stage2_options":MODEL_OPTIONS,
                "semantic_attempts":1, "transport_attempts_per_invocation":2,
                "methods":{m:{"system":system_text(m),"sha256":fingerprint(system_text(m))} for m in METHODS},
                "pilot_scenes":PILOT, "pilot_variants":PILOT_VARIANTS, "files":files}
    protocol = json.loads(json.dumps(protocol))
    manifest = root/"protocol.json"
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
    compact = compact_request(request,ds,stage)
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


def infer_case(root, sid, variant, method, model, endpoint, registry, retry_transport, control_from=None):
    """每个组合只接纳首份正文。进程中断后根据回执恢复，结构或语义失败直接保留。"""
    ds = DATASET.parent/sid
    folder = case_path(root,sid,variant,method)
    stage = folder/"stage1"
    status_path = stage/"status.json"
    prior = read_json(status_path) if status_path.exists() else {}
    if prior and not (retry_transport and prior["status"]=="transport_error"):
        return prior
    order = load_order(ds,variant,registry)
    save(folder/"input.json",order)
    scene, request = make_request(ds,order["instruction"],model,method=method)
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
            answer = model_call(request,endpoint,ds,stage,record,first_attempt=len(attempts)+1,options=OPTIONS)
        check = inspect_plan(answer,scene,method)
        if isinstance(answer,dict):
            # 身份与来源最后写入，模型即便误带元数据也无法替换真实身份。原始正文另存。
            save(stage/"plan.json",{**answer, "schema_version":"work-area-plan/1","scene_id":sid,
                 "task_id":order["task_id"],"provenance":{"source":"model","model":model,"method":method,
                 "messages_sha256":record["messages_sha256"]}})
        if check["errors"]:
            raise ValueError("；".join(check["errors"][:3]))
        projected=route_projection(answer)
        route_path=stage/f"{sid}-route.json"
        save(route_path,projected)
        record.update(status="produced",artifact=route_path.name,artifact_sha256=sha(route_path))
    except (HTTPError, URLError, TimeoutError, ConnectionError) as exc:
        status="interrupted_response" if list(stage.glob("attempt-*/response.txt")) else "transport_error"
        record.update(status=status,error=str(exc))
    except (ValueError, KeyError, TypeError, RuntimeError) as exc:
        record.update(status="failed",error=str(exc))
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
    from stage2.planner import plan_case
    folder=case_path(root,sid,variant,method)
    stage=folder/"stage2"
    if (stage/"status.json").is_file():
        return read_json(stage/"status.json")
    stage1=read_json(folder/"stage1/status.json")
    order=load_order(DATASET.parent/sid,variant,registry)
    task={k:order[k] for k in ("scene_id","task_id","instruction")}
    state={"scene_id":sid,"variant":variant,"method":method,"model":model,"stage":"stage2","attempts":0}
    if stage1["status"]!="produced":
        state.update(status="blocked_by_stage1",error=stage1.get("error"))
    else:
        def ask(payload, check):
            answer=model_call(payload,endpoint,DATASET.parent/sid,stage,state)
            check(answer)
            return answer,state["attempts"]
        try:
            plan_case(DATASET.parent/sid,SOURCE.parent/sid,task,folder,model,None,ask)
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
    jobs=([(s,v,m) for s in PILOT for v in PILOT_VARIANTS for m in METHODS] if args.pilot else
          [(s,v,args.method) for s in dict.fromkeys(args.scenes) for v in dict.fromkeys(args.variants)])
    for s,v,_ in jobs:
        if v not in registry[s]:
            parser.error(f"{s} 没有登记订单 {v}")
    root=args.out.resolve()
    if args.stage=="stage2" and any(not (case_path(root,s,v,m)/"stage1/status.json").is_file() for s,v,m in jobs):
        parser.error("先在同一目录运行所选订单的阶段一")
    load_dotenv(ALGORITHM/".env",encoding="utf-8-sig")
    model=os.environ["VLM_MODEL"]
    endpoint=os.getenv("VLM_ENDPOINT") or os.environ["VLM_BASE_URL"].rstrip("/")+"/chat/completions"
    with writer(root):
        if not (root/"protocol.json").exists() and any(p.name not in (".experiment.lock","inputs.zip","planner-source.zip") for p in root.iterdir()):
            parser.error("选择新实验目录，或继续已有的工作区协议")
        snapshot(root,model)
        for stage in (("stage1","stage2") if args.stage=="both" else (args.stage,)):
            fn=infer_case if stage=="stage1" else run_stage2
            extra=(args.retry_transport,args.control_from) if stage=="stage1" else ()
            with ThreadPoolExecutor(max_workers=args.workers) as pool:
                results=[pool.submit(fn,root,s,v,m,model,endpoint,registry,*extra) for s,v,m in jobs]
                records=[f.result() for f in as_completed(results)]
            print(stage,{s:sum(r["status"]==s for r in records) for s in sorted({r["status"] for r in records})})
