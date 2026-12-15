"""全量矩阵、同池对照和冻结解偏移。主实验、消融、开发试跑隔离，单个提交最多一次独立回放。"""

from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile, ZIP_DEFLATED
import os
import platform
import subprocess
import sys

import numpy as np
import scipy

from artifact_io import fingerprint, save
from project_paths import ROOT, ALGORITHM, RESULTS, SOURCE
from stage1.experiment import writer
from stage1.prepare_scene import read_json
from stage1 import process_experiment
from .planner import CONFIG, publish
from .problem import load_problem, configure, file_sha
from .requirements import write_inventory
from .search import solve
from .validation import replay_batch

DEFAULT = RESULTS / "stage2-geometry-v3"


def matrix(cfg):
    """配置编号按清单固化。随机组的各个种子各有独立记录。"""
    for sid in cfg["stage1"]["scenes"]:
        choices = [None] + [
            {**{k: v for k, v in change.items() if k not in ("scene", "values")}, "value": value}
            for change in cfg["layout_variants"]
            if change["scene"] == sid
            for value in change["values"]
        ]
        for index, change in enumerate(choices):
            layout = "original" if change is None else f"variation-{index:02}"
            for method in cfg["methods"]:
                for seed in cfg["random_seeds"] if method["randomized"] else [None]:
                    name = method["id"] + (f"-{seed:03}" if seed is not None else "")
                    yield {
                        "scene": sid,
                        "layout": layout,
                        "change": change,
                        "method": method["id"],
                        "seed": seed,
                        "path": f"{sid}/{layout}/{name}",
                    }


def sources():
    """冻结求解、桥接与验收的源文件。报告样式可在不改变求解数据的情况下重新渲染。"""
    here = Path(__file__).resolve().parent
    files = [
        here / name
        for name in [
            "__init__.py",
            "planner.py",
            "problem.py",
            "geometry.py",
            "frames.py",
            "collision.py",
            "search.py",
            "validation.py",
            "injection.ts",
            "workbench.ts",
            "requirements.py",
            "benchmark.py",
            "preflight.py",
            "rules/motion/arm_workspace.py",
            "rules/motion/position_ik.py",
        ]
    ]
    files.extend(p for p in (here / "solvers").iterdir() if p.suffix in (".py", ".mjs"))
    files.extend(
        [
            CONFIG,
            ROOT / "apps/src/devices/agv/planRoute.ts",
            ALGORITHM / "src/artifact_io.py",
            ALGORITHM / "src/entity_labels.py",
            ALGORITHM / "src/stage1/sag/mesh_geometry.py",
        ]
    )
    return sorted(files)


def freeze(root, out, cfg, jobs):
    """复核上游归档和模型版本。续跑只能复用同一批输入、源码、清单和执行器。"""
    protocol = read_json(root / "protocol.json")
    if file_sha(root / "protocol.json") != cfg["stage1"]["protocol_sha256"]:
        raise ValueError("阶段一归档与预登记 SHA-256 不同")
    process_experiment.check_freeze(root, protocol)
    process_experiment.assess(root, protocol, verify=True)
    if len({j["path"] for j in jobs}) != cfg["expected_counts"]["main_runs_with_seeds"]:
        raise ValueError("实验清单计数不一致")
    inventory = read_json(write_inventory(root, out))
    if any(c.get("unclassified") for c in inventory["cases"]):
        raise ValueError("存在未登记的工步")
    files = sources()
    stamps = {str(p.relative_to(ROOT).as_posix()): file_sha(p) for p in files}
    input_hashes = {}
    for sid in cfg["stage1"]["scenes"]:
        base = SOURCE.parent / sid
        input_hashes[sid] = {
            file: file_sha(base / file)
            for file in ("task-spec.json", ".generated/scene.bundle.json", "scene.json")
        }
        stage = root / sid / cfg["stage1"]["variant"] / "stage1"
        input_hashes[sid].update(
            {file: file_sha(stage / file) for file in ("steps.json", "execution.json", "status.json")}
        )
    engine = {
        p.relative_to(ROOT).as_posix(): file_sha(p)
        for p in sorted((ROOT / "apps/src").rglob("*.ts"))
        if any(part in ("runtime", "devices", "contracts") for part in p.parts)
    }
    registered = {
        "schema": "stage2-geometry/1",
        "sha256": stamps,
        "inputs": input_hashes,
        "engine": fingerprint(engine),
        "plan": cfg,
        "jobs": jobs,
        "runtime": {
            "python": sys.version,
            "numpy": np.__version__,
            "scipy": scipy.__version__,
            "node": subprocess.check_output(["node", "--version"], text=True).strip(),
            "platform": platform.platform(),
            "logical_cpus": os.cpu_count(),
            "threads_per_solver": 1,
            "step_s": 1 / 60,
            "joint_resolution_rad": 0.09,
            "contact_band_m": 0.003,
        },
    }
    path = out / "protocol.json"
    if path.exists():
        if registered != read_json(path):
            raise ValueError("已冻结的输入、求解器或运行环境变化，请另建输出目录")
        return
    with ZipFile(out / "solver-source.zip", "w", ZIP_DEFLATED) as z:
        for p in files:
            z.write(p, p.relative_to(ROOT).as_posix())
    save(out / "executor-hashes.json", engine)
    save(path, registered)
    from .preflight import register

    register(out)


