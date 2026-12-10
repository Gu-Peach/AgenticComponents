"""双输入实验的批量调度与存证。每组输入独立调用两阶段规划器，按场景、订单类型和阶段保存请求、原文与终态。"""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import time
from urllib.error import HTTPError, URLError
from zipfile import ZIP_DEFLATED, ZipFile

from dotenv import load_dotenv
from stage1.prepare_scene import read_json
from project_paths import ALGORITHM, DATASET, SOURCE
from artifact_io import fingerprint, save
from dataset_versions import historical_dataset
from model_client import send_request
from stage1.legacy import TASK_FILES, make_request
from stage1.route_schema import validate_device_route


OUTPUT = ALGORITHM / "results-input-comparison"
SCENES = tuple(f"S{i:02d}" for i in range(1, 19))
MODEL_OPTIONS = {"stream": True, "temperature": 0, "enable_thinking": True, "thinking_budget": 4096,
                 "response_format": {"type": "json_object"}}


def sha(path):
    """按文件的实际字节计算 SHA-256，供归档校验。"""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def protocol(model):
    """冻结模型参数、各场景输入文件和参与规划的源文件哈希，供同目录续跑时核对。"""
    src = ALGORITHM / "src"
    files = [src / name for name in ("artifact_io.py", "model_client.py", "paired_experiment.py", "project_paths.py",
                                     "entity_labels.py", "dataset_versions.py")]
    for package in ("stage1", "stage2"):
        files.extend(sorted((src / package).rglob("*.py")))
    inputs = {}
    for sid in SCENES:
        ds = historical_dataset(sid)
        inputs[sid] = {name: sha(ds/name) for name in ("scene.json", "top.png", "oblique.png", *TASK_FILES.values())}
        inputs[sid]["scene.bundle.json"] = sha(SOURCE.parent/sid/".generated/scene.bundle.json")
    return {"model": model, "options": MODEL_OPTIONS, "source_input_scheme": "workbench",
            "semantic_attempts_per_stage": 1,
            "transport_attempts": 2, "reference_stop_visible": False, "inputs": inputs,
            "planner_sha256": {p.relative_to(src).as_posix(): sha(p) for p in files}}


def compact_request(payload, dataset, stage, *, image_scheme=None):
    """保留提示词全文，将 PNG 字节替换为文件引用和哈希，并记录原始消息指纹。"""
    messages = []
    for message in payload["messages"]:
        content = message["content"]
        if isinstance(content, list):
            parts = []
            for part in content:
                if part["type"] == "image_url":
                    name = parts[-1]["text"] + ".png"
                    image_bytes = base64.b64decode(part["image_url"]["url"].split(",", 1)[1], validate=True)
                    if (dataset/name).read_bytes() != image_bytes:
                        raise ValueError("Mismatched observation bytes")
                    # Windows 跨盘时用数据集标识定位图片，同盘则保存相对路径。
                    if image_scheme == "snapshot":
                        image_path = f"inputs.zip#{dataset.name}/{name}"
                    elif image_scheme == "workbench":
                        image_path = f"dataset://source/{dataset.name}/{name}"
                    else:
                        image_root = DATASET.parent/dataset.name if image_scheme == "historical" else dataset
                        try:
                            image_path = Path(os.path.relpath(image_root/name, stage)).as_posix()
                        except ValueError:
                            image_path = f"dataset://{dataset.name}/{name}"
                    parts.append({"type": "image_file", "path": image_path,
                                  "sha256": hashlib.sha256(image_bytes).hexdigest()})
                else:
                    parts.append(part)
            content = parts
        messages.append({**message, "content": content})
    return {**payload, "messages": messages, "messages_sha256": fingerprint(payload["messages"])}


def model_call(payload, endpoint, dataset, folder, meta, *, first_attempt=1, options=None, image_scheme=None):
    """先归档请求，再调用模型。瞬时传输故障且尚未收到正文片段时才重试。每次尝试分别保存回执。"""
    payload = {**payload, **(MODEL_OPTIONS if options is None else options)}
    save(folder/"request.json", compact_request(payload, dataset, folder, image_scheme=image_scheme))
    meta["phase"] = "model"
    for i in range(first_attempt, first_attempt + 2):
        attempt = folder / f"attempt-{i}"
        attempt.mkdir(parents=True, exist_ok=False)
        capture = {}
        receipt = {"started_utc": datetime.now(timezone.utc).isoformat()}
        started = time.monotonic()
        try:
            data = send_request(endpoint, payload, int(os.getenv("VLM_TIMEOUT_SECONDS", "300")), capture=capture)
            meta["phase"] = "validation"
            return data
        except (HTTPError, URLError, TimeoutError, ConnectionError) as exc:
            receipt["error"] = str(exc)
            transient = not isinstance(exc, HTTPError) or exc.code in (408, 429, 500, 502, 503, 504)
            if i == first_attempt + 1 or not transient or capture.get("chunks"):
                raise
        except Exception as exc:
            receipt["error"] = str(exc)
            raise
        finally:
            chunks = capture.pop("chunks", [])
            content = capture.pop("content", None)
            if content is not None or chunks:
                (attempt/"response.txt").write_bytes((content if content is not None else "".join(chunks)).encode())
                receipt["response_sha256"] = sha(attempt/"response.txt")
            save(attempt/"receipt.json", {**receipt, **capture, "elapsed_s": round(time.monotonic()-started, 3)})
            meta["attempts"] = i
        time.sleep(4)


