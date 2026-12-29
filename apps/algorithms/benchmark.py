"""Recompute orders with isolated providers, an atomic budget and no reference DSL.
Run from apps/. Only the explicitly selected case IDs can be submitted.
"""

import argparse
from pathlib import Path
import time
import re
from algorithms.contracts import APPS, save, read, require, digest
from algorithms.harness.runner import run
from algorithms.harness.agents import MODELS, LIMIT
from algorithms.planning.order import ORDERS
from algorithms.scene.assembly import builtin_snapshot
from algorithms.tests.fixtures import workcell


def inputs():
    cases = {k: (builtin_snapshot(k), v) for k, v in ORDERS.items()}
    cases["casting-demo"] = (workcell(), "将这件缸体输送至带尾，再由机械臂抓取并放回该输送带中心")
    library = APPS / "public" / "workcells" / "index.json"
    if library.exists():
        for entry in read(library)["entries"]:
            name = entry["id"]
            require(re.fullmatch(r"[A-Za-z0-9-]+", name), "ID", "场景 ID 无效")
            data = read(library.parent / (name + ".json"))
            cases[name] = (data["snapshot"], data["order"])
    return cases


def evaluate(provider, output, cases):
    sources = inputs()
    ids = list(sources) if not cases else cases
    require(all(k in sources for k in ids), "CASE", "未登记的任务")
    for key in ids:
        snapshot, order = sources[key]
        work = output / key
        if (work / "result.json").exists():
            print(provider, key, "existing; unchanged", flush=True)
            continue
        if work.exists() and any(work.iterdir()):
            raise RuntimeError("未完成的任务目录须另存复核")
        work.mkdir(parents=True, exist_ok=True)
        double = key not in ORDERS or key in ("S01", "S08")
        save(work / "snapshot.json", snapshot)
        save(
            work / "input.json",
            {
                "order": order,
                "scene": key,
                "provider": provider,
                "sourceDigest": digest(snapshot),
                "controlCall": double,
            },
        )

        def emit(stage, message, **details):
            with (work / "events.jsonl").open("ab") as trace:
                import json

                trace.write(
                    (
                        json.dumps(
                            {"time": time.time(), "stage": stage, "message": message, **details},
                            ensure_ascii=False,
                        )
                        + "\n"
                    ).encode()
                )

        result = run(work, snapshot, order, "plan-and-run", provider, emit, control_call=double)
        problem = result.get("error", {})
        print(
            provider,
            key,
            result["status"],
            result["duration_s"],
            len(result["modelCalls"]),
            problem.get("message", "")[:190],
            flush=True,
        )
        if problem.get("code") in ("MODEL_NETWORK", "MODEL_HTTP", "BUDGET", "PROVIDER"):
            break


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", choices=("local", *MODELS), default="local")
    parser.add_argument("--label", default="run1")
    parser.add_argument("--cases", nargs="*")
    args = parser.parse_args()
    require(re.fullmatch("[a-zA-Z0-9_-]{1,36}", args.label), "ID", "运行标签不合法")
    base = APPS / ".agentic" / "evaluation" / args.label / args.provider
    evaluate(args.provider, base, args.cases)
    if args.provider in MODELS:
        count = len(list((APPS / ".agentic" / "usage" / args.provider).glob("*.json")))
        print("used", count, "limit", LIMIT)


if __name__ == "__main__":
    main()