@lru_cache(maxsize=2)
def prepared(root, sid, variant):
    t = perf_counter()
    base = load_problem(root, sid, variant)
    return base, perf_counter() - t


def worker(root, out, job, cfg):
    """所有文件按运行隔离，无跨方法的求解缓存。动作、几何与线程池不包含 UI。"""
    folder = out / job["path"]
    if (folder / "run.json").exists():
        item = read_json(folder / "run.json")
        if item["method"] != job["method"] or item["seed"] != job["seed"] or item["scene"] != job["scene"]:
            raise ValueError("续跑目录不匹配")
        if item["candidate_sha256"] and not (folder / "request.json").exists():
            raise FileNotFoundError(folder / "request.json")
        return item["geometry_feasible"]
    base, common = prepared(root, job["scene"], cfg["stage1"]["variant"])
    start = perf_counter()
    data = configure(base, job["change"])
    elapsed = perf_counter() - start
    result = solve(data, cfg, job["method"], job["seed"])
    # 可见几何的指纹排除上游文件名和包含参考标定的来源哈希。
    result["geometry_hash"] = fingerprint(
        {k: v for k, v in data.items() if k not in ("input_hashes", "change")}
    )
    result["original_geometry_hash"] = fingerprint(
        {k: v for k, v in base.items() if k not in ("input_hashes", "change")}
    )
    result["common_preprocess_s"] = common
    result["layout_s"] = elapsed
    candidate = result["candidate"]
    first = result["first_feasible"]
    if first:
        if candidate["candidate_sha256"] != first["candidate_sha256"]:
            publish(folder / "first", root, data, result, first)
        result["first_candidate"] = first["candidate_sha256"]
        result["first_ordinal"] = first["ordinal"]
    publish(folder, root, data, result)
    return result["geometry_feasible"]


def make_probes(out, cfg, jobs):
    """只偏移已冻结停位，不重新选值、换槽或调用 IK。控制器的在线求解在回放记录里单独标注。"""
    probe = cfg["fixed_solution_probes"]
    dirs = []
    for job in jobs:
        if job["scene"] != probe["scene"] or job["layout"] != "original":
            continue
        case = out / job["path"]
        for selector in ("selected", "first") if job["method"] == "Ours" else ("selected",):
            src = case / "first" if selector == "first" and (case / "first/run.json").exists() else case
            summary = read_json(src / "run.json")
            if not summary["geometry_feasible"]:
                continue
            frozen = read_json(src / "points.json")
            command = read_json(src / "request.json")
            ref = next(k for k, d in frozen["domains"].items() if "axis" in d)
            domain = frozen["domains"][ref]
            for offset in probe["offsets_m"]:
                if offset == 0:
                    continue
                folder = case / "probes" / selector / f"{offset*1000:+.0f}mm"
                dirs.append(folder)
                if (folder / "request.json").exists():
                    continue
                q = deepcopy(command)
                step = np.asarray(domain["axis"]) * offset
                nominal = frozen["variables"][ref][0]
                s = nominal + offset
                valid = domain["low"][0] <= s <= domain["high"][0]
                q["geometry_feasible"] = valid
                q["probe"] = {
                    "source": command["candidate_sha256"],
                    "offset_m": offset,
                    "s_m": s,
                    "in_domain": valid,
                    "replanned": False,
                    "controller_ik": True,
                }
                for b in q["bindings"]:
                    b["position_m"] = (np.asarray(b["position_m"]) + step).tolist()
                q["candidate_sha256"] = fingerprint([q["probe"], q["bindings"]])
                save(folder / "probe.json", q["probe"])
                q["frozen_files"] = {"probe.json": file_sha(folder / "probe.json")}
                save(folder / "request.json", q)
    return dirs