def run_case(root, sid, variant, stage, model, endpoint):
    """运行一个场景、一种订单的一段规划。已有终态时复用记录。上游失败时记录第二阶段阻塞。"""
    ds, source = historical_dataset(sid), SOURCE.parent/sid
    folder = root/sid/variant
    path = folder/stage
    status = path/"status.json"
    if status.is_file():
        return read_json(status)
    task, = read_json(ds/TASK_FILES[variant])
    route_file = folder/"stage1"/f"{sid}-route.json"
    record = {"scene_id": sid, "variant": variant, "task_id": task["task_id"], "stage": stage,
              "model": model, "phase": "input", "attempts": 0}
    if stage == "stage2":
        previous = folder/"stage1/status.json"
        if not previous.is_file():
            raise ValueError(f"Run stage1 first for {sid}/{variant}")
        if read_json(previous)["status"] != "produced":
            save(status, {**record, "status": "blocked_by_stage1", "error": read_json(previous).get("error")})
            return read_json(status)
    def ask(payload, check):
        data = model_call(payload, endpoint, ds, path, record, image_scheme="workbench")
        check(data)
        if stage == "stage2" and sid == "S01":
            record["phase"] = "geometry_or_replay"
        return data, record["attempts"]
    try:
        if stage == "stage1":
            save(folder/"input.json", task)
            observed, request = make_request(ds, task["task_id"], model, variant=variant)
            route, _ = ask(request, lambda answer: validate_device_route(answer, observed, fixtures=False))
            save(route_file, route)
            artifact = route_file
        else:
            from stage2.planner import plan_case as plan_workpoints
            plan_workpoints(ds, source, task, folder, model, variant, ask)
            artifact = path/"result.json"
        record.update(status="produced", artifact=artifact.name, artifact_sha256=sha(artifact))
    except Exception as exc:
        record.update(status="failed", error_type=type(exc).__name__, error=str(exc))
    save(status, record)
    print(f"{sid}/{variant}/{stage}: {record['status']} {record.get('error','')}", flush=True)
    return record


def add_run_options(parser, default_output):
    """向命令行注册输出目录、并发数、场景和订单类型选项。"""
    parser.add_argument("--out", type=Path, default=default_output, help="Experiment output directory")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--scenes", nargs="+", choices=SCENES, default=SCENES)
    parser.add_argument("--variants", nargs="+", choices=TASK_FILES, default=tuple(TASK_FILES))


def run_experiment(args, parser):
    """核对冻结协议后逐阶段运行，同一阶段内并发处理所选场景和输入组合。"""
    if args.workers < 1:
        parser.error("--workers must be positive")
    root = args.out.resolve()
    if args.stage == "stage2":
        for sid in args.scenes:
            for variant in args.variants:
                if not (root / sid / variant / "stage1/status.json").is_file():
                    parser.error(f"Run stage1 first for {sid}/{variant} using --out {root}")
    load_dotenv(ALGORITHM/".env", encoding="utf-8-sig")
    model = os.environ["VLM_MODEL"]
    endpoint = os.getenv("VLM_ENDPOINT") or os.environ["VLM_BASE_URL"].rstrip("/") + "/chat/completions"
    frozen = protocol(model)
    if (root/"protocol.json").exists():
        if read_json(root/"protocol.json") != frozen:
            parser.error("Planner, model or inputs changed; use a new results directory")
    elif root.exists() and any(root.iterdir()):
        parser.error("Choose an empty directory for the paired experiment")
    else:
        save(root/"protocol.json", frozen)
    if not (root/"planner-source.zip").exists():
        with ZipFile(root/"planner-source.zip", "x", compression=ZIP_DEFLATED) as archive:
            for name, digest in frozen["planner_sha256"].items():
                source = (ALGORITHM/"src"/name).read_bytes()
                if hashlib.sha256(source).hexdigest() != digest:
                    raise ValueError(f"Source changed while freezing experiment: {name}")
                archive.writestr(name, source)
    stages = ("stage1", "stage2") if args.stage == "both" else (args.stage,)
    for stage in stages:
        jobs = [(s,v) for s in dict.fromkeys(args.scenes) for v in dict.fromkeys(args.variants)]
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = [pool.submit(run_case, root, s, v, stage, model, endpoint) for s,v in jobs]
            records = [f.result() for f in as_completed(futures)]
        print(stage, {k: sum(r["status"] == k for r in records) for k in sorted({r["status"] for r in records})})


def main():
    """双输入实验的独立命令行入口，可在指定结果目录接续运行同一冻结协议的阶段。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("stage1", "stage2", "both"))
    add_run_options(parser, OUTPUT)
    run_experiment(parser.parse_args(), parser)


if __name__ == "__main__":
    main()
