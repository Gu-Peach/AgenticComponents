"""Start a fresh loopback server, submit platform jobs, replay and audit their own packages."""

import json
import importlib.metadata as packages
import os
from pathlib import Path
import platform
import socket
import subprocess
import sys
import time
from urllib.request import build_opener, ProxyHandler, Request
from uuid import uuid4

from algorithms.benchmark import inputs
from algorithms.contracts import APPS, VERSIONS, digest, read, require, save
from algorithms.verification.assess import audit

CASES = ("casting-demo", "S01", "S06", "W01", "W02", "W03", "W04", "W05")


def smoke():
    require((APPS / ".next/BUILD_ID").is_file(), "BUILD", "请先在 apps 运行 npm run build")
    root = APPS / ".agentic" / "jobs"
    startup_count = sum(1 for p in root.glob("*/input.json"))
    with socket.socket() as port:
        port.bind(("127.0.0.1", 0))
        address = port.getsockname()[1]
    origin = f"http://127.0.0.1:{address}"
    client = build_opener(ProxyHandler({}))

    def call(path, body=None):
        headers = {"Origin": origin, "Content-Type": "application/json"}
        data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
        return client.open(Request(origin + path, data, headers), timeout=190)

    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("LLM_", "DASHSCOPE_", "AC_CASE", "AC_OVERLAY", "AC_OUTPUT", "AC_EXPECT"))
    }
    env.update(AC_PYTHON=sys.executable, NEXT_TELEMETRY_DISABLED="1", PYTHONNOUSERSITE="1")
    server = subprocess.Popen(
        [
            "node",
            "node_modules/next/dist/bin/next",
            "start",
            "--hostname",
            "127.0.0.1",
            "--port",
            str(address),
        ],
        env=env,
        cwd=APPS,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    results = {}
    try:
        for _ in range(100):
            require(server.poll() is None, "SERVER", "工作台启动失败")
            try:
                with call("/") as resp:
                    if resp.status == 200:
                        break
            except OSError:
                time.sleep(0.2)
        else:
            raise RuntimeError("工作台启动超时")
        orders = inputs()
        for key in CASES:
            snapshot, order = orders[key]
            with call("/api/scene-snapshots", snapshot) as resp:
                frozen = json.load(resp)
            require(not frozen.pop("missing"), "MODEL", "本地缺少模型")
            with call(
                "/api/jobs",
                dict(
                    frozen,
                    clientRequestId=str(uuid4()),
                    provider="local",
                    mode="plan-and-run",
                    order=order if isinstance(order, str) else json.dumps(order, ensure_ascii=False),
                ),
            ) as resp:
                job = json.load(resp)["jobId"]
            received = []
            with call("/api/jobs/" + job + "/events") as resp:
                for line in resp:
                    if line.startswith(b"data: "):
                        event = json.loads(line[6:])
                        require(
                            event["jobId"] == job and event["seq"] == len(received) + 1,
                            "STREAM",
                            "事件顺序异常",
                        )
                        received.append(event)
            require(received and received[-1].get("type") == "end", "STREAM", "未收到任务结束")
            with call("/api/jobs/" + job + "/artifacts/result") as resp:
                result = json.load(resp)
            require(
                not result.get("modelCalls")
                and result["snapshotHash"] == frozen["snapshotHash"]
                and result["sceneId"] == snapshot["sceneId"]
                and result["jobId"] == job,
                "STALE",
                "任务身份异常",
            )
            row = {
                "jobId": job,
                "snapshot": frozen["snapshotHash"],
                "events": len(received),
                "status": result["status"],
                "revision": snapshot["revision"],
                "views": [v["sha256"] for v in result.get("views", [])],
            }
            if key == "S06":
                issue = result["error"]
                require(
                    issue["stage"] == "points"
                    and issue["code"] == "TARGET_UNREACHABLE"
                    and issue["material"] == "M04"
                    and not (root / job / "process.py").exists()
                    and not any(e["stage"] in ("generate", "compile") for e in received),
                    "UNEXPECTED",
                    "S06 没有按预期阻断",
                )
                row.update(error=issue, generated=False, started=False)
            else:
                require(result["status"] == "ready", "STAGE", str(result.get("error")))
            results[key] = row
            print("HTTP + SSE", key, row["status"], flush=True)
    finally:
        if server.poll() is None:
            server.terminate()
        server.wait(timeout=20)

    env.update(AC_CASE_DIR=str(root), AC_CASES=",".join(r["jobId"] for r in results.values()))
    subprocess.run(
        [
            "node",
            "node_modules/vite-node/vite-node.mjs",
            "--config",
            "vitest.config.ts",
            "scripts/replay-platform.ts",
        ],
        env=env,
        cwd=APPS,
        check=True,
    )
    for key, row in results.items():
        if key == "S06":
            continue
        folder = root / row["jobId"]
        checks = audit(folder)
        actual = read(folder / "acceptance.json")
        require(
            actual["telemetry"]["delivered"] == checks["delivered"] and actual["telemetry"]["verified"],
            "LEDGER",
            "终端与回执不符 " + key,
        )
        row.update(audit=checks, telemetry=actual["telemetry"])
    record = {
        "mode": "Next.js production / Node worker / local / Jolt",
        "previousJobs": startup_count,
        "standalone": not (APPS.parent / "test").exists(),
        "dotenvPresent": (APPS / ".env").exists(),
        "python": platform.python_version(),
        "node": subprocess.check_output(["node", "--version"], text=True).strip(),
        "packages": {name: packages.version(name) for name in ("numpy", "Pillow", "scipy")},
        "versions": VERSIONS,
        "cases": results,
    }
    save(APPS / ".agentic/evidence/isolation.json", record)
    print("Verified", len(results), "cases", flush=True)


if __name__ == "__main__":
    smoke()
