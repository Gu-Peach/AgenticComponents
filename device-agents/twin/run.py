"""Run a fresh terminal simulation and retain its full event ledger."""

from __future__ import annotations

import argparse
import json
import sys
import traceback
import uuid
from collections import Counter
from datetime import datetime, timezone
from time import monotonic

from .assembly import Bench, Pipeline, Welding, WeldLine
from .audit import Audit
from .engine import Options, Simulation
from .handling import Handoff, PalletCell, Warehouse
from .logistics import Cutting, ParallelPallets, Rows, Tending
from .metrics import evidence_metrics
from .model import Client, digest
from .packaging import Packaging
from .scene import BASE, Scene

WORLDS = {
    "S01": PalletCell,
    "S02": PalletCell,
    "S03": Handoff,
    "S04": PalletCell,
    "S05": PalletCell,
    "S06": Warehouse,
    "S07": PalletCell,
    "S08": Welding,
    "S09": Bench,
    "S10": PalletCell,
    "S11": Pipeline,
    "S12": Pipeline,
    "S13": Rows,
    "S14": Tending,
    "S15": WeldLine,
    "S16": Packaging,
    "S17": Cutting,
    "S18": ParallelPallets,
}


def save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def make_world(sid):
    scene = Scene(sid.split("-")[0])
    if sid == "S06-low":
        scene.params["Workpiece"]["height_m"] = 0.30
    if sid == "S14-unequal":
        scene.params["MC1"]["cycle_time_s"] = 3
        scene.params["MC2"]["cycle_time_s"] = 35
    return WORLDS[scene.id](scene)


def build_fingerprint():
    files = sorted(
        p
        for sub in ("twin", "skills", "supervisor", "protocols")
        for p in (BASE / sub).rglob("*")
        if p.suffix in (".py", ".json", ".md")
    )
    return {p.relative_to(BASE).as_posix(): digest(p.read_bytes().decode("utf-8-sig")) for p in files}


def terminal_event(e):
    prefix = f"[{e['ms'] / 1000:10.3f}s] {e['device']:<13s} {e['kind']:<15s}"
    if e["kind"] == "DONE":
        desc = f"{e['phase']} {e['step']} {e['subject'] or ''} {e['args'].get('target', '')}"
    elif e["kind"] == "MODEL":
        desc = f"{e['stage']} #{e['callIds'][-1]} {e['answer'].get('action', '')} {e['answer'].get('reason', '')}"
    elif e["kind"] == "ACTION_COMPLETED":
        desc = f"→ {e['recipient']} {e['step']} #{e['message']}"
    else:
        desc = " ".join(str(e.get(k, "")) for k in ("state", "step", "behavior", "reason"))
    return prefix + " " + desc.strip()


