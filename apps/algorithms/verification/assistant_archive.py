"""Export only allowlisted samples, traces and versioned artifacts for the 018 report."""
from __future__ import annotations

import json
import os
import re
from zipfile import ZipFile, ZIP_DEFLATED

from algorithms.contracts import APPS, read, require, digest

BATCH = os.environ["AC_ASSISTANT_SUITE"]
require(re.fullmatch(r"[\w-]+", BATCH), "PATH", "无效批次")
EVIDENCE = APPS / "docs/development-plans/evidence/018" / BATCH
SAVED = APPS / ".agentic/assistant/runs" / BATCH
JOBS = APPS / ".agentic/jobs"
ARTIFACTS = (
    "snapshot.json", "input.json", "observation/scene.json", "observation/id-map.json",
    "observation/top.png", "observation/oblique.png", "sag.json", "stage1/steps.json",
    "stage1/status.json", "stage1/execution.json", "result.json", "points.json",
    "trajectory.json", "process.py", "task-spec.json", "tree.json", "compiled.json",
    "call-map.json", "binding-map.json", "node-map.json", "ports.json", "schedule.json",
    "program.st", "scene.bundle.json", "runtime.jsonl", "events.jsonl",
)
SENSITIVE = re.compile(rb"(?:sk-[A-Za-z0-9_-]{18,}|tvly-[\w-]{14,}|Bearer\s+[A-Za-z0-9._-]{14,}|\"(?:reasoning_content|api_key|thinking\.delta)\")",re.I)


def package():
    summary = read(EVIDENCE / "summary.json")
    require(summary["releasePass"] and summary["unassigned"] == 0, "INCOMPLETE", "请先完成正式验收与调用对账")
    seen = {}
    with ZipFile(EVIDENCE / "evidence.zip", "w", ZIP_DEFLATED, compresslevel=6) as archive:
        def include(src, name):
            if not src.is_file():
                return
            data = src.read_bytes()
            if src.suffix != ".png":
                require(not SENSITIVE.search(data), "PRIVATE", "检查到非公开字段 " + name)
            require(name not in seen and ".." not in name, "DUPLICATE", name)
            seen[name] = digest(data)
            archive.writestr(name, data)

        include(APPS / "scripts/check-assistant-evidence.py", "check-assistant-evidence.py")
        for name in ("manifest.json", "summary.json", "cases.json", "cases.csv", "trials.json", "model-requests.jsonl", "attempts.csv"):
            include(EVIDENCE / name, name)
        for row in read(EVIDENCE / "trials.json"):
            case_id, trial_id = row["caseId"], row["trialId"]
            trial = SAVED / case_id / trial_id
            kind = row["level"]
            prefix = f"{kind}/{case_id}/{trial_id}/"
            for f in ("web.json","events.json","verified.json","failed.png","interrupted.json"):
                include(trial / f, prefix + f)
            if not row.get("proof"):
                continue
            for f in ("assembly.png","plan.png","running.png","accepted.png"):
                include(trial / f, prefix + f)
            for entry in row.get("jobs", []):
                name = entry["jobId"]
                require(re.fullmatch(r"[a-f0-9-]{36}",name), "ID", "非法作业号")
                folder = JOBS / name
                job_kind = "plan" if entry["status"] != "ready" else "generation"
                for f in ARTIFACTS:
                    include(folder / f, prefix + job_kind + "/" + f)
            for f in ("acceptance.json","runtime.jsonl","audit.json"):
                include(trial / "recheck" / row["jobId"] / f, prefix + "independent/" + f)
        for case in ("_chat", "_runtime"):
            for check in (SAVED / case).glob("*/check.json"):
                for file in ("check.json","paused.png","conversation.png","completed.png"):
                    include(check.parent / file, "auxiliary/" + case + "/" + check.parent.name + "/" + file)
        archive.writestr("sha256.json", json.dumps(seen,indent=2))
    with ZipFile(EVIDENCE / "evidence.zip") as archive:
        assert archive.testzip() is None
        assert all(digest(archive.read(f)) == sha for f,sha in seen.items())
    print("Verified", len(seen), "files", (EVIDENCE / "evidence.zip").stat().st_size, "bytes")


if __name__ == "__main__":
    package()
