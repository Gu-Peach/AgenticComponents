"""Gated S16 qualification, then all 18 scenes under one source fingerprint."""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

from .a0 import replay_a0, run_a0
from .audit import Audit
from .metrics import evidence_metrics
from .model import Client, digest
from .run import (
    build_fingerprint,
    cancel_audit,
    make_world,
    run_one,
    save,
    stress_audit,
)
from .scene import BASE, read, require

ROOT = BASE / "runs"
DB = ROOT / "calls.sqlite"


def recheck(folder, database=DB):
    """Independent replay of the ledger, not a new launch or new model response."""
    info = read(folder / "run.json")
    end = read(folder / "final.json")
    world = make_world(info["scene"])
    if "inputs" in info:
        require(info["inputs"] == digest(world.scene.inputs()), "实例、契约或参数版本已改变")
    require(
        info["goal"]
        == digest((world.scene.folder / world.scene.spec["goal"]).read_text(encoding="utf-8-sig")),
        "任务书与运行时版本不符",
    )
    require(
        info["program"]
        == digest((world.scene.folder / world.scene.spec["process"]).read_text(encoding="utf-8-sig")),
        "源工艺与运行时版本不符",
    )
    require(info["fingerprint"] == digest(read(folder / "version.json")), "版本清单不一致")
    events = [json.loads(l) for l in (folder / "events.jsonl").read_text(encoding="utf8").splitlines()]
    a = Audit(world.scene, events, end)
    if info["until"] == 2500 and info["scene"] == "S16":
        a.common(world.plan, info["error"])
        ok = cancel_audit(a, info["error"])
    else:
        ok = a.evaluate(world.plan, info["error"])
        if info["fault"] == "stress":
            ok = stress_audit(a) and ok
    require(
        ok, "独立验收未通过 " + info["run"] + " " + str([t for t in a.tests if not t["passed"]])[:200]
    )
    require(bool(info["model"]), "禁止把无模型演练计入正式结果")
    metrics = evidence_metrics(world.scene, world.plan, end, events, info, database)
    require(metrics["passed"], "模型或事件关联未通过 " + str(metrics["first_errors"][:3]))
    return {
        "run": info["run"],
        "scene": info["scene"],
        "fault": info["fault"],
        "until": info["until"],
        "model": info["model"],
        "fingerprint": info["fingerprint"],
        "error": info["error"],
        "passed": True,
        "stats": a.stats,
        "tests": a.tests,
        "metrics": metrics,
    }


def certify(a0, nominal, stress, cancel, client, folder):
    a = read(ROOT / a0 / "a0.json")
    checks = a["checks"]
    replay_a0(a, client)
    require(
        a.get("passed")
        and len(checks) == 7
        and all(t["passed"] for t in checks.values())
        and checks["A0.4"]["pairs"] >= 9
        and a["model"] == client.config.name,
        "A0 未通过",
    )
    real = [x for x in client.rows() if x["run"].startswith(a["run"])]
    require(
        len(real) == a["attempts"] and all(r["model"] == a["model"] for r in real), "A0 调用数或模型不符"
    )
    paths = [nominal, stress, cancel]
    require(len(set(paths)) == 3, "不能复用单次运行")
    docs = []
    for key, role in zip(paths, ("nominal", "stress", "cancel"), strict=True):
        path = ROOT / key
        result = recheck(path)
        require(result["scene"] == "S16" and result["model"] == a["model"], "资格场景或模型不符")
        if role == "nominal":
            require(
                result["fault"] is None and result["until"] is None and not result["error"],
                "名义验收异常",
            )
        elif role == "stress":
            require(result["fault"] == "stress" and not result["error"], "扰动未触发")
        else:
            require(result["until"] == 2500 and result["error"]["code"] == "CANCELLED", "未验证持载中止")
        save(folder / (role + ".json"), result)
        docs.append(dict(run=key, case=role, requests=result["metrics"]["calls"]["requests"]))
    stamp = {
        "passed": True,
        "a0": a0,
        "model": a["model"],
        "runs": docs,
        "time": datetime.now(timezone.utc).isoformat(),
    }
    save(folder / "gate.json", stamp)
    print(f"S16 准入通过 {folder.name}", flush=True)
    return stamp


