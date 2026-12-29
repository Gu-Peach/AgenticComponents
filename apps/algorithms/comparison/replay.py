"""Fresh physics per candidate in an independent Node process, followed by a receipt audit."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
import subprocess
import time

from algorithms.contracts import APPS, read, save, require
from algorithms.verification.assess import audit
from .transport import ROOT, IDS, PROVIDERS


def verify(folder):
    record = read(folder / "acceptance.json")
    result = read(folder / "result.json")
    report = {
        "delivered": False,
        "status": record["status"],
        "tick": record.get("ticks"),
        "runId": record.get("runId"),
        "observed": record.get("telemetry", {}),
        "sourceHash": result["program"]["hash"],
        "error": record.get("error"),
    }
    if record.get("verified"):
        try:
            checks = audit(folder)
            report.update(
                delivered=True, amount=checks["delivered"], unit=checks["unit"], checks=checks["checks"]
            )
        except Exception as ex:
            report.update(status="audit_failed", error=str(ex)[:320])
    save(folder / "verdict.json", report)
    return report


def run(args):
    folder = args
    name = folder.name
    proof = folder / "acceptance.json"
    if not proof.exists():
        env = {k: v for k, v in os.environ.items() if not k.startswith(("LLM_", "DASHSCOPE_", "AC_"))}
        env.update(AC_CASE_DIR=str(folder.parent), AC_CASES=name)
        started = time.monotonic()
        try:
            proc = subprocess.run(
                [
                    "node",
                    "node_modules/vite-node/vite-node.mjs",
                    "--config",
                    "vitest.config.ts",
                    "scripts/replay-platform.ts",
                ],
                env=env,
                cwd=APPS,
                capture_output=True,
                timeout=1800,
            )
            save(
                folder / "replay-log.json",
                dict(
                    exit=proc.returncode,
                    elapsed=round(time.monotonic() - started, 3),
                    stdout=proc.stdout.decode("utf-8", "replace")[-1300:],
                ),
            )
        except subprocess.TimeoutExpired:
            save(folder / "replay-log.json", {"error": "runner timeout"})
        require(proof.exists(), "RUNNER", f"{name} 没有运行结果")
    record = verify(folder)
    print(
        folder.parent.name,
        name,
        record["status"],
        record["tick"],
        str(record.get("error") or "")[:110],
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("group", choices=("dsl-0", "dsl-1", "assisted"))
    parser.add_argument("--cases", nargs="+", choices=IDS)
    parser.add_argument("--workers", type=int, choices=(1, 2, 3, 4), default=2)
    parser.add_argument("--provider", choices=PROVIDERS)
    args = parser.parse_args()
    cases = args.cases or IDS
    tasks = []
    for k in cases:
        for provider in [args.provider] if args.provider else PROVIDERS:
            folder = ROOT / args.group / provider / k
            if k == "S06":
                require(
                    not (folder / "process.py").exists() and not (folder / "acceptance.json").exists(),
                    "S06",
                    "阻断场景不能有程序和运行回执",
                )
                if args.group == "assisted":
                    require(read(folder / "result.json")["status"] == "blocked", "S06", "应在求点阶段阻断")
                continue
            if (folder / "result.json").exists():
                tasks.append(folder)
    tasks.sort(key=lambda f: ({"S02": 0, "S04": 1, "S01": 2, "S16": 3}.get(f.name, 4), f.name))
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(run, tasks))
    print("audited", len(tasks), "passed", sum(read(f / "verdict.json")["delivered"] for f in tasks))


if __name__ == "__main__":
    main()
