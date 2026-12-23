"""Build a portable content-addressed audit archive without GLBs or Python/Node installations."""

from __future__ import annotations
import csv
import difflib
import gzip
import hashlib
import json
import subprocess
import zipfile
from collections import Counter
from pathlib import Path

from collect import RUNS, read_batches
from common import HERE, WORK, ROOT, SNAP, APPS, IDS, FOCUS, canonical, load, sha, digest, write
from evaluate import reference


def put(z, key, data):
    if isinstance(data, Path):
        data = data.read_bytes()
    elif not isinstance(data, bytes):
        data = (canonical(data) + "\n").encode()
    info = zipfile.ZipInfo(key, (2026, 12, 14, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    z.writestr(info, data)
    return sha(data)


def workbench_snapshot(z, freeze):
    # Keep only the exact source deltas from the published workbench.
    normalized = freeze.copy()
    put(z, "freeze.json", normalized)
    names = {p for p in freeze["inputs"] if not (APPS / p).is_file() or digest(APPS / p) != freeze["inputs"][p]}
    names.update(n.removeprefix("apps/") for n in freeze["source_delta"] if n.startswith("apps/") and n.removeprefix("apps/") in freeze["inputs"])
    for name in sorted(names):
        if digest(SNAP / name) != freeze["inputs"][name]:
            raise ValueError("Snapshot drift " + name)
        put(z, "snapshot/" + name, SNAP / name)


def archive(folder):
    present = ["confirmed", "all18", "completeM", "extra", "transfer"]
    raw_ids = set()
    rows = []
    with zipfile.ZipFile(
        folder / "evidence.zip", "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as z:
        workbench_snapshot(z, load(WORK / "freeze.json"))
        for sid in IDS:
            for variant in ["O", "V1", "V2", "V3"] if sid in FOCUS else ["O"]:
                goal, order = reference(sid, variant)
                put(z, f"reference/{sid}/{variant}.json", {"goal": goal, "order": order})
        goal, order = reference("S08", "O", "single")
        put(z, "reference/single/O.json", {"goal": goal, "order": order})
        for sid in ("S03", "S05", "S06", "S14"):
            base = WORK / "transfer"
            put(
                z,
                f"reference/{sid}/X.json",
                {
                    "goal": load(base / "src" / sid / "task-spec.json"),
                    "order": load(base / "41" / sid / ".generated/scene.bundle.json")["process"]["task"],
                },
            )
        for sid in IDS:
            put(z, f"inputs/original/{sid}/process.py", SNAP / "public/scene" / sid / "process.py")
        for batch in present:
            put(z, "locks/" + batch + ".json", RUNS / batch / "lock.json")
        for key, rep, path, rc in read_batches(present):
            b, scene, variant, method = key
            if b == "extra" and method not in ("B3-core", "ST"):
                continue
            if digest(path) != rc["sha256"]:
                raise ValueError("Unexpected report digest " + path.name)
            token = rc["sha256"]
            data = path.read_bytes()
            if token not in raw_ids:
                raw_ids.add(token)
                # The .gz content hash is identical to each worker receipt. Preserve it exactly.
                put(z, "raw/" + token + ".json.gz", data)
            if rc.get("digest") and rc["digest"] != sha(gzip.decompress(data)):
                raise ValueError("Uncompressed trace digest differs")
            rows.append(
                dict(
                    batch=b,
                    case=scene + "-" + variant,
                    method=method,
                    repeat=rep,
                    kind="formal",
                    path="raw/" + token + ".json.gz",
                    sha256=token,
                    stage=rc["stage"],
                    status=rc["status"],
                    ticks=rc["ticks"],
                    worker_wall_seconds=rc.get("wall_s"),
                    worker_input=rc.get("input"),
                )
            )
        put(z, "runs.jsonl", ("".join(canonical(row) + "\n" for row in rows)).encode())
        for rel in [
            "dependencies.json",
            "cases/reviewed.json",
            "cases/cards.json",
            "cases/build-41.json",
            "cases/build-73.json",
            "inventory.json",
            "external/build.json",
            "micro/source.json",
            "micro/results.json",
            "micro/open-loop.json",
            "single/S08/process.py",
            "single/S08/task-spec.json",
        ]:
            put(z, "inputs/" + rel, WORK / rel)
        if (WORK / "micro/handwritten.json").exists():
            put(z, "inputs/micro/handwritten.json", WORK / "micro/handwritten.json")
        for f in sorted((WORK / "transfer").glob("*.json")):
            put(z, "inputs/transfer/" + f.name, f)
        for sid, change in load(WORK / "transfer/lock.json")["inputs"].items():
            base = WORK / "transfer/src" / sid
            for filename in (
                "process.py",
                "task-spec.json",
                "device/" + change.get("device", "unknown") + ".json",
            ):
                if (base / filename).is_file():
                    put(z, "inputs/transfer/" + sid + "/" + filename, base / filename)
        for f in sorted((WORK / "external").glob("S*.json")):
            put(z, "inputs/external/" + f.name, f)
        for f in sorted((WORK / "cases").glob("S??-*/src/S??/process.py")):
            case = f.parents[2].name
            for name in load(WORK / "cases/cards.json")[case]["patches"]:
                put(z, "inputs/edits/" + case + "/" + name, f.parent / name)
        put(z, "harness/protocol.json", HERE.parents[1] / "dataset/workbench/protocol.json")
        for p in sorted(HERE.glob("*")):
            if p.is_file() and p.suffix in (".ts", ".py", ".json", ".mjs", ".html", ".md", ".js"):
                put(z, "harness/" + p.name, p)
        for p in sorted((HERE / "extensions").glob("*")):
            if p.is_file() and p.suffix in (".ts", ".py", ".st", ".mjs", ".md"):
                put(z, "harness/extensions/" + p.name, p)
        put(
            z,
            "README.txt",
            (
                """每行 runs.jsonl 记录一次实际尝试，按 path 找到 gzip 压缩的原始 JSON。
同一字节串只保存一份，三轮重放各有独立记录。静态拒绝只记一次。
本归档包含第 2.3 节的五个批次。完整原订单所用的六场配对记录直接引自 confirmed。
wall time 包含进程启动、加载及并发等待，不能用来排名。
reference 中的冻结任务书和订单均可用于复算。inputs 中的修改文件覆盖冻结父例即可得到独立候选，未变动的 GLB、契约与依赖不重复分发。
raw 中 events 按 [tick,kind,value] 排序。physical 是提供给注入器前的真实回执，injected 仅是该帧实际交给控制器的替代输入。
leases 是资源变化。世界与逐件记录见 world 和 auxiliary。控制组的门禁、关联与故障触发见 control。
单个请求误差的核对需要同时查看原始回执、代理所见回执和物理事实，不能只读 terminal。
"""
            ).encode(),
        )
    with (folder / "runs.csv").open("w", encoding="utf-8-sig", newline="") as output:
        w = csv.DictWriter(output, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return {
        "attempts_by_batch": dict(Counter(row["batch"] for row in rows)),
        "unique_gzip": len(raw_ids),
        "files": len(rows),
        "archive_sha256": digest(folder / "evidence.zip"),
    }


def verify(folder):
    totals = load(folder / "summary.json")
    index = {}
    with zipfile.ZipFile(folder / "evidence.zip") as z:
        raw_manifest = {n for n in z.namelist() if n.startswith("raw/")}
        if z.testzip() is not None:
            raise ValueError("Damaged zip")
        for line in z.read("runs.jsonl").decode().splitlines():
            item = json.loads(line)
            key = (item["batch"], item["case"], item["method"], item["repeat"])
            if key in index:
                raise ValueError("Duplicate trial key")
            index[key] = item
            if sha(z.read(item["path"])) != item["sha256"]:
                raise ValueError("Corrupt trace")
        for row in totals["primary"] + totals["extra"]:
            key = (row["batch"], row["label"] + "-" + row["case"], row["method"], 1)
            if index[key]["sha256"] != row["sha256"]:
                raise ValueError("Mislabeled summary " + str(key))
        for trial in ("confirmed", "all18", "completeM", "extra", "transfer"):
            lock = json.loads(z.read("locks/" + trial + ".json"))
            for path, h in lock.get("sources", {}).items():
                if sha(z.read("harness/" + path)) != h:
                    # The original all18 run has its own three locked versions.
                    if trial != "all18" or sha(z.read("harness/all18/" + path)) != h:
                        raise ValueError("Controller lock drift " + trial + " " + path)
        for key in ("cases/build-", "external/build"):
            if key == "cases/build-":
                if z.read("inputs/" + key + "41.json") != z.read("inputs/" + key + "73.json"):
                    raise ValueError("Two source builds differ")
            else:
                assert all(
                    x["41"] == x["73"] for x in json.loads(z.read("inputs/" + key + ".json")).values()
                )
    with (folder / "runs.csv").open(encoding="utf-8-sig") as stream:
        reported = list(csv.DictReader(stream))
    assert len(index) == len(reported)
    for r in reported:
        trial = index[r["batch"],r["case"],r["method"],int(r["repeat"])]
        assert r["sha256"] == trial["sha256"] and r["path"] == trial["path"]
    assert len(totals["primary"]) == 456 and len(totals["scenes"]) == 36
    assert Counter(x["method"] for x in totals["extra"]) == {"B3-core":20,"ST":6}
    assert totals["compiled"] == 18
    assert set(i["path"] for i in index.values()) == raw_manifest
    assert len(totals["transfer"]) == 16 and all(x["consistent"] for x in totals["transfer"])
    assert all(x["pass"] for x in totals["micro"])
    assert all(x["passed"] for x in totals["challenges"])
    assert all(x["ok"] for x in totals["open_loop"])
    print(
        "Verified", len(index), "attempt records,", len(totals["primary"]), "main and reinforced pairs."
    )


if __name__ == "__main__":
    import sys

    verify(Path(sys.argv[1]))
