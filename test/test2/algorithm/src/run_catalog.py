"""Run a planning stage for published scene datasets and save per-scene evidence."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import shutil
from tempfile import NamedTemporaryFile, TemporaryDirectory
from types import SimpleNamespace

from dotenv import load_dotenv
from project_paths import ALGORITHM, DATASET, RESULTS, SOURCE
from result_views import write_gallery, write_point_views, write_route
from stage1 import fingerprint, make_request, read_json, send_request, strings_in, validate


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
        json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")
    Path(f.name).replace(path)


def ask(payload, check):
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
    """Collect explicit order participants and supply endpoints, without consulting the DSL."""
    devices = {k for k, v in scene["instances"].items()
               if v["asset_kind"] == "device" and v["device_type"] != "workpiece"}
    access = [device.get("access", {}) for device in scene["instances"].values()]
    refs = strings_in([task["requirements"], scene["environment"], access])
    return devices.intersection(ref.partition(".")[0] for ref in refs)


def run_one(scene_id, stage, root):
    dataset = DATASET.parent / scene_id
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
        from stage2 import run
        folder.mkdir(parents=True, exist_ok=True)
        args = SimpleNamespace(dataset=dataset, source=SOURCE, task=task["task_id"],
                               route=folder / "stage1/S01-route.json", send=True, use_declared_stop=False,
                               replay_budget=5, probe_offset=.025)
        with TemporaryDirectory(dir=folder) as tmp:
            run(args, Path(tmp))
            shutil.copytree(tmp, folder / stage, dirs_exist_ok=True)
    else:
        from catalog_points import plan_points
        plan_points(dataset, SOURCE.parent / scene_id, task, folder, model, ask, save)
    print(f"{scene_id} {stage}: saved", flush=True)


def main():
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
        # Render large triangle meshes one scene at a time, after the parallel model calls.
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
