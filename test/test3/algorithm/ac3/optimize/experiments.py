"""Paired first-draft study on the original 18 positive cases and the original admission control."""

from __future__ import annotations
from collections import Counter
import json
from ac3.core import read, write, sha, require
from ac3.datasets.inputs import source, POSITIVES
from ac3.generation.model import ask, ledger, CAP
from ac3.generation.tree import walk
from .common import batch, freeze_files, prior_json, previous, case_file, recheck
from .planning import network, decode, messages, canonical

STUDY_FILES = ["graph.py", "cells.py", "assembly.py", "transport.py", "planning.py", "experiments.py"]
PROTOCOL = dict(
    name="generation-v2",
    scope=list(POSITIVES),
    repeats=3,
    model="qwen3.8-flash",
    temperature=0.3,
    variants=["rules", "raw", "constrained"],
    reuse="byte and execution fingerprint identical only",
    proposals="one model response per case and trial; no execution feedback before scoring",
    intervention="randomize presentation; project dependency and concurrency conflicts only; exact cover",
    score="same v1 full order and sites + temporal audit, 500000 ticks",
)


# Compare on the same messages, without requesting independent proposals for the ablation.
def request(x, g, trial):
    msg = messages(x, g)
    data = json.loads(msg[1]["content"])
    data["工步"].sort(key=lambda a: sha(["ac3-opt2", trial, x.id, a["id"]]))
    msg[1]["content"] = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return msg


def validate_input(x):
    require(not x.blocked, "Blocked input")
    require(
        all(t["behavior"] in x.devices[t["device"]]["skills"] for t in x.operations),
        "Missing planned capability",
    )


def infer(item, root, online):
    sid, trial = item
    x = source(sid).inputs
    validate_input(x)
    g = network(x)
    path = case_file(root, sid, "agent", trial)
    msg = request(x, g, trial)
    file = path / "answer.json"
    if file.exists():
        rec = read(file)
        require(read(path / "prompt.json")["messages"] == msg, "Stale question")
    else:
        require(online, "Missing model response; generation is opt-in")
        rec = ask(f"opt2/main/{sid}/{trial}", msg, path, limit=1800, retries=0)
    return dict(status=rec["status"])


def draw(root, *, online=False, workers=4):
    freeze_files(root, "generation", STUDY_FILES, PROTOCOL)
    blocked = source("S06").inputs
    require(blocked.blocked, "S06 should retain its known infeasibility")
    write(root / "generation/S06/block.json", blocked.blocked)
    todo = [(s, i) for i in range(1, 4) for s in POSITIVES]
    remaining = [
        item
        for item in todo
        if not (case_file(root, item[0], "agent", item[1]) / "answer.json").exists()
    ]
    if remaining:
        db = ledger()
        try:
            n = db.execute("select coalesce(max(n),0) from requests").fetchone()[0]
        finally:
            db.close()
        require(n + len(remaining) <= CAP, "Not enough authorized budget to finish this cohort")
    return batch(todo, lambda item: infer(item, root, online), workers)


def one(item, root):
    sid, method, trial = item
    f = source(sid)
    x = f.inputs
    g = network(x)
    path = case_file(root, sid, method, trial)
    if (path / "result.json").exists():
        r = read(path / "result.json")
        require(r["input"] == sha(x.raw()), "Changed input")
        return r
    entry = dict(case=sid, trial=trial, method=method, input=sha(x.raw()), blocks=len(g.nodes))
    if method == "rules":
        response = g.default()
    else:
        rec = read(case_file(root, sid, "agent", trial) / "answer.json")
        response = rec.get("parsed")
        entry.update(call=rec["n"], tokens=rec["usage"].get("total_tokens"), model_s=rec["seconds"])
    try:
        code, tree, notes = decode(x, response, g, constrained=method != "raw")
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        entry.update(passed=False, stage="generation", status="invalid", error=str(exc)[:220])
    else:
        write(path / "tree.json", tree)
        write(path / "scheduling.json", notes)
        entry.update(
            projected=notes["projected"],
            adjustments=len(notes["constraints"]),
            normalized=sha(canonical(x, tree)),
            actions=sum(n["kind"] == "invoke" for n, _ in walk(tree)),
        )
        entry.update(recheck(f, code, path))
    write(path / "result.json", entry)
    return entry


def evaluate_generation(root, workers=5):
    freeze_files(root, "generation", STUDY_FILES, PROTOCOL)
    items = [(s, "rules", 1) for s in POSITIVES]
    items.extend((s, m, i) for s in POSITIVES for i in range(1, 4) for m in ("constrained", "raw"))
    # Never start two workers for the same request simultaneously. The runner deduplicates identical jobs.
    return batch(items, lambda j: one(j, root), workers)
