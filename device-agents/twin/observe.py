"""Terminal-only monitor for saved or live runs. No model calls."""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections import Counter

from .metrics import rows_for
from .run import terminal_event
from .scene import BASE, read

STAGES = {
    "allocate": "主控分工",
    "accept": "设备接单",
    "reference": "资料查阅",
    "ab": "缺件判断",
    "pickup": "局部抓取",
    "choose": "工步决策",
    "notify": "交接通知",
    "review": "主控收尾",
    "connectivity": "连接检查",
}


def fmt(s):
    return f"{s['correct']}/{s['total']} ({s['percent']:.2f}%)" if s["total"] else "—"


def stage_summary(metrics):
    print("阶段 | 真实请求 | 有效首答/决策点 | 修正后")
    for stage, data in metrics["stages"].items():
        print(
            f"{STAGES.get(stage, stage)} | {data['requests']} | {fmt(data['first'])} | {fmt(data['final'])}"
        )
    a = metrics["calls"]
    print(
        f"合计 {a['requests']} 次 HTTP，{a['decisions']} 个决策点，"
        f"模型修正 {a['correction_calls']} 次，传输重试 {a['transport_retries']} 次"
    )


def log(folder):
    with (folder / "events.jsonl").open(encoding="utf8") as fh:
        for line in fh:
            if line.strip().endswith("}"):
                yield json.loads(line)


def status(folder, device=None):
    info = read(folder / "run.json")
    rows = rows_for(folder.parent / "calls.sqlite", info["run"])
    if device:
        rows = [r for r in rows if r["agent"] == device]
    count = Counter()
    ms = 0
    last = None
    reached = []
    for e in log(folder):
        if device and device not in (e["device"], e.get("recipient"), e.get("sender")):
            continue
        count[e["kind"]] += 1
        ms = e["ms"]
        if e["kind"] == "DONE":
            last = e
            if (
                "delivered" in e["facts"]
                or "departed" in e["facts"]
                or (e["device"] == "End" and e["behavior"] == "transport_to_position")
            ):
                reached.append(e["subject"])
    state = "运行中或尚未收尾"
    if (folder / "report.json").exists():
        res = read(folder / "report.json")
        state = (
            ("通过" if res["passed"] else "未通过") + " " + str((res.get("error") or {}).get("code", ""))
        )
    print(
        f"{folder.name} | {state} | {ms / 1000:.3f}s | 完成 {count['DONE']} 项 | "
        f"已应答 {count['ACK']}/{count['ACTION_COMPLETED']} | 交付/离站 {len(reached)}"
    )
    print(
        f"请求 {len(rows)} 次，待响应 {sum(r['status'] == 'pending' for r in rows)}，"
        f"首次被拒 {sum(r['attempt'] == r['turn'] == 1 and r['verdict'] == 'reject' and r['http'] == 200 for r in rows)}"
    )
    if last:
        print("最近完成", terminal_event(last))
    if (folder / "metrics.json").exists() and not device:
        stage_summary(read(folder / "metrics.json"))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run", nargs="?")
    ap.add_argument("--device")
    ap.add_argument("--item")
    ap.add_argument("--events", action="store_true", help="顺序阅读已记录事件")
    args = ap.parse_args()
    root = BASE / "runs"
    if not args.run:
        with sqlite3.connect(root / "calls.sqlite") as db:
            for r in db.execute(
                "SELECT run,count(*),sum(verdict='reject'),sum(status='pending') FROM calls "
                "GROUP BY run ORDER BY max(id) desc LIMIT 25"
            ):
                print(f"{r[0]} 请求 {r[1]} 拒绝或传输失败 {r[2]} 待响应 {r[3]}")
        return
    folder = root / args.run
    if args.events or args.item:
        for e in log(folder):
            if args.device and args.device not in (e["device"], e.get("recipient"), e.get("sender")):
                continue
            if args.item and not (
                e.get("subject") == args.item
                or args.item in e.get("facts", {}).get("members", [])
                or args.item == e.get("facts", {}).get("pallet")
                or args.item in str(e.get("step", ""))
            ):
                continue
            print(terminal_event(e))
    else:
        status(folder, args.device)


if __name__ == "__main__":
    main()
