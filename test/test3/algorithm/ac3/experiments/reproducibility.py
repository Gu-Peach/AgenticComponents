"""Prove repeatability of generation backend separately from LLM sampling."""

from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
from ac3.core import read, sha, lines, require
from ac3.datasets.inputs import source
from ac3.generation.tree import emit, assign_ids
from ac3.generation.catalog import extract, tree_from_answer
from ac3.generation.submit import body_source
from ac3.simulation.replay import run
from .assess import cached


def reproduce(f, folder):
    """Re-lower from the saved model response, not from the previous tree.json."""
    info = read(folder / "initial.json")
    x = f.inputs
    if info["status"] != "generated":
        return None
    head, default, catalog, loops = extract(x)
    if info["method"] == "B0":
        program = emit(x.scene, head, assign_ids(default))
    else:
        answer = read(folder / "model/answer.json")["parsed"]
        if info["method"] in ("A2", "B1"):
            program = body_source(x, head, answer)
        else:
            tree = tree_from_answer(x, answer, catalog, loops, info["method"])
            program = emit(x.scene, head, tree)
    stored = info["source"]
    require(sha(program) == stored == sha(folder / "process.py"), "Source cannot be reproduced")
    prior, _ = cached(read(folder / "assessment.json")["key"])
    again, _ = run(f, program, dry=True, replicate=2)
    same = prior["compiled"] == again["compiled"]
    if prior["compiled"]:
        same = (
            same
            and prior["program_hash"] == again["program_hash"]
            and prior["bundle"] == again["bundle"]
        )
    else:
        same = same and prior["error"] == again["error"]
    return dict(
        case=x.id,
        method=info["method"],
        trial=info["trial"],
        source=stored,
        source_equal=True,
        original=prior["key"],
        repeated=again["key"],
        compiled=prior["compiled"],
        same=bool(same),
    )


def check(root, workers=4):
    files = [
        *root.glob("generation/*/*/*/initial.json"),
        *root.glob("transfer/generation/*/*/*/initial.json"),
    ]

    def check_one(p):
        return reproduce(source(read(p)["case"]), p.parent)

    with ThreadPoolExecutor(workers) as pool:
        data = [r for r in pool.map(check_one, sorted(files)) if r is not None]
    lines(root / "determinism.jsonl", data)
    return data
