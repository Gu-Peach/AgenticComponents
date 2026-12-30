"""Compare independently recorded first answers. Requires the local request ledger."""

from __future__ import annotations

import argparse
import json
import sqlite3
import zlib
from collections import Counter, defaultdict

from twin.export import write_csv
from twin.scene import BASE, read, require
from twin.suite import DB, ROOT


def measure(db, index, scenario):
    meta = index["runs"][scenario]
    if "run" not in meta:
        return {}
    counts = defaultdict(Counter)
    visited = set()
    sql = """
        SELECT c.*, i.data FROM calls AS c JOIN inputs AS i ON i.sha=c.context_sha
        WHERE c.run=? AND c.http=200 ORDER BY c.id
    """
    for record in db.execute(sql, (meta["run"],)):
        tag = record["stage"]
        key = (tag, record["decision"])
        first = key not in visited
        visited.add(key)
        task = json.loads(
            json.loads(zlib.decompress(record["data"]))["messages"][1]["content"].splitlines()[1]
        )
        if tag == "choose":
            candidates = task["candidates"]
            tag += "/" + (candidates[0]["behavior"] if len(candidates) == 1 else "多项候选")
        c = counts[tag]
        if first:
            c["total"] += 1
            c["correct"] += record["verdict"] == "pass"
        c["valid"] += record["verdict"] == "pass"
    return counts


def comparison(baseline, final):
    a = read(ROOT / baseline / "index.json")
    b = read(ROOT / final / "index.json")
    require(a["model"] == b["model"], "比较要求模型相同")
    require(a["status"] != "running" and b["status"] == "passed", "请等待完整批次")
    target = BASE / "results" / final
    target.mkdir(parents=True, exist_ok=True)
    rows = []
    with sqlite3.connect(DB) as db:
        db.row_factory = sqlite3.Row
        for scene in sorted(b["runs"]):
            before = measure(db, a, scene) if scene in a["runs"] else {}
            after = measure(db, b, scene)
            for key in sorted(set(before) | set(after)):
                left = before.get(key, Counter())
                right = after.get(key, Counter())
                rows.append(
                    {
                        "场景": scene,
                        "阶段或动作": key,
                        "前版首答正确": left["correct"],
                        "前版样本": left["total"],
                        "前版最终正确": left["valid"],
                        "修订后首答正确": right["correct"],
                        "修订后样本": right["total"],
                        "修订后最终正确": right["valid"],
                        "前版运行号": a["runs"].get(scene, {}).get("run", ""),
                        "修订后运行号": b["runs"].get(scene, {}).get("run", ""),
                    }
                )
    write_csv(target / "工步首答对照.csv", rows)
    print(f"{baseline} → {final} 补充 {len(rows)} 条分项记录")
    for row in rows:
        if row["前版样本"] != row["前版首答正确"] or row["修订后样本"] != row["修订后首答正确"]:
            print(
                row["场景"],
                row["阶段或动作"],
                f"{row['前版首答正确']}/{row['前版样本']} → {row['修订后首答正确']}/{row['修订后样本']}",
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("baseline")
    parser.add_argument("final")
    a = parser.parse_args()
    comparison(a.baseline, a.final)
