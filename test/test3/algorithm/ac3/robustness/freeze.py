"""Immutable submissions for paired replays. Do not load reference source on the generation path."""

from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor, as_completed
from ac3.core import WORK, read, write, sha, require
from ac3.datasets.inputs import source
from ac3.simulation.replay import run
from .conditions import conditions


def freeze(f, code, root, key, origin):
    material = root / "frozen" / f.inputs.id / sha(code)
    if not (material / "freeze.json").exists():
        m, _ = run(f, code, dry=origin == "reference")
        require(m["compiled"], "A frozen program must compile")
        hashes = {
            "process": sha(code),
            "compiled": m["program_hash"],
            "task": sha(m["task"]),
            "goal": m["hashes"]["task-spec.json"],
            "model": m["model"],
            "points": sha(f.inputs.points),
            "inputs": sha(f.inputs.raw()),
            "feed_assignment": sha(m["feeds"]),
            "contracts": f.inputs.hashes["contracts"],
            "environment": m["hashes"],
            "engine": m["request"]["version"],
        }
        write(material / "process.py", code)
        write(
            material / "freeze.json",
            dict(
                case=f.inputs.id, hashes=hashes, digest=sha(hashes), source_key=key, first_origin=origin
            ),
        )
    packet = read(material / "freeze.json")
    require(
        packet["hashes"]["process"] == sha(code) == sha(material / "process.py")
        and packet["digest"] == sha(packet["hashes"])
        and packet["hashes"]["inputs"] == sha(f.inputs.raw()),
        "Changed freeze record",
    )
    return material


def verify_overlay(meta, packet, condition):
    h = packet["hashes"]
    require(
        meta["source"] == h["process"] and meta["request"]["version"] == h["engine"], "Version changed"
    )
    if not meta["compiled"]:
        return
    require(
        h["compiled"] == meta["program_hash"]
        and sha(meta["task"]) == h["task"]
        and meta["model"] == h["model"]
        and meta["hashes"]["task-spec.json"] == h["goal"]
        and sha(meta["feeds"]) == h["feed_assignment"],
        "Control program changed in stress test",
    )
    changed = {
        name
        for name in set(h["environment"]) | set(meta["hashes"])
        if h["environment"].get(name) != meta["hashes"].get(name)
    }
    allowed = set()
    if condition.get("parameter"):
        allowed.add(f"device/{condition['device']}.json")
    if condition.get("offset_m"):
        allowed.add("scene.json")
    require(changed == allowed, f"Unexpected overlay {changed} expected {allowed}")


def execute(f, material, condition):
    packet = read(material / "freeze.json")
    code = (material / "process.py").read_bytes().decode()
    require(sha(code) == packet["hashes"]["process"], "Modified frozen program")
    meta, _ = run(f, code, condition, replicate=1)
    verify_overlay(meta, packet, condition)
    write(
        material / (condition["id"] + ".run.json"),
        dict(condition=condition, key=meta["key"], frozen=packet["digest"], status=meta.get("status")),
    )
    return meta["status"]


def launch(root, submissions, workers=5):
    """Group identical programs before scheduling; results link back to every attempt."""
    queue = {}
    for case, code, key, origin in submissions:
        queue.setdefault((case, sha(code)), (code, key, origin))
    failures = []
    with ThreadPoolExecutor(workers) as pool:
        jobs = {}
        for (case, digest), (code, key, origin) in queue.items():
            f = source(case)
            material = freeze(f, code, root, key, origin)
            for cond in conditions(f.inputs):
                dest = material / (cond["id"] + ".run.json")
                if not dest.exists():
                    jobs[pool.submit(execute, f, material, cond)] = (case, digest[:9], cond["id"])
        for job in as_completed(jobs):
            try:
                print("fixed", *jobs[job], job.result(), flush=True)
            except Exception as exc:
                failures.append([jobs[job], str(exc)])
                print("fixed-error", failures[-1], flush=True)
    if failures:
        write(root / "fixed-errors.json", failures)
        raise RuntimeError("Check fixed-errors.json")
