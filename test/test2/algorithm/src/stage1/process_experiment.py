"""工步实验入口。冻结输入、SAG、技能与源码，分别保存目标解析、编排、修复和独立评测的证据。"""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
from tempfile import NamedTemporaryFile, TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

from dotenv import load_dotenv
from artifact_io import fingerprint, save
from dataset_versions import INPUT_FILES, frozen_dataset
from entity_labels import MAP_FILE, dataset_labels
from paired_experiment import compact_request, model_call, sha
from project_paths import ALGORITHM, DATASET, RESULTS, SOURCE
from .experiment import EXAMPLES, writer, run_stage2
from .planner import OPTIONS, TASK_FILES, read_json
from .process_steps import METHOD, PILOT_SCENES, SKILLS, neutral_sag, plan, skill_body
from .reference_steps import extract_reference, metrics
from .route_schema import validate_device_route
from .routing import MissingPath
from .sag.build import OPERATORS, build_sag
from .transport import case_reference
from .flow_graph import derive_flow
from .transport import inspect_transport

ROOT = RESULTS / "stage1-process-steps-v10"
VERSION = "process-steps-experiment/1"


def archive(path, base, files):
    """只发布写完的压缩包，清单记录文件字节而非主机路径。"""
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        tmp = Path(handle.name)
    hashes = {}
    try:
        with ZipFile(tmp, "w", compression=ZIP_DEFLATED) as z:
            for f in sorted(set(files)):
                name = f.relative_to(base).as_posix()
                data = f.read_bytes()
                hashes[name] = sha256(data).hexdigest()
                z.writestr(name, data)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return hashes


def freeze(root, model, cases, group, control=None):
    scenes = sorted({s for s, _ in cases})
    inputs = [DATASET.parent / s / n for s in scenes for n in (*INPUT_FILES, MAP_FILE)]
    src = ALGORITHM / "src"
    files = [ALGORITHM / "main.py", *src.rglob("*.py"), OPERATORS, *(ALGORITHM / f for f in SKILLS.values())]
    manifests = {
        "inputs.zip": archive(root / "inputs.zip", DATASET.parent, inputs),
        "planner-source.zip": archive(root / "planner-source.zip", ALGORITHM, files),
    }
    p = {
        "schema_version": VERSION,
        "workflow_revision": 4 if group in ("B", "C") else 10,
        "model": model,
        "options": OPTIONS,
        "group": group,
        "cases": cases,
        "files": manifests,
        "prompts": {name: skill_body(ALGORITHM / path) for name, path in SKILLS.items()},
        "skills": SKILLS,
        "operators_sha256": sha(OPERATORS),
        "sag": {},
    }
    if p["workflow_revision"] >= 6:
        p["prompts"] = {k: v.split("\n## 输入说明", 1)[0].strip() for k, v in p["prompts"].items()}
    if control:
        p["control"] = control
    for s in scenes:
        graph = build_sag(DATASET.parent / s, SOURCE.parent / s, operators=read_json(OPERATORS))
        save(root / s / "sag.json", graph)
        p["sag"][s] = graph["sha256"]
    save(root / "protocol.json", p)
    return p


def check_freeze(root, p):
    if p.get("schema_version") != VERSION:
        raise ValueError("目录中没有工步实验协议")
    for name, files in p["files"].items():
        with ZipFile(root / name) as z:
            if set(files) != set(z.namelist()) or any(
                sha256(z.read(k)).hexdigest() != h for k, h in files.items()
            ):
                raise ValueError("冻结输入或源码发生变化 " + name)
    with ZipFile(root / "planner-source.zip") as z:
        for name, path in p["skills"].items():
            raw = z.read(path).decode("utf-8-sig").replace("\r\n", "\n")
            body = raw.split("\n---\n", 1)[1].strip()
            if p.get("workflow_revision", 1) >= 6:
                body = body.split("\n## 输入说明", 1)[0].strip()
            if body != p["prompts"][name]:
                raise ValueError("提示词与快照不一致")
        if sha256(z.read(OPERATORS.relative_to(ALGORITHM).as_posix())).hexdigest() != p["operators_sha256"]:
            raise ValueError("算子表指纹不一致")
    for sid, h in p["sag"].items():
        graph = read_json(root / sid / "sag.json")
        if graph.pop("sha256") != h or fingerprint(graph) != h:
            raise ValueError(f"{sid} 场景可供性图已变化")


