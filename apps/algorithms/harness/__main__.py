"""Run one job in a fresh interpreter and stream bounded JSON lines to the parent."""

from pathlib import Path
import json
import re
import sys
from algorithms.contracts import APPS, read, require, digest, save
from .runner import run


def emit(stage, message, **data):
    print(json.dumps({"stage": stage, "message": message, **data}, ensure_ascii=False), flush=True)


def start():
    folder = Path(sys.argv[1]).resolve()
    require(folder.parent == (APPS / ".agentic/jobs").resolve(), "PATH", "任务目录不一致")
    config = read(folder / "input.json")
    snapshot = read(folder / "snapshot.json")
    require(
        digest((folder / "snapshot.json").read_bytes()) == config["snapshotHash"], "STALE", "场景快照已变化"
    )
    prior = config.get("resume")
    if prior:
        require(re.fullmatch(r"[0-9a-f-]{36}", prior), "PATH", "原任务编号无效")
    run(
        folder,
        snapshot,
        config["order"],
        config["mode"],
        config["provider"],
        emit,
        folder.parent / prior if prior else None,
        config.get("controlCall", False),
        submission_hash=config["snapshotHash"],
        parent_job_id=config.get("parentJobId"),
        trial_limit_ms=config.get("trialLimitMs"),
    )


if __name__ == "__main__":
    start()
