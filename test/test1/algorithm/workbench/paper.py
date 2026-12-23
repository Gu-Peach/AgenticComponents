"""Recompute the six-method comparison and the three paired ablations without a simulation."""
from __future__ import annotations

import csv
import io
import json
import sys
from collections import Counter
from zipfile import ZipFile

from analysis_tables import inventory_summary
from collect import METHODS
from common import APPS, FOCUS, HERE, IDS, canonical, digest, load, sha
from inputs import DATA, PAIRED, materialize, validate_cases, require
from run import SCOPE

RESULT = HERE.parents[1] / "results/workbench"

# Thesis captions are presentation text. Keep the original names in the frozen records.
ORDER_TASKS = (
    "双臂并发分拣", "六盘分层装载", "双臂瓶体交接", "三工位分层拆垛", "九件加工回槽",
    "分层入库与出库", "方料逐件装盘", "人机分度焊接", "轮毂协作装配", "料箱取件与输送",
    "车门装配与加工", "五工位轮毂装配", "成排横推装盘", "双车床交替加工", "车顶装配与点焊",
    "码垛缠膜与转运", "板料切割与分拣", "双线码垛与停靠",
)


def order_table(folder, study):
    """Format one row per original task for both the PDF and the interactive report."""
    orders = [x for x in study["scenes"] if x["method"] == "M"]
    require([x["scene"] for x in orders] == IDS, "Original tasks")
    with ZipFile(folder / "evidence.zip") as archive:
        builds = json.loads(archive.read("freeze.json"))["builds"]
    rows = []
    passed = 0
    for order, name in zip(orders, ORDER_TASKS, strict=True):
        sid = order["scene"]
        build = builds[sid]
        compiled = build["41"] == build["73"] == build["published"]
        passed += compiled
        rows.append([sid, name, "通过" if compiled else "未通过",
                     f'{order["delivered"]} / {order["required"]} {order["unit"]}',
                     "完成" if order["complete"] else "未完成"])
    require(passed == study["compiled"], "Compilation count")
    total = len(orders)
    complete = sum(x["complete"] for x in orders)
    return {
        "caption": "表 2-10　18 个场景的代码编译与任务完成情况",
        "columns": ["场景", "工艺任务", "编译结果", "实际交付量 / 要求量", "任务结果"],
        "rows": rows,
        "summary": (f"在自研平台上，代码编译通过率为 {passed}/{total}（{passed/total:.0%}），"
                    f"任务完成率为 {complete}/{total}（{complete/total:.1%}）。"),
        "method": ("将 Python 哈希种子分别设为 41 和 73，两次编译产物均与发布包逐字节一致。"
                   "仿真结束后，按独立任务书核对工序、交付量和终态，每个场景只计一次。"),
        "note": "注　S06 前三件已入库。搬运第四件时，升降台因带载净空不足而受控停止，四件均未出库。",
    }


def findings(study):
    out = []
    for method in METHODS:
        records = [x for x in study["primary"] if x["method"] == method and x["case"].startswith("D")]
        require(len(records) == 24, method)
        direct = [x for x in records if x["diagnosis"] in ("shape", "binding", "prepare", "release-guard")]
        counts = Counter(x["case"] for x in direct)
        row = dict(method=method, **{f"D{i}": counts[f"D{i}"] for i in range(1, 5)},
                   direct=len(direct), defects=len(records),
                   direct_percent=f"{100 * len(direct) / len(records):.1f}",
                   incorrect=sum(x["bad_units"] for x in records))
        require(row["direct"] == study["totals"][method]["direct"], method)
        out.append(row)
    return out


def ablations(study):
    matrix = {(x["method"], x["scene"], x["case"]): x for x in study["primary"]}
    result = []
    for method, variants, metric in (
        ("M-A1", ("D1", "D2"), "explicit"),
        ("M-A2", ("F1",), "false_match"),
        ("M-A3", ("D4",), "bad_units"),
    ):
        keys = [(sid, v) for sid in FOCUS for v in variants]
        def count(group):
            return sum(matrix[group, sid, v][metric] for sid, v in keys)
        result.append(dict(method=method, inputs="+".join(variants), metric=metric, cases=len(keys),
                           M=count("M"), ablated=count(method)))
    return result


