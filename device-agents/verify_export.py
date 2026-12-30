"""Offline verification of the exported report using only its CSV, JSON and ZIP artifacts."""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path
from zipfile import ZipFile


def check(valid, name):
    if not valid:
        raise ValueError(name)


def csv_rows(raw):
    import io

    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))


def verify(path):
    manifest = json.loads((path / "批次.json").read_text(encoding="utf8"))
    summary = json.loads((path / "统计汇总.json").read_text(encoding="utf8"))
    total = summary["total"]
    runs = manifest["runs"]
    data = csv_rows((path / "逐场验收.csv").read_bytes())
    calls = csv_rows((path / "全部调用台账.csv").read_bytes())
    stages = csv_rows((path / "各设备各阶段.csv").read_bytes())
    by_scene = {s["场景"]: s for s in data}
    primary = {f"S{i:02}" for i in range(1, 19)}
    check(set(by_scene) == set(runs) and primary <= set(runs), "场景清单")
    check(all(x["passed"] for x in runs.values()), "未通过场景")
    check(
        sum(bool(runs[s]["delivered"]) for s in primary) == 17
        and runs["S06"]["error"]["code"] == "TARGET_UNREACHABLE",
        "交付口径",
    )
    check(len(calls) == summary["all_requests"] == len({c["请求ID"] for c in calls}), "全局请求计数")
    check(dict(Counter(r["类别"] for r in calls)) == summary["breakdown"], "请求分类")
    main = [c for c in calls if c["类别"] == "正式18场"]
    check(
        len(main) == total["requests"] == sum(int(by_scene[s]["真实请求"]) for s in primary),
        "原始18场台账",
    )
    check(len(main) == sum(int(r["请求次数"]) for r in stages if r["场景"] in primary), "按设备汇总")
    check(all(r["返回模型"] == manifest["model"] for r in main if r["本次判定"] == "pass"), "模型身份")
    by_stage = Counter()
    seen = set()
    with ZipFile(path / "调用与工步明细.zip") as z:
        check(z.testzip() is None, "ZIP 完整性")
        for entry in z.namelist():
            check(
                not entry.startswith("/")
                and ".." not in entry.split("/")
                and not entry.endswith((".env", ".sqlite", ".glb")),
                "归档路径",
            )
            check(
                not re.search(
                    rb"(?:sk-[A-Za-z0-9_-]{16,}|Bearer [A-Za-z0-9_-]{15,}|LLM_API_KEY\s*=)",
                    z.read(entry),
                ),
                "归档敏感字段",
            )
        for sid, summary_row in runs.items():
            info = json.loads(z.read(sid + "/run.json"))
            end = json.loads(z.read(sid + "/final.json"))
            metrics = json.loads(z.read(sid + "/metrics.json"))
            trace = [json.loads(r) for r in z.read(sid + "/events.jsonl").splitlines()]
            http = csv_rows(z.read(sid + "/calls.csv"))
            check(
                info["fingerprint"] == manifest["fingerprint"] and info["run"] == summary_row["run"],
                sid + " 版本",
            )
            ids = set(int(x["调用ID"]) for x in http)
            check(
                len(ids) == len(http) == summary_row["calls"] and ids.isdisjoint(seen), sid + " 请求次数"
            )
            seen.update(ids)
            check(all(e["run"] == info["run"] for e in trace), sid + " 运行号")
            check(sum(e["kind"] == "DONE" for e in trace) == info["executed"], sid + " 回执数量")
            check(
                all(t["correct"] == t["total"] for t in metrics["metrics"].values()), sid + " 证据评分"
            )
            check(
                {int(r["请求ID"]) for r in calls if r["运行号"] == info["run"]} == ids, sid + " 台账关联"
            )
            check(
                all(set(e["callIds"]) <= ids for e in trace if e["kind"] == "MODEL"),
                sid + " 模型事件引用",
            )
            if sid == "S06":
                check(
                    end["held"] == {"L1": "M04"} and len(end["inventory"]) == 3 and not end["delivered"],
                    "S06",
                )
            if sid == "S16":
                check(
                    end["exit"] == "P08"
                    and len(end["delivered"]) == 8
                    and len(end["slots"]) == len(set(end["slots"].values())) == 400,
                    "S16",
                )
            if sid in primary:
                by_stage.update(e["stage"] for e in trace if e["kind"] == "MODEL")
    check(dict(by_stage) == {k: v["decisions"] for k, v in summary["stages"].items()}, "模型决策分项")
    check(
        sum(by_stage.values()) == total["decisions"]
        and total["requests"]
        == total["decisions"] + total["transport_retries"] + total["correction_calls"],
        "决策与重试合计",
    )
    print(
        "PASS",
        manifest["batch"],
        "场景与变体",
        len(runs),
        "正式请求",
        len(main),
        "决策",
        sum(by_stage.values()),
        "全部调用",
        len(calls),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("batch")
    args = p.parse_args()
    verify(Path(__file__).parent / "results" / args.batch)
