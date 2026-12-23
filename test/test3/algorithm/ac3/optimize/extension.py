"""Additional paired test on the archived failures not chosen for the 18-case panel."""

from ac3.core import require, read, write, sha
from ac3.datasets.inputs import source
from ac3.experiments.assess import cached
from ac3.verification.repair import local
from ac3.verification.inspect_dsl import diagnose

from .cohort import measure, first_cases
from .repair_study import extra_inputs, repair_pair, LOCK, SETTINGS
from .cardinality import validate, PARAMS
from .common import freeze_files, batch


def offline_v1(item, root):
    """Original local_rule + motion_edits, model-free control only, never a substitute for R3."""
    code = item["code"]
    dest = root / "legacy-local" / item["uid"]
    file = dest / "verdict.json"
    if file.exists():
        r = read(file)
        require(r["initial"] == sha(code), "Changed initial")
        return r
    f = source(item["case"])
    trace = dict(issues=item["issues"])
    history = []
    success = False
    for i in range(1, 3):
        folder = dest / str(i)
        try:
            candidate, info = local(f.inputs, code, trace, "R3", folder, "offline", i, False)
            if not candidate:
                break
            verdict = measure(f, code, candidate, [info], folder)
        except (
            SyntaxError,
            ValueError,
            RecursionError,
            KeyError,
            TypeError,
            IndexError,
            AttributeError,
            StopIteration,
        ) as exc:
            history.append(dict(passed=False, status="invalid_edit", error=str(exc)[:160]))
            break
        history.append(verdict)
        if verdict["passed"]:
            success = True
            break
        if not verdict.get("key"):
            break
        code = candidate
        meta, d = cached(verdict["key"])
        trace = diagnose(f.inputs, code, meta, d)
    result = dict(
        uid=item["uid"],
        case=item["case"],
        initial=sha(item["code"]),
        passed=success,
        rounds=len(history),
        history=history,
    )
    write(file, result)
    return result


def finalize(item, root):
    v2 = repair_pair(item, root)
    v3 = validate(item, root)
    require(v2["initial"] == v3["initial"], "Different source")
    return v3


def execute(root, method, workers=4):
    freeze_files(root, "repair", LOCK, SETTINGS)
    freeze_files(root, "refinement", ["cardinality.py"], PARAMS)
    if method == "v1":
        return batch(extra_inputs(), lambda item: offline_v1(item, root), workers)
    if method == "v3":
        extras = sorted(extra_inputs(), key=lambda it: it["case"] == "S02")
        require(len(extras) == 145, "Missing cases")
        return batch(extras, lambda item: validate(item, root), workers)
    if method == "finish":
        return batch(first_cases(), lambda item: finalize(item, root), workers)
    if method == "all":
        return batch(first_cases() + extra_inputs(), lambda item: finalize(item, root), workers)
    raise ValueError(method)