class CallFailure(ValueError):
    """保留模型/传输失败的原始轮次和响应状态。"""

    def __init__(self, message, transport=False):
        super().__init__(message)
        self.transport = transport


def archived_answer(folder):
    attempts = sorted(folder.glob("attempt-*"), key=lambda f: int(f.name.split("-")[-1]))
    bodies = []
    for f in attempts:
        body = f / "response.txt"
        if not (f / "receipt.json").is_file():
            if body.exists():
                raise CallFailure("模型正文已存在但缺少完成回执")
            continue
        receipt = read_json(f / "receipt.json")
        if body.exists():
            if sha(body) != receipt.get("response_sha256"):
                raise RuntimeError("模型原文指纹不一致 " + str(body))
            bodies.append((body, receipt))
    if len(bodies) > 1:
        raise RuntimeError("同一轮次出现多份模型正文")
    if not bodies:
        message = (
            read_json(attempts[-1] / "receipt.json").get("error", "未收到模型正文")
            if attempts and (attempts[-1] / "receipt.json").is_file()
            else "调用中断，未留存正文或完成回执"
        )
        raise CallFailure(message, transport=True)
    body, receipt = bodies[0]
    if receipt.get("error"):
        raise CallFailure(receipt["error"])
    try:
        return json.loads(body.read_bytes())
    except ValueError as exc:
        raise CallFailure(str(exc)) from exc


def reuse_matching_call(source, dest, compact, control):
    """仅移交请求完全一致的原始回执及正文，先写完临时目录再发布。"""
    request = source / "request.json"
    if not request.is_file() or read_json(request) != compact or dest.exists():
        return
    if not any((a.parent / "receipt.json").is_file() for a in source.glob("attempt-*/response.txt")):
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as scratch:
        temp = Path(scratch) / "call"
        temp.mkdir()
        shutil.copy2(request, temp / request.name)
        for attempt in source.glob("attempt-*"):
            if (attempt / "receipt.json").is_file():
                (temp / attempt.name).mkdir()
                for file in ("receipt.json", "response.txt"):
                    if (attempt / file).is_file():
                        shutil.copy2(attempt / file, temp / attempt.name / file)
        save(temp / "reused-from.json", {**control, "request_sha256": fingerprint(compact)})
        temp.replace(dest)