def run_one(
    sid,
    client=None,
    *,
    mode="summary",
    workers=5,
    root=None,
    until=None,
    fault=None,
    latency=1,
    device=None,
    tag="main",
):
    model = client is not None
    run = sid + "-" + ("model" if model else "offline") + "-" + uuid.uuid4().hex[:10]
    path = (root or BASE / "runs") / run
    path.mkdir(parents=True, exist_ok=False)
    world = make_world(sid)
    scene = world.scene
    start = monotonic()
    print(f"开始 {run} | {scene.spec['name']} | {len(world.plan)} 项 | {path}", flush=True)
    files = build_fingerprint()
    info = {
        "run": run,
        "scene": sid,
        "model": client.config.name if model else None,
        "kind": tag,
        "time": datetime.now(timezone.utc).isoformat(),
        "fingerprint": digest(files),
        "inputs": digest(scene.inputs()),
        "program": digest((scene.folder / scene.spec["process"]).read_text(encoding="utf-8-sig")),
        "goal": digest((scene.folder / scene.spec["goal"]).read_text(encoding="utf-8-sig")),
        "latency": latency,
        "fault": fault,
        "until": until,
    }
    save(path / "version.json", files)
    save(path / "run.json", info)
    count = Counter()

    def event(e):
        stream.write(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n")
        count[e["kind"]] += 1
        if (mode == "events" or (mode == "steps" and e["kind"] in ("DONE", "STOP", "DENIED"))) and (
            not device or device in (e["device"], e.get("sender"), e.get("recipient"))
        ):
            print(terminal_event(e), flush=True)
        if e["kind"] == "DONE" and count["DONE"] % 50 == 0:
            print(
                f"{sid} {count['DONE']}/{len(world.plan)} @ {e['ms']} ms | 模型决策 {count['MODEL']}",
                flush=True,
            )

    with (path / "events.jsonl").open("w", encoding="utf8", buffering=1) as stream:
        sim = Simulation(
            world,
            world.plan,
            Options(
                run_id=run,
                policy="model" if model else "rules",
                client=client,
                latency_ms=latency,
                until_ms=until,
                workers=workers,
                fault=fault,
                callback=event,
            ),
        )
        try:
            sim.run()
        except Exception as exc:
            sim.error = {"code": "INTERNAL", "reason": type(exc).__name__}
            traceback.print_exc(limit=6)
    final = world.snapshot() | dict(
        locks=sim.locks,
        active=[a.name for a in sim.agents.values() if a.active],
        active_keys=[a.active for a in sim.agents.values() if a.active],
        pending=sum(len(a.pending) for a in sim.agents.values()),
        pending_messages=len(sim.unconfirmed),
    )
    save(path / "final.json", final)
    save(path / "memory.json", sim.memories())
    info.update(
        error=sim.error,
        elapsed=round(monotonic() - start, 3),
        ms=sim.env.now,
        participants=len(sim.agents) + 1,
        executed=len(sim.receipts),
        total=len(sim.plan),
    )
    save(path / "run.json", info)
    audit = Audit(scene, sim.records, final)
    ok = audit.evaluate(world.plan, sim.error)
    if fault == "stress":
        ok = stress_audit(audit) and ok
    if sid == "S16" and until == 2500:
        # Separate negative-test oracle. Never turn a nominal delivery failure into a pass.
        audit = Audit(scene, sim.records, final)
        audit.common(world.plan, sim.error)
        ok = cancel_audit(audit, sim.error)
    calls = client.rows(run) if client else []
    report = info | dict(
        passed=ok,
        delivered=bool(ok and not sim.error),
        tests=audit.tests,
        stats=audit.stats,
        calls=len(calls),
        stage_calls=Counter(r["stage"] for r in calls),
    )
    if client:
        metrics = evidence_metrics(
            scene, world.plan, final, sim.records, info, client.folder / "calls.sqlite"
        )
        save(path / "metrics.json", metrics)
        report["model_checks"] = metrics["passed"]
        report["passed"] = ok = ok and metrics["passed"]
        if not metrics["passed"]:
            print("需复核的模型或执行记录", metrics["first_errors"][:3], flush=True)
        if tag == "main":
            from .observe import stage_summary

            stage_summary(metrics)
    save(path / "report.json", report)
    print(
        f"{sid} {'PASS' if ok else 'FAIL'} | 工步 {len(sim.receipts)}/{len(sim.plan)} | "
        f"模型HTTP {len(calls)} | 模拟 {sim.env.now} ms | {sim.error or ''}",
        flush=True,
    )
    for t in audit.tests:
        if not t["passed"]:
            print("  未通过", t["name"], str(t.get("detail", ""))[:140])
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("scene", choices=list(WORLDS) + ["S06-low", "S14-unequal"])
    ap.add_argument("--offline", action="store_true", help="仅规则排错，无正式模型成绩")
    ap.add_argument("--mode", choices=["summary", "events", "steps"], default="steps")
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--latency", type=int, default=1)
    ap.add_argument("--until", type=int)
    ap.add_argument("--device")
    ap.add_argument("--fault", choices=["stale", "duplicate", "lost", "stress"])
    args = ap.parse_args()
    client = None if args.offline else Client(BASE / "runs")
    try:
        report = run_one(
            args.scene,
            client,
            mode=args.mode,
            workers=args.workers,
            latency=args.latency,
            until=args.until,
            fault=args.fault,
            device=args.device,
        )
        return 0 if report["passed"] else 1
    finally:
        if client:
            client.close()


def cancel_audit(audit, error):
    f = audit.final
    stops = [e for e in audit.events if e["kind"] == "STOP"]
    audit.check(
        "在载运中响应取消",
        error and error["code"] == "CANCELLED" and len(stops) == 1 and stops[0]["ms"] == 2500,
    )
    audit.check(
        "整垛仍在车上，无交付",
        f["held"] == {"Fork": "stack"}
        and "Fork/stack" in f["active_keys"]
        and not f["delivered"]
        and f["locks"].get("Fork") == "Fork/stack",
    )
    audit.check(
        "停止后不再接单",
        stops
        and not any(e["seq"] > stops[0]["seq"] and e["kind"] in ("START", "DONE") for e in audit.events),
    )
    return all(t["passed"] for t in audit.tests)


def stress_audit(audit):
    counts = Counter(x["kind"] for x in audit.events)
    audit.check(
        "隔离旧消息和重投，丢包只重试一次",
        all(counts[x] == 1 for x in ("STALE", "DUPLICATE", "LOST", "RETRY")),
    )
    if counts["DELAY"] == 1:
        resume = next(r["until"] for r in audit.events if r["kind"] == "DELAY")
        north = audit.select("pick_and_place", "ArmN")
        south = audit.select("pick_and_place", "ArmS")
        audit.check(
            "北侧缺件不影响南侧先行", north and south and south[0]["ms"] < resume <= north[0]["start_ms"]
        )
    else:
        audit.check("北侧延迟实际触发", False)
    busy = next((r["until"] for r in audit.events if r["kind"] == "BUSY"), None)
    line = audit.select(dev="WrapDeck")
    audit.check(
        "共享缠膜位等待实际释放",
        busy and line and line[0]["start_ms"] >= busy and counts["AVAILABLE"] == 1,
    )
    return all(t["passed"] for t in audit.tests)


if __name__ == "__main__":
    sys.exit(main())