def full_gate(client, workers):
    folder = ROOT / ("gate-" + uuid.uuid4().hex[:10])
    folder.mkdir()
    a = run_a0(client, folder, workers=workers)
    require(a["passed"], "A0 未通过，停止扩展")
    # All three independent S16 cases start after A0.
    with ThreadPoolExecutor(max_workers=3) as pool:
        runs = [
            pool.submit(run_one, "S16", client, workers=workers, tag="gate", **kw)
            for kw in ({}, {"fault": "stress"}, {"until": 2500})
        ]
        results = [r.result() for r in runs]
    require(all(r["passed"] for r in results), "S16 未通过，停止扩展")
    return certify(folder.name, *(r["run"] for r in results), client, folder)


def batch(client, gate, parallel, scenes=None):
    require(gate["passed"] and gate["model"] == client.config.name, "先完成同一模型的 A0 和 S16")
    fingerprint = digest(build_fingerprint())
    group = ROOT / ("batch-" + uuid.uuid4().hex[:10])
    group.mkdir()
    order = [
        "S16",
        "S02",
        "S01",
        "S04",
        "S11",
        "S12",
        "S17",
        "S18",
        "S10",
        "S05",
        "S14",
        "S06",
        "S03",
        "S07",
        "S13",
        "S08",
        "S09",
        "S15",
    ]
    # Variants remain outside the primary denominator.
    planned = scenes or [*order, "S06-low", "S14-unequal"]
    require(len(set(planned)) == len(planned), "重复场景")
    manifest = {
        "batch": group.name,
        "model": client.config.name,
        "fingerprint": fingerprint,
        "gate": gate,
        "started": datetime.now(timezone.utc).isoformat(),
        "planned": planned,
        "runs": {},
        "status": "running",
    }
    save(group / "index.json", manifest)
    print("批次", group.name, fingerprint[:12], flush=True)
    with ThreadPoolExecutor(max_workers=parallel) as pool:
        futures = {pool.submit(run_one, s, client, workers=3, tag=group.name): s for s in planned}
        for fut in as_completed(futures):
            name = futures[fut]
            try:
                result = fut.result()
                row = {
                    k: result[k]
                    for k in (
                        "run",
                        "passed",
                        "delivered",
                        "model_checks",
                        "calls",
                        "executed",
                        "ms",
                        "error",
                    )
                }
                require(fingerprint == result["fingerprint"], "运行期间源码发生变化")
                if result["passed"]:
                    recheck(ROOT / result["run"])
            except Exception as e:
                row = {"passed": False, "issue": type(e).__name__ + " " + str(e)[:240]}
                print(name, "失败", row["issue"], flush=True)
            manifest["runs"][name] = row
            save(group / "index.json", manifest)
    manifest["status"] = "passed" if all(r["passed"] for r in manifest["runs"].values()) else "failed"
    manifest["finished"] = datetime.now(timezone.utc).isoformat()
    save(group / "index.json", manifest)
    print(
        group.name,
        manifest["status"],
        sum(r["passed"] for r in manifest["runs"].values()),
        "/",
        len(planned),
        flush=True,
    )
    return manifest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=("qualify", "certify", "batch", "all", "check"))
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--parallel", type=int, default=4, choices=range(1, 9))
    args = ap.parse_args()
    ROOT.mkdir(exist_ok=True)
    if args.command == "check":
        for selected in args.ids:
            doc = recheck(ROOT / selected)
            print(selected, doc["passed"], doc["metrics"]["calls"])
        return 0
    client = Client(ROOT, parallel=args.parallel)
    try:
        if args.command == "certify":
            require(len(args.ids) == 4, "需要 A0、名义、扰动、持载取消四个目录名")
            folder = ROOT / ("gate-" + uuid.uuid4().hex[:10])
            folder.mkdir()
            certify(*args.ids, client, folder)
            return 0
        if args.command in ("all", "qualify"):
            gate = full_gate(client, min(5, args.parallel))
            if args.command == "qualify":
                return 0
        else:
            require(args.ids, "请指定已通过的 S16 验收目录")
            current = read(ROOT / args.ids[0] / "gate.json")
            folder = ROOT / args.ids[0]
            gate = certify(current["a0"], *(r["run"] for r in current["runs"]), client, folder)
        result = batch(client, gate, args.parallel, args.ids[1:] or None)
        return 0 if result["status"] == "passed" else 1
    finally:
        client.close()


if __name__ == "__main__":
    sys.exit(main())