def calculate_case(
    root, p, sid, variant, endpoint=None, *, replay=False, retry=False, control_root=None, goals_only=False
):
    folder = root / sid / variant
    stage = folder / "stage1"
    ds = frozen_dataset(root, sid)
    scene = read_json(ds / "scene.json")
    (order,) = read_json(ds / TASK_FILES[variant])
    if order["scene_id"] != sid:
        raise ValueError("订单场景不一致")
    instruction = order["instruction"]
    graph = read_json(root / sid / "sag.json")
    if variant == "vague":
        graph = neutral_sag(graph)

    def persist(name, value):
        path = stage / name
        if replay:
            if not path.is_file() or read_json(path) != value:
                raise RuntimeError(f"离线重建不一致 {path}")
        else:
            save(path, value)

    calls = []
    reused = []

    def ask(name, payload):
        calls.append(name)
        call = stage / name
        compact = compact_request(payload, ds, call, image_scheme="snapshot")
        if control_root is not None and not replay:
            reuse_matching_call(control_root / sid / variant / "stage1" / name, call, compact, p["control"])
        marker = call / "reused-from.json"
        if marker.is_file():
            if not p.get("control") or read_json(marker) != {
                **p["control"],
                "request_sha256": fingerprint(compact),
            }:
                raise RuntimeError(f"{name} 的回答复用记录与冻结请求不同")
            reused.append(name)
        if (call / "request.json").exists() and read_json(call / "request.json") != compact:
            raise RuntimeError(f"{name} 的请求与留档不符")
        attempts = list(call.glob("attempt-*"))
        if replay or (attempts and (not retry or any((f / "response.txt").exists() for f in attempts))):
            if not (call / "request.json").is_file():
                raise RuntimeError("缺少请求 " + name)
            return archived_answer(call)
        meta = {}
        try:
            model_call(
                payload,
                endpoint,
                ds,
                call,
                meta,
                first_attempt=len(attempts) + 1,
                options=p["options"],
                image_scheme="snapshot",
            )
        except Exception:
            # 由原始回执决定失败种类，保证离线复算与在线一致。
            if not list(call.glob("attempt-*/receipt.json")):
                raise
        return archived_answer(call)

    inp = {"scene_id": sid, "task_id": order["task_id"], "instruction": instruction, "variant": variant}
    if replay:
        if read_json(folder / "input.json") != inp:
            raise RuntimeError("订单与冻结输入不一致")
    else:
        save(folder / "input.json", inp)
    if goals_only:
        from .agents.order_intent import parse_intent

        try:
            intent, _ = parse_intent(
                graph,
                instruction,
                p["model"],
                p["prompts"]["goals"],
                ask,
                persist,
                repairs=1 if p["group"] != "D" else 0,
                revision=p["workflow_revision"],
            )
            persist("intent.json", intent)
            error = None
        except (ValueError, KeyError, TypeError) as exc:
            error = str(exc)
        persist(
            "goal-status.json",
            {"accepted": error is None, "error": error, "calls": calls, "reused_calls": reused},
        )
        return
    try:
        result, route = plan(
            graph,
            scene,
            ds,
            instruction,
            p["model"],
            p["prompts"],
            p["group"],
            ask,
            persist,
            revision=p.get("workflow_revision", 1),
        )
        status = "produced" if result["valid"] else "failed"
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        status = "transport_error" if isinstance(exc, CallFailure) and exc.transport else "failed"
        code = "model_response" if isinstance(exc, CallFailure) else "invalid_input_or_answer"
        if p.get("workflow_revision", 1) >= 8 and code == "invalid_input_or_answer":
            if isinstance(exc, MissingPath):
                code = "candidate_search"
            elif calls and calls[-1].startswith("goal-"):
                code = "order_intent"
            else:
                code = "step_selection"
        result = {
            "schema_version": "process-step-dag/1",
            "scene_id": sid,
            "sag_sha256": graph["sha256"],
            "valid": False,
            "steps": [],
            "dependencies": [],
            "flow_edges": [],
            "goal_coverage": {},
            "errors": [{"code": code, "step": calls[-1] if calls else None, "detail": str(exc)}],
        }
        route = {"routes": [], "unresolved": [str(exc)]}
    persist("steps.json", result)
    fields = ("valid", "goal_coverage", "errors")
    if p.get("workflow_revision", 1) >= 8:
        fields += ("path_valid", "step_valid", "batch_complete", "order_complete", "requirements", "warnings")
    persist("validation.json", {k: result[k] for k in fields if k in result})
    try:
        validate_device_route(route, scene)
        rvalid = True
    except (ValueError, TypeError, KeyError):
        rvalid = False
    name = f"{sid}-route.json" if result["valid"] else "candidate-route.json"
    if rvalid:
        persist(name, route)
    state = {
        "scene_id": sid,
        "task_id": order["task_id"],
        "variant": variant,
        "method": METHOD,
        "model": p["model"],
        "status": status,
        "route_valid": rvalid,
        "calls": calls,
        "sag_sha256": graph["sha256"],
        "steps_sha256": fingerprint(result),
        "error": None if not result["errors"] else result["errors"][0]["detail"],
    }
    if rvalid and result["valid"]:
        state.update(artifact=name, artifact_sha256=sha(stage / name))
    if p.get("workflow_revision", 1) >= 4:
        state["reused_calls"] = reused
    persist("status.json", state)
    if replay and (stage / f"{sid}-route.json").is_file() != bool(result["valid"] and rvalid):
        raise RuntimeError("正式路线与工步验收不一致")
    return result


