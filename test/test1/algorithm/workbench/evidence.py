"""Build a portable content-addressed audit archive without GLBs or Python/Node installations."""

from __future__ import annotations
import csv
import gzip
import json
import zipfile
from collections import Counter
from pathlib import Path

from collect import BATCHES, RUNS, read_batches
from common import HERE, WORK, SNAP, APPS, IDS, FOCUS, canonical, load, sha, digest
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
    put(z, "freeze.json", WORK / "freeze.json")
    names = {p for p in freeze["inputs"] if not (APPS / p).is_file() or digest(APPS / p) != freeze["inputs"][p]}
    names.update(n.removeprefix("apps/") for n in freeze["source_delta"] if n.startswith("apps/") and n.removeprefix("apps/") in freeze["inputs"])
    for name in sorted(names):
        if digest(SNAP / name) != freeze["inputs"][name]:
            raise ValueError("Snapshot drift " + name)
        put(z, "snapshot/" + name, SNAP / name)


def archive(folder):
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
        for sid in IDS:
            put(z, f"inputs/original/{sid}/process.py", SNAP / "public/scene" / sid / "process.py")
        for batch in BATCHES:
            put(z, "locks/" + batch + ".json", RUNS / batch / "lock.json")
        for key, rep, path, rc in read_batches(BATCHES):
            b, scene, variant, method = key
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
        ]:
            put(z, "inputs/" + rel, WORK / rel)
        for f in sorted((WORK / "external").glob("S*.json")):
            put(z, "inputs/external/" + f.name, f)
        for f in sorted((WORK / "cases").glob("S??-*/src/S??/process.py")):
            case = f.parents[2].name
            for name in load(WORK / "cases/cards.json")[case]["patches"]:
                put(z, "inputs/edits/" + case + "/" + name, f.parent / name)
        put(z, "harness/protocol.json", HERE.parents[1] / "dataset/workbench/protocol.json")
        sources = {"evaluate.py", "analysis_tables.py"}
        for batch in BATCHES:
            sources.update(load(RUNS / batch / "lock.json")["sources"])
        for name in sorted(sources - {"protocol.json"}):
            put(z, "harness/" + name, HERE / name)
        put(z, "README.txt", """每行 runs.jsonl 对应一个用例、方法和轮次，path 指向 gzip 压缩的原始回执。
confirmed 覆盖六个场景。all18 和 completeM 补齐其他十二个场景的 M0 和 M 原任务。
静态拒绝只记一次，其余每项各记三次。相同的原始回执按 SHA-256 去重。
各批次的控制器版本见 locks/ 和 harness/。
reference/ 保存独立任务书与订单。inputs/edits/ 覆盖原场景的对应文件。
events 按 [tick,kind,value] 排列。physical 记录真实回执，injected 记录注入后交给控制器的反馈。
复核交付和放行时同时检查 world、auxiliary 与 control。主机运行耗时不参与方法比较。
""".encode())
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
        for row in totals["primary"]:
            key = (row["batch"], row["label"] + "-" + row["case"], row["method"], 1)
            if index[key]["sha256"] != row["sha256"]:
                raise ValueError("Mislabeled summary " + str(key))
        assert {n for n in z.namelist() if n.startswith("locks/")} == {
            f"locks/{name}.json" for name in BATCHES
        }
        for trial in BATCHES:
            lock = json.loads(z.read("locks/" + trial + ".json"))
            for name, member in (("matrix", "cases/reviewed.json"), ("cards", "cases/cards.json"),
                                 ("bindings", "cases/build-41.json"), ("external", "external/build.json")):
                if sha(z.read("inputs/" + member)) != lock[name]:
                    raise ValueError("Trial input drift " + trial + " " + member)
            for path, h in lock["sources"].items():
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
    assert totals["compiled"] == 18
    assert set(i["path"] for i in index.values()) == raw_manifest
    assert {t["batch"] for t in index.values()} == set(BATCHES)
    assert {(x["batch"], x["label"] + "-" + x["case"], x["method"])
            for item in totals["evidence"].values() for x in [item["summary"]]} == {key[:3] for key in index}
    print(
        "Verified", len(index), "attempt records,", len(totals["primary"]), "method-input combinations."
    )


if __name__ == "__main__":
    import sys

    verify(Path(sys.argv[1]))
