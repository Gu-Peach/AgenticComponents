"""Package and recheck 019 evidence without any model, account or network.

Run after autonomy_report. With --check, only the exported folder is read.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from algorithms.contracts import digest, encode, read
from .autonomy import JOBS, SUITE, check
from .autonomy_report import OUT, RUNS, SENSITIVE, NAMES, MODEL, write_file

JOB_FILES = (
    "input.json",
    "snapshot.json",
    "events.jsonl",
    "observation/scene.json",
    "observation/id-map.json",
    "sag.json",
    "stage1/steps.json",
    "stage1/status.json",
    "stage1/execution.json",
    "points.json",
    "trajectory.json",
    "result.json",
    "process.py",
    "compiled.json",
    "tree.json",
    "program.st",
    "execution-bound.json",
    "task-spec.json",
    "run.json",
    "runtime.jsonl",
    "node-map.json",
    "binding-map.json",
    "call-map.json",
    "schedule.json",
    "ports.json",
    "scene.bundle.json",
)
VIEWS = {
    "A": ("accepted",),
    "B": ("accepted",),
    "C": ("question", "accepted"),
    "D": ("reuse", "accepted"),
    "E": ("revision", "accepted"),
    "N": ("blocked",),
}
EXAMPLES = {
    "A-S04": "accepted",
    "B-W05": "confirmation",
    "C-S08": "question",
    "D-S03": "reuse",
    "D-S04": "confirmation",
    "B-W01": "confirmation",
    "E-S03": "revision",
    "N-S06": "blocked",
}
DOC_FILES = (
    "index.html",
    "results.csv",
    "trials.csv",
    "attempts.csv",
    "additional-attempts.csv",
    "cases.json",
    "revisions.json",
    "summary.json",
)


def rows(file):
    with file.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def validate_name(value):
    check(re.fullmatch(r"[\w-]+", value), "不安全的证据名")
    return value


class Bundle:
    def __init__(self, path):
        self.path = path
        self.zip = ZipFile(path.with_suffix(".partial"), "w")
        self.files = {}

    def add(self, file, key, optional=False):
        if optional and not file.is_file():
            return
        data = file.read_bytes()
        if file.suffix != ".png":
            check(not SENSITIVE.search(data), "存在非公开数据 · " + key)
        check(key not in self.files, "重复文件 · " + key)
        self.files[key] = digest(data)
        self.zip.writestr(ZipInfo(key), data, compress_type=ZIP_DEFLATED, compresslevel=5)

    def close(self):
        self.zip.writestr(ZipInfo("sha256.json"), encode(self.files), compress_type=ZIP_DEFLATED)
        self.zip.close()
        self.path.with_suffix(".partial").replace(self.path)
        print(self.path.name, len(self.files), self.path.stat().st_size, flush=True)


def build():
    summary = read(OUT / "summary.json")
    check(not summary["preview"] and summary["completed"] == 121, "未完成同版复验")
    for mode in NAMES:
        archive = Bundle(OUT / ("evidence-" + mode + ".zip"))
        for case in summary["cases"]:
            if case["mode"] != mode:
                continue
            key, tid = validate_name(case["caseId"]), validate_name(case["trialId"])
            trial = RUNS / key / tid
            for name in ("web.json", "events.json", "verified.json"):
                archive.add(trial / name, key + "/" + name)
            for view in VIEWS[mode]:
                archive.add(trial / (view + ".png"), key + "/" + view + ".png")
            if key in EXAMPLES:
                write_file(OUT / "screens" / (key + ".png"), (trial / (EXAMPLES[key] + ".png")).read_bytes())
            for job in case["jobs"]:
                jid = validate_name(job["jobId"])
                folder = JOBS / jid
                prefix = key + "/jobs/" + jid + "/"
                for filename in JOB_FILES:
                    archive.add(folder / filename, prefix + filename, optional=True)
                if job["status"] == "ready":
                    for filename in ("acceptance.json", "runtime.jsonl", "audit.json"):
                        archive.add(
                            trial / "independent" / jid / filename,
                            key + "/independent/" + jid + "/" + filename,
                            optional=filename == "audit.json" and jid != case["jobId"],
                        )
        archive.close()
    prior = Bundle(OUT / "prior-trials.zip")
    for t in rows(OUT / "trials.csv"):
        if t["phase"] == "final":
            continue
        key, tid = validate_name(t["caseId"]), validate_name(t["trialId"])
        prefix = key + "/" + tid + "/"
        trial = RUNS / key / tid
        for filename in ("web.json", "events.json", "verified.json"):
            prior.add(trial / filename, prefix + filename, optional=filename != "web.json")
        if t["browserPassed"] != "True":
            prior.add(trial / "failed.png", prefix + "failed.png", optional=True)
            for job in read(trial / "web.json").get("jobs", []):
                jid = validate_name(job["jobId"])
                for f in ("input.json", "result.json", "execution-bound.json", "process.py", "runtime.jsonl"):
                    prior.add(JOBS / jid / f, prefix + jid + "/" + f, optional=True)
    prior.close()
    index = {}
    extras = [
        k
        for k in (
            "production/intake.json",
            "production/repair-review.json",
            "production/bounds.json",
            "production/bounds.zip",
            "production/entry.png",
        )
        if (OUT / k).is_file()
    ]
    for name in (
        *DOC_FILES,
        *extras,
        "prior-trials.zip",
        *("evidence-" + m + ".zip" for m in NAMES),
        *("screens/" + k + ".png" for k in EXAMPLES),
    ):
        f = OUT / name
        index[name] = {"bytes": f.stat().st_size, "sha256": digest(f.read_bytes())}
    write_file(OUT / "manifest.json", json.dumps(index, indent=2, sort_keys=True).encode())


def files_ok(archive):
    checksums = json.loads(archive.read("sha256.json"))
    check(
        len(checksums) + 1 == len(archive.namelist())
        and set(archive.namelist()) == set(checksums) | {"sha256.json"},
        "压缩包目录不一致",
    )
    for name, sha in checksums.items():
        check(not Path(name).is_absolute() and ".." not in Path(name).parts, "不安全路径")
        data = archive.read(name)
        check(
            digest(data) == sha and (name.endswith(".png") or not SENSITIVE.search(data)),
            "内容不匹配 · " + name,
        )
    return len(checksums)


def verify(out):
    for key, entry in read(out / "manifest.json").items():
        check(not Path(key).is_absolute() and ".." not in Path(key).parts, "证据路径异常")
        data = (out / key).read_bytes()
        check(len(data) == entry["bytes"] and digest(data) == entry["sha256"], "产物摘要不一致 · " + key)
        if not key.endswith((".zip", ".png")):
            check(not SENSITIVE.search(data), "产物中包含非公开字段")
    report = read(out / "summary.json")
    inputs = {r["caseId"]: r for r in read(out / "cases.json")["cases"]}
    check(
        not report["preview"] and report["fixtureSHA256"] == digest((out / "cases.json").read_bytes()),
        "输入摘要不一致",
    )
    check(
        len(inputs) == len(report["cases"]) == 121 and set(inputs) == {r["caseId"] for r in report["cases"]},
        "用例与清单不一致",
    )
    check(Counter(r["outcome"] for r in report["cases"]) == {"verified": 120, "blocked": 1}, "通过数不一致")
    bills = rows(out / "attempts.csv")
    extra = rows(out / "additional-attempts.csv")
    check(
        len({x["attemptId"] for x in bills + extra}) == len(bills) + len(extra) == report["overall"]["calls"],
        "补充核查与主批次用量对账失败",
    )
    if "production" in report["additional"]:
        with ZipFile(out / "production/bounds.zip") as bounds:
            files_ok(bounds)
            check(
                json.loads(bounds.read("bounds.json")) == report["additional"]["production"],
                "生产构建对照不一致",
            )
    trials = rows(out / "trials.csv")
    index = {r["trialId"]: r for r in trials}
    ids = defaultdict(set)
    check(
        len({x["attemptId"] for x in bills}) == len(bills) == report["all"]["calls"]
        and [int(b["number"]) for b in bills] == list(range(1, len(bills) + 1)),
        "模型请求漏记或重复",
    )
    for bill in bills:
        t = index[bill["trialId"]]
        check(
            bill["caseId"] == t["caseId"]
            and bill["phase"] == t["phase"]
            and bill["model"] == MODEL
            and bill["provider"] == "llm"
            and bill["outcome"] in ("ok", "failed", "timeout", "cancelled"),
            "模型请求归属或终态错误",
        )
        ids[bill["trialId"]].add(bill["attemptId"])
    check(all(int(t["calls"]) == len(ids[t["trialId"]]) for t in trials), "试次请求数不匹配")
    check(
        sum(b["phase"] != "development" for b in bills) == report["releaseUsage"]["calls"], "同版请求数不匹配"
    )
    archives = 0
    for mode in NAMES:
        with ZipFile(out / ("evidence-" + mode + ".zip")) as bundle:
            archives += files_ok(bundle)
            for case in report["cases"]:
                if case["mode"] != mode:
                    continue
                key = case["caseId"]

                def fetch(path):
                    return bundle.read(key + "/" + path)

                w, frames, checks = (json.loads(fetch(f)) for f in ("web.json", "events.json", "verified.json"))
                check(
                    w["buildId"] == report["release"]
                    and w["caseId"] == key
                    and w["passed"]
                    and checks["outcome"] == case["outcome"]
                    and w["trialId"] == case["trialId"]
                    and ids[w["trialId"]] == {x["usage"]["attemptId"] for x in frames if x.get("usage")},
                    key + " 版本或请求不一致",
                )
                check(
                    [x["text"] for x in frames if x["type"] == "user"] == inputs[key]["messages"]
                    and all(p["scope"] == "auto" and not p["reuse"] for p in w["sent"]),
                    key + " 普通发送校验失败",
                )
                job = "jobs/" + case["jobId"] + "/"
                result = json.loads(fetch(job + "result.json"))
                check(
                    result["orderHash"] == case["orderHash"] and result["snapshotHash"] == case["snapshotHash"],
                    key + " 订单或现场不同",
                )
                if mode == "N":
                    check(
                        result["error"]["code"] == "TARGET_UNREACHABLE"
                        and result["error"]["reference"] == "STORE.slot4"
                        and not case["confirmations"]
                        and key + "/" + job + "process.py" not in bundle.namelist(),
                        key + " 阻断不符",
                    )
                    continue
                replay = json.loads(fetch("independent/" + case["jobId"] + "/acceptance.json"))
                journal = fetch(job + "runtime.jsonl")
                events = [json.loads(line) for line in journal.splitlines() if line]
                check(
                    digest(journal) == case["journal"]
                    and events[-1]["type"] == "accept"
                    and events[-1]["runId"] == case["runId"]
                    and events[-1]["tick"] == case["tick"] == replay["ticks"]
                    and sum(x["type"] == "delivery" for x in events)
                    == case["delivered"]
                    == inputs[key]["expected"]["total"]
                    and replay["runId"] == case["replayId"] != case["runId"]
                    and replay["verified"],
                    key + " 验收记录不匹配",
                )
                src = fetch(job + "process.py")
                points = json.loads(fetch(job + "points.json"))
                points_sha = points.pop("candidate_sha256")
                check(
                    digest(src) == case["sourceHash"] == replay["sourceHash"] == result["compiled"]["hash"]
                    and digest(fetch(job + "task-spec.json")) == case["goalHash"]
                    and digest(points)
                    == points_sha
                    == case["pointsHash"]
                    == result["compiled"]["pointsHash"]
                    == replay["candidate"],
                    key + " 程序、点表或任务书不一致",
                )
                if mode == "E":
                    orig_id = w["jobs"][-2]["jobId"]
                    old = "jobs/" + orig_id + "/"
                    neg = json.loads(fetch("independent/" + orig_id + "/acceptance.json"))
                    before = fetch(old + "process.py")
                    check(
                        neg["status"] == "failed"
                        and not neg["verified"]
                        and not neg["resources"]
                        and neg["ticks"] == case["faultTick"]
                        and neg["runId"] == case["reproducedRun"]
                        and neg["sourceHash"] == case["oldHash"] == digest(before)
                        and before.replace(b", execution_limit_ms=1)", b")", 1) == src
                        and fetch(old + "task-spec.json") == fetch(job + "task-spec.json")
                        and fetch(old + "points.json") == fetch(job + "points.json"),
                        key + " 故障修订不一致",
                    )
    with ZipFile(out / "prior-trials.zip") as prior:
        archives += files_ok(prior)
        for t in trials:
            if t["phase"] != "final":
                item = json.loads(prior.read(t["caseId"] + "/" + t["trialId"] + "/web.json"))
                check(item["buildId"] == t["buildId"] and item["caseId"] == t["caseId"], "历史试次不对应")
    print(
        "Verified",
        len(inputs),
        "cases,",
        len(trials),
        "trials,",
        len(bills),
        "requests,",
        archives,
        "evidence files",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", type=Path, metavar="FOLDER", help="verify an existing export without the local jobs folder"
    )
    args = parser.parse_args()
    if args.check:
        verify(args.check)
    else:
        validate_name(SUITE)
        build()
        verify(OUT)


if __name__ == "__main__":
    main()