def assess(root, p, *, verify=False):
    """模型输出冻结后才打开独立参考。核验从保存的参考 IR 和步骤重新生成指标。"""
    with ZipFile(root / "planner-source.zip") as z:
        operators = json.loads(z.read(OPERATORS.relative_to(ALGORITHM).as_posix()))
    grades = []
    for sid, variant in p["cases"]:
        folder = root / sid / variant
        ds = frozen_dataset(root, sid)
        if verify:
            result = calculate_case(root, p, sid, variant, replay=True)
        else:
            result = read_json(folder / "stage1/steps.json")
        evaluation = root / "evaluation" / sid
        evidence = evaluation / "source.json"
        if not evidence.exists() and not verify:
            bundle = read_json(SOURCE.parent / sid / ".generated/scene.bundle.json")
            thin = {k: bundle[k] for k in ("id", "model_sha256", "process")}
            thin["devices"] = [
                {k: d[k] for k in ("instance_id", "prototype_ref") if k in d} for d in bundle["devices"]
            ]
            save(
                evidence,
                {
                    "ir": thin,
                    "topology": read_json(EXAMPLES).get(sid),
                    "source_hashes": bundle["source_hashes"],
                },
            )
        raw = read_json(evidence)
        ref = extract_reference(ds, SOURCE.parent / sid, operators, bundle=raw["ir"])
        graph = read_json(root / sid / "sag.json")
        if variant == "vague":
            graph = neutral_sag(graph)
        expected = case_reference(
            {sid: raw["topology"]} if raw["topology"] else {}, sid, variant, dataset_labels(ds)
        )
        value = metrics(result, graph, ref, expected)
        if p.get("workflow_revision", 1) >= 8:
            value["semantic"] = metrics(result, graph, ref, expected, semantic=True)
            value.update(
                {
                    k: result.get(k, False)
                    for k in ("path_valid", "step_valid", "batch_complete", "order_complete")
                }
            )
            status = read_json(folder / "stage1/status.json")
            value["model_calls"] = len(status["calls"])
            value["reused_calls"] = len(status.get("reused_calls", []))
            value["errors"] = result.get("errors", [])
            value["warnings"] = result.get("warnings", [])
            value["repair_count"] = sum("repair" in call for call in status["calls"])
            value["decision_count"] = 0
            if "composer" in status["calls"]:
                req = read_json(folder / "stage1/composer/request.json")
                menu = json.loads(req["messages"][1]["content"][0]["text"])
                value["decision_count"] = len(menu["decisions"])
        flow = derive_flow(result, graph)
        projection = folder / "stage1" / (f"{sid}-route.json" if result["valid"] else "candidate-route.json")
        if flow["transport_chains"] and expected:
            route = read_json(projection) if projection.is_file() else {"routes": [], "unresolved": []}
            legacy = inspect_transport(
                {**route, "transport_chains": flow["transport_chains"], "links": flow["links"]},
                read_json(ds / "scene.json"),
                expected,
            )
            value["legacy_topology_passed"] = legacy["passed"] if not flow["unconnected"] else False
        else:
            value["legacy_topology_passed"] = None
        row = {
            "scene_id": sid,
            "variant": variant,
            "group": p["group"],
            "reference_sha256": sha(evidence),
            "steps_sha256": fingerprint(result),
            **value,
        }
        if verify:
            if (
                read_json(evaluation / "reference-steps.json") != ref
                or read_json(folder / "stage1/result.json") != row
                or read_json(folder / "stage1/flow.json") != flow
            ):
                raise ValueError(f"{sid}/{variant} 评测无法复现")
        else:
            save(evaluation / "reference-steps.json", ref)
            save(folder / "stage1/result.json", row)
            save(folder / "stage1/flow.json", flow)
        grades.append(row)
    if verify:
        if read_json(root / "summary.json") != grades:
            raise ValueError("工步汇总与逐场结果不一致")
    else:
        save(root / "summary.json", grades)
        from .step_report import render

        render(root, grades)
    return grades


