"""Consume immutable initial submissions while other model calls are in flight."""

from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import time

from ac3.core import read, write, sha, require
from ac3.datasets.inputs import source
from ac3.simulation.replay import run
from .generate import path, enumerate_jobs


def replay_submission(folder, *, dry=False):
    rec = read(folder / "initial.json")
    if rec["status"] != "generated":
        return rec["status"]
    code = (folder / "process.py").read_bytes().decode()
    fixture = source(rec["case"])
    require(
        sha(code) == rec["source"] and sha(fixture.inputs.raw()) == rec["input"], "Submission changed"
    )
    start = time.monotonic()
    meta, _ = run(fixture, code, dry=dry)
    write(
        folder / ("compile.json" if dry else "execution.json"),
        {
            "key": meta["key"],
            "stage": meta["stage"],
            "status": meta.get("status", "compiled"),
            "error": meta.get("error"),
            "source": meta["source"],
            "recorded": time.time(),
            "invocation_seconds": time.monotonic() - start,
        },
    )
    return meta.get("status", "compiled")


def replay_pending(root, *, cases, methods, repeats, workers=4, stream=False, dry=False):
    jobs = [path(root, *item) for item in enumerate_jobs(cases, methods, repeats)]
    remaining = set(jobs)
    active = {}
    errors = []
    progress = time.monotonic()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while remaining or active:
            for folder in jobs:
                if len(active) >= workers * 2:
                    break
                if folder in remaining and (folder / "initial.json").exists():
                    active[pool.submit(replay_submission, folder, dry=dry)] = folder
                    remaining.remove(folder)
                    progress = time.monotonic()
            if not active:
                if not stream or time.monotonic() - progress > 1200:
                    break
                time.sleep(3)
                continue
            completed, _ = wait(active, timeout=4, return_when=FIRST_COMPLETED)
            for task in completed:
                folder = active.pop(task)
                try:
                    print("replay", folder.relative_to(root), task.result(), flush=True)
                except Exception as exc:
                    errors.append([str(folder.relative_to(root)), str(exc)])
                    print("infra", errors[-1], flush=True)
    if remaining or errors:
        write(
            root / "replay-missing.json",
            dict(errors=errors, not_created=[str(p.relative_to(root)) for p in sorted(remaining)]),
        )
        raise RuntimeError(
            f"Incomplete runs: {len(remaining)} missing submissions, {len(errors)} infrastructure errors"
        )
