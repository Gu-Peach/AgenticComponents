"""Paired first submissions. A run resumes from frozen answers without calling the model again."""

from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import traceback

from ac3.core import ALG, WORK, write, sha, read, require
from ac3.generation.submit import generate, GROUPS
from ac3.datasets.inputs import source, BASE_CASES


def path(root, case, method, trial):
    return root / "generation" / case / method / f"{trial:02d}"


def enumerate_jobs(cases, methods, repeats):
    for i in range(1, repeats + 1):
        for s in cases:
            for method in methods:
                if method == "B0" and i > 1:
                    continue
                yield s, method, i


def lock(root):
    files = [p for p in (ALG / "ac3" / "generation").glob("*.py")]
    files.extend([ALG / "ac3" / "core.py", ALG / "ac3" / "datasets" / "inputs.py"])
    record = {p.name: sha(p) for p in sorted(files)}
    location = root / "generator-version.json"
    if location.is_file():
        require(read(location) == record, "Generator changed after experiment freeze")
    else:
        write(location, record)


def launch(root, *, cases=BASE_CASES, methods=GROUPS, repeats=3, online=False, workers=4):
    lock(root)
    jobs = list(enumerate_jobs(cases, methods, repeats))

    def do(item):
        case, method, i = item
        x = source(case).inputs
        r = generate(x, method, i, path(root, *item), allow_model=online)
        return r

    errors = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        tasks = {pool.submit(do, item): item for item in jobs}
        for n, task in enumerate(as_completed(tasks), 1):
            item = tasks[task]
            try:
                rec = task.result()
                print(
                    n,
                    len(jobs),
                    *item,
                    rec["status"],
                    rec.get("tokens"),
                    rec.get("error", ""),
                    flush=True,
                )
            except Exception as exc:
                msg = str(exc)[:300]
                print(n, "infrastructure", *item, msg, flush=True)
                errors.append([item, msg])
                if len(errors) >= 8:
                    for q in tasks:
                        q.cancel()
                    break
    if errors:
        write(root / "generation-errors.json", errors)
        raise RuntimeError(f"{len(errors)} infrastructure errors")