def run(args, parser):
    scenes = PILOT_SCENES if args.pilot else tuple(dict.fromkeys(args.scenes))
    cases = [[s, v] for s in scenes for v in dict.fromkeys(args.variants)]
    if args.workers < 1:
        parser.error("--workers 必须为正数")
    root = args.out.resolve()
    control_root = args.control_from.resolve() if args.control_from else None
    control = None
    if control_root:
        if control_root == root or not (control_root / "protocol.json").is_file():
            parser.error("--control-from 应为另一个已有的工步实验目录")
        previous = read_json(control_root / "protocol.json")
        check_freeze(control_root, previous)
        control = {"experiment": control_root.name, "protocol_sha256": sha(control_root / "protocol.json")}
    with writer(root):
        manifest = root / "protocol.json"
        p = read_json(manifest) if manifest.exists() else None
        if p:
            check_freeze(root, p)
            if control and p.get("control") != control:
                parser.error("复用来源与冻结协议不同")
            if p["group"] != args.ablation or any(c not in p["cases"] for c in cases):
                parser.error("消融组或订单与本目录协议不同")
            statuses = [root / s / v / "stage1/status.json" for s, v in cases]
            needs_inference = args.stage != "stage2" and any(
                not f.is_file() or (args.retry_transport and read_json(f)["status"] == "transport_error")
                for f in statuses
            )
            if needs_inference:
                for file, digest in p["files"]["planner-source.zip"].items():
                    if file.endswith(".py") and (
                        not (ALGORITHM / file).is_file() or sha(ALGORITHM / file) != digest
                    ):
                        parser.error("续跑的规划代码与快照不同，请使用新的实验目录")
        load_dotenv(ALGORITHM / ".env", encoding="utf-8-sig")
        if not p:
            if args.stage == "stage2":
                parser.error("请先在同一目录运行工步规划")
            if any(
                x.name not in (".experiment.lock", "inputs.zip", "planner-source.zip", *scenes)
                for x in root.iterdir()
            ):
                parser.error("请选择新的工步实验目录")
            p = freeze(root, os.environ["VLM_MODEL"], cases, args.ablation, control)

        def execute(case):
            s, v = case
            path = root / s / v / "stage1/status.json"
            if args.stage == "stage2" and not path.is_file():
                raise ValueError(f"缺少 {s}/{v} 工步首轮")
            if args.stage != "stage2" and (
                not path.exists() or (args.retry_transport and read_json(path)["status"] == "transport_error")
            ):
                if os.getenv("VLM_MODEL") != p["model"]:
                    raise ValueError("模型与冻结协议不同")
                endpoint = (
                    os.getenv("VLM_ENDPOINT") or os.environ["VLM_BASE_URL"].rstrip("/") + "/chat/completions"
                )
                calculate_case(
                    root,
                    p,
                    s,
                    v,
                    endpoint,
                    retry=args.retry_transport,
                    control_root=control_root,
                    goals_only=args.goals_only,
                )
            if args.goals_only and not path.exists():
                state = read_json(path.with_name("goal-status.json"))
                print(f"{s}/{v} 目标解析 {state['error'] or '通过'}", flush=True)
                return
            state = read_json(path)
            print(
                f"{s}/{v} {state['status']}（{len(state['calls'])} 轮回答，{len(state.get('reused_calls', []))} 轮复用）",
                flush=True,
            )
            if args.stage in ("both", "stage2"):
                endpoint = os.getenv("VLM_ENDPOINT") or (
                    os.getenv("VLM_BASE_URL", "").rstrip("/") + "/chat/completions"
                )
                run_stage2(root, s, v, METHOD, p["model"], endpoint, {})

        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            list(pool.map(execute, cases))
        if all((root / s / v / "stage1/status.json").is_file() for s, v in p["cases"]):
            assess(root, p)
    return root