def run_plans(root, out, jobs, cfg, workers):
    with ProcessPoolExecutor(max_workers=workers) as pool:
        pending = {pool.submit(worker, root, out, job, cfg): job["path"] for job in jobs}
        ok = 0
        for j, task in enumerate(as_completed(pending), 1):
            ok += int(task.result())
            if j % 20 == 0 or j == len(jobs):
                print(f"几何求解 {j}/{len(jobs)}，有候选 {ok}，最近 {pending[task]}", flush=True)


def submission_paths(out, cfg, jobs):
    cases = []
    for job in jobs:
        path = out / job["path"]
        meta = read_json(path / "run.json")
        if meta["candidate_sha256"]:
            cases.append(path)
        if (path / "first" / "request.json").exists():
            cases.append(path / "first")
    return cases + make_probes(out, cfg, jobs)


def invoke_queue(path):
    result = replay_batch(path)
    path.with_suffix(".log").write_text(result.stdout + result.stderr, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(f"执行器异常 {path.name}\n" + (result.stdout + result.stderr)[-1600:])
    return len(read_json(path))


def run_replays(out, cfg, jobs, workers):
    """以批次装入工作台，逐个重新实例化物理世界。禁止读取其他提交的回执。"""
    cases = submission_paths(out, cfg, jobs)
    paths = [p for p in cases if not (p / "replay.json").exists()]
    if not paths:
        return
    log = out / "queues"
    log.mkdir(exist_ok=True)

    # 已登记的订单数量和工步量用于负载均衡，不根据成败改变预算。
    def weight(folder):
        data = read_json(folder / "request.json")
        return sum(t["units"] * len(t["batches"]) for t in data["operations"])

    paths.sort(key=weight, reverse=True)
    chunks = []
    # 体量最大的整单单独执行，较短的任务共用启动成本。
    for i in range(0, min(len(paths), workers * 2)):
        chunks.append([paths[i]])
    rest = paths[workers * 2 :]
    for i in range(0, len(rest), 6):
        chunks.append(rest[i : i + 6])
    offset = len(list(log.glob("*.json")))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        done = len(cases) - len(paths)
        tasks = []
        for i, chunk in enumerate(chunks, offset):
            queue = log / f"batch-{i:04d}.json"
            save(queue, [str(p.resolve()) for p in chunk])
            tasks.append(pool.submit(invoke_queue, queue))
        for future in as_completed(tasks):
            done += future.result()
            print(f"工作台回放 {done}/{len(cases)}，含独立诊断和偏移检验", flush=True)


def run(root, out, phase, workers):
    root, out = Path(root).resolve(), Path(out).resolve()
    if workers < 1 or root == out or root in out.parents:
        raise ValueError("必须使用独立的第二阶段目录和正数工作线程")
    cfg = read_json(CONFIG)
    jobs = list(matrix(cfg))
    for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ[name] = "1"
    with writer(out):
        if phase in ("plan", "all", "replay"):
            freeze(root, out, cfg, jobs)
        if phase in ("plan", "all"):
            run_plans(root, out, jobs, cfg, workers)
        if phase in ("replay", "all"):
            run_replays(out, cfg, jobs, workers)
        if phase in ("report", "all", "check"):
            from .assessment import assess

            rows = assess(out)
            if phase != "check":
                from .report import render

                render(root, out, rows)
            print(f"已核验 {len(rows)} 次主实验，归档在 {out}", flush=True)
