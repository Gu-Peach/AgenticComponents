"""首轮单订单批量实验入口。按场景运行设备路线或工艺点规划，再保存模型选择、几何结果和图件。"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from dotenv import load_dotenv
from artifact_io import save
from project_paths import ALGORITHM, RESULTS, SOURCE
from dataset_versions import historical_dataset
from result_views import write_gallery
from stage1.route_view import write_route
from stage2.views import write_point_views
from model_client import send_request
from artifact_io import fingerprint
from stage1.legacy import make_request, read_json, strings_in
from stage1.route_schema import validate


def ask(payload, check):
    """发送请求并校验回答。结构校验失败时将错误交回模型修正，此处最多尝试三次。"""
    endpoint = os.getenv("VLM_ENDPOINT") or os.environ["VLM_BASE_URL"].rstrip("/") + "/chat/completions"
    if "dashscope" in endpoint:
        payload["enable_thinking"] = True
        payload["thinking_budget"] = 4096
        payload["response_format"] = {"type": "json_object"}
    for attempt in range(3):
        try:
            result = send_request(endpoint, payload, int(os.getenv("VLM_TIMEOUT_SECONDS", "300")))
            check(result)
            return result, attempt + 1
        except (KeyError, TypeError, ValueError) as exc:
            if attempt == 2:
                raise
            payload["messages"].append({"role": "user", "content": f"上次输出未通过检查：{exc}。请重新输出完整 JSON。"})


def order_devices(scene, task):
    """从显式订单约束、供收料端点和库位访问配置中提取必须覆盖的设备实例。"""
    devices = {k for k, v in scene["instances"].items()
               if v["asset_kind"] == "device" and v["device_type"] != "workpiece"}
    access = [device.get("access", {}) for device in scene["instances"].values()]
    refs = strings_in([task["requirements"], scene["environment"], access])
    return devices.intersection(ref.partition(".")[0] for ref in refs)


def run_one(scene_id, stage, root):
    """为单个场景运行指定阶段，保存路线或点表。S01 的共享停位由专用求解器处理。"""
    dataset = historical_dataset(scene_id)
    task, = read_json(dataset / "tasks.json")
    model = os.environ["VLM_MODEL"]
    folder = root / scene_id
    if stage == "stage1":
        scene, request = make_request(dataset, task["task_id"], model)
        def check(plan):
            validate(plan, scene)
            used = {device for r in plan["routes"] for device in r["devices"]}
            missing = order_devices(scene, task) - used
            if missing:
                raise ValueError(f"Order or supply endpoints missing from devices: {sorted(missing)}")
            for route in plan["routes"]:
                for device in route["devices"]:
                    if scene["instances"][device]["device_type"] == "workpiece":
                        raise ValueError(f"{device} is a load, not a route device")
        signature = fingerprint(request["messages"])
        plan, tries = ask(request, check)
        save(folder / stage / f"{scene_id}-route.json", plan)
        save(folder / stage / "run.json", {"scene_id": scene_id, "task_id": task["task_id"], "model": model,
             "messages_sha256": signature, "plan_sha256": fingerprint(plan), "attempts": tries,
             "views_sha256": {v["image"]: hashlib.sha256((dataset / v["image"]).read_bytes()).hexdigest()
                              for v in scene["views"]}})
        write_route(folder / stage, read_json(SOURCE.parent / scene_id / "scene.json"), plan)
    elif scene_id == "S01":
        from stage2.sorting import run
        folder.mkdir(parents=True, exist_ok=True)
        args = SimpleNamespace(dataset=dataset, source=SOURCE, task=task["task_id"],
                               route=folder / "stage1/S01-route.json", send=True, use_declared_stop=False,
                               replay_budget=5, probe_offset=.025)
        with TemporaryDirectory(dir=folder) as tmp:
            run(args, Path(tmp))
            shutil.copytree(tmp, folder / stage, dirs_exist_ok=True)
    else:
        from stage2.catalog_points import plan_points
        plan_points(dataset, SOURCE.parent / scene_id, task, folder, model, ask, save)
    print(f"{scene_id} {stage}: saved", flush=True)


def main():
    """并发处理所选场景，收集各场景的失败原因，再为成功产出点表的场景生成图册。"""
    load_dotenv(ALGORITHM / ".env", encoding="utf-8-sig")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("stage1", "stage2"))
    parser.add_argument("scenes", nargs="+", choices=[f"S{i:02}" for i in range(1,19)])
    parser.add_argument("--out", type=Path, default=RESULTS)
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    failures, completed = [], []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        runs = {pool.submit(run_one, s, args.stage, args.out): s for s in dict.fromkeys(args.scenes)}
        for run in as_completed(runs):
            try:
                run.result()
                completed.append(runs[run])
            except Exception as exc:
                failures.append(f"{runs[run]}: {exc}")
                print(failures[-1], flush=True)
    if args.stage == "stage2":
        # 模型请求可以并发，大网格在请求结束后逐场渲染，以限制峰值内存。
        for scene_id in sorted(set(completed) - {"S01"}):
            source, folder = SOURCE.parent / scene_id, args.out / scene_id / "stage2"
            try:
                write_point_views(folder, source, read_json(source / "scene.json"), read_json(folder / "result.json"))
            except Exception as exc:
                failures.append(f"{scene_id} views: {exc}")
        write_gallery(args.out)
    if failures:
        raise SystemExit("\n".join(failures))


if __name__ == "__main__":
    main()