def encoded(rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8-sig")


def tables(study):
    return {"defect-detection.csv": findings(study), "ablations.csv": ablations(study)}


def export(folder=RESULT):
    for name, rows in tables(load(folder / "summary.json")).items():
        (folder / name).write_bytes(encoded(rows))


def verify_table(path, rows):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        actual = list(csv.DictReader(stream))
    def text(v):
        if isinstance(v, (list, dict)):
            return canonical(v)
        return "" if v is None else str(v)
    require(actual == [{k: text(v) for k, v in row.items()} for row in rows], path.name)


def verify(folder=RESULT):
    expected = materialize()
    require(validate_cases() == 60, "Matrix")
    study = load(folder / "summary.json")
    pairs = [(x["method"], x["scene"], x["case"]) for x in study["primary"]]
    require(len(pairs) == len(set(pairs)) == 456, "Duplicate or missing input")
    require(set(pairs) == {(m, s, v) for m, vs in SCOPE.items() for s in FOCUS for v in vs},
            "Method scope")
    for name, rows in tables(study).items():
        require((folder / name).read_bytes() == encoded(rows), name)
    verify_table(folder / "matrix.csv", study["primary"])
    verify_table(folder / "scenes.csv", study["scenes"])
    profiles = load(folder / "e1-inventory.json")
    require(study["design"] == load(PAIRED / "cards.json"), "Candidate mapping")
    require(study["inventory"] == inventory_summary(profiles), "Inventory")
    require([study["inventory"][k] for k in ("calls", "typed", "signatures", "reused")]
            == [659, 20, 25, 19], "Scene description")
    require(Counter(x["stage"] for x in study["primary"])
            == {"shape": 28, "binding": 48, "prepare": 2, "finished": 378}, "Stage populations")
    require(all(x["replays"] == 3 and x["identical"] for x in study["primary"]
                if x["stage"] == "finished"), "Repeats")
    for method in ("M0", "M"):
        orders = [x for x in study["scenes"] if x["method"] == method]
        require([x["scene"] for x in orders] == IDS and sum(x["requests"] for x in orders) == 1759,
                method)
        require([x["scene"] for x in orders if not x["complete"]] == ["S06"], method)
        require(all(x["consistent"] and x["stop"] == (x["scene"] == "S06") for x in orders),
                "Order stop or repeat")
    with ZipFile(folder / "evidence.zip") as z:
        def get(name):
            return json.loads(z.read(name))
        frozen = get("freeze.json")
        require(sha(z.read("inputs/inventory.json")) == frozen["inventory"]
                and profiles == get("inputs/inventory.json"), "Frozen inventory")
        for meta in load(APPS / "src/devices/catalog.json")["devices"].values():
            key = "src/devices/" + meta["template"]
            require(digest(APPS / key) == frozen["inputs"][key], key)
        require(load(PAIRED / "实验用例矩阵.json") == get("inputs/cases/reviewed.json"), "Design")
        require(load(PAIRED / "protocol.json") == get("harness/protocol.json"), "Protocol")
        for branch in ("external", "edits"):
            actual = {f.relative_to(PAIRED).as_posix(): digest(f) for f in (PAIRED / branch).rglob("*")
                      if f.is_file()}
            archived = {n.removeprefix("inputs/"): sha(z.read(n)) for n in z.namelist()
                        if n.startswith("inputs/" + branch + "/") and n != "inputs/external/build.json"}
            require(actual == archived, branch)
        for stem, name in (("cards.json", "cases/cards.json"), ("dependencies.json", "dependencies.json")):
            require(digest(PAIRED / stem) == sha(z.read("inputs/" + name)), stem)
        for k in IDS:
            build = frozen["builds"][k]
            require(expected[k] == build["41"] == build["73"] == build["published"], k)
            src = DATA / "scenes" / k
            for f in src.rglob("*"):
                if f.is_file():
                    key = "public/scene/" + k + "/" + f.relative_to(src).as_posix()
                    require(digest(f) == frozen["inputs"][key], key)
            require((src / "process.py").read_bytes() == z.read("inputs/original/" + k + "/process.py"), k)
            require(load(src / "task-spec.json") == get("reference/" + k + "/O.json")["goal"], k)
    print("PASS workbench: 18 orders, 60 inputs, 456 combinations, tables 2-12 and 2-13.")


if __name__ == "__main__":
    if "--export" in sys.argv:
        export()
    verify()
