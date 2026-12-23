"""Versioned repair experiments on the identical first submission. No changes to original files."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import time
import traceback

from ac3.core import WORK, write, read, sha, require
from ac3.datasets.inputs import source
from ac3.experiments.assess import evaluate, initial
from ac3.verification.feedback import regenerate, record_change
from .generate import path

REPAIR_GROUPS = ("R0", "R1", "R2", "R3", "A3", "A4", "A5")
ASSIGN = {"B1": "R1", "B3": "R2", "M": "R3"}


def body(folder):
    return (
        (folder / "process.py").read_bytes().decode("utf-8") if (folder / "process.py").exists() else ""
    )


def repair(f, first, method, dest, *, online=False, rounds=2):
    """Common stop rule: first independently accepted candidate, or exhaustion."""
    x = f.inputs
    require(method in REPAIR_GROUPS and 1 <= rounds <= 2, "Unknown repair policy or budget")
    start = time.monotonic()
    before = read(first / "assessment.json")
    initial_diagnostics = read(first / "diagnosis.json")
    original = body(first)
    require(not before["complete"] and not x.blocked, "Repair requires an admissible failed input")
    require(not (first / "reference.flag").exists(), "Reference fixtures may not enter model runs")
    previous = first
    trace = initial_diagnostics
    history = []
    report = dest / "repair.json"
    if report.exists():
        prev = read(report)
        require(
            prev["input"] == sha(original) and prev["method"] == method and prev["budget"] == rounds,
            "Changed repair input",
        )
        return prev
    code = original
    for attempt in range(1, rounds + 1):
        p = dest / f"r{attempt}"
        tag = f"repair/{x.id}/{method}/{sha(str(dest))[:12]}/{attempt}"
        if (p / "revision.json").exists():
            entry = read(p / "revision.json")
            require(entry["parent"] == sha(code), "Broken revision link")
        else:
            prior = None
            if not code and (previous / "model/answer.json").exists():
                prior = read(previous / "model/answer.json").get("text", "")
            if method in ("R3", "A3", "A5") and code:
                from ac3.verification.repair import local

                changed, action = local(x, code, trace, method, p, tag, attempt, online)
            else:
                require(online, "This method needs explicit --online")
                changed, action = regenerate(x, method, code, trace, p, tag, prior)
            entry = dict(
                round=attempt, parent=sha(code), action=action, lines=record_change(p, code, changed)
            )
            if changed:
                write(p / "process.py", changed)
                current, diag = evaluate(f, p, changed, cross=method != "A5")
                entry.update(
                    source=sha(changed),
                    status=current["status"],
                    stage=current["stage"],
                    passed=current["complete"],
                    key=current["key"],
                )
            else:
                message = action.get("error", "No candidate")
                write(
                    p / "diagnosis.json",
                    dict(issues=[dict(layer="L1", code="invalid_output", message=message)], edges=[]),
                )
                write(
                    p / "assessment.json", dict(complete=False, status="invalid_output", error=message)
                )
                entry.update(source=None, status="invalid_output", stage="generation", passed=False)
            write(p / "revision.json", entry)
        history.append(entry)
        code = body(p)
        if entry["source"]:
            require(entry["source"] == sha(code), "Revision contents changed")
        trace = read(p / "diagnosis.json")
        previous = p
        if entry["passed"] or entry["action"].get("type") == "unresolved":
            break
    success = history[-1]["passed"]
    result = dict(
        case=x.id,
        input=sha(original),
        method=method,
        budget=rounds,
        passed=success,
        seconds=time.monotonic() - start,
        rounds=len(history),
        history=history,
        final=sha(code) if success else None,
    )
    if success:
        write(dest / "final/process.py", code)
    write(report, result)
    return result


def pipeline(root, cases, methods=("B1", "B3"), repeats=3, *, workers=4, online=False):
    queue = []
    for case in cases:
        for method in methods:
            for i in range(1, repeats + 1):
                folder = path(root, case, method, i)
                if not (folder / "initial.json").exists():
                    continue
                if read(folder / "initial.json")["status"] == "blocked":
                    continue
                if (
                    read(folder / "initial.json")["status"] == "generated"
                    and not (folder / "execution.json").exists()
                ):
                    continue
                queue.append((case, method, i, folder))

    def run_one(item):
        case, method, i, first = item
        f = source(case)
        result = initial(f, first)
        if result["complete"]:
            return "initial"
        m = ASSIGN[method]
        dest = first / "repairs" / m
        verdict = repair(f, first, m, dest, online=online)
        return ("pass" if verdict["passed"] else "fail", verdict["rounds"])

    process(queue, run_one, workers, root / "pipeline-errors.json")


def process(queue, func, workers, log):
    errors = []
    with ThreadPoolExecutor(workers) as pool:
        tasks = {pool.submit(func, item): item for item in queue}
        for i, task in enumerate(as_completed(tasks), 1):
            label = tasks[task][:3]
            try:
                print(i, len(tasks), label, task.result(), flush=True)
            except Exception as exc:
                errors.append(
                    dict(job=str(label), error=str(exc)[:250], trace=traceback.format_exc()[-750:])
                )
                print("infrastructure", errors[-1], flush=True)
                if len(errors) >= 6:
                    for t in tasks:
                        t.cancel()
                    break
    if errors:
        write(log, errors)
        raise RuntimeError(f"{len(errors)} incomplete experiments")
