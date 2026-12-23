"""Out-of-cohort controls. These do not use any additional model requests."""

from __future__ import annotations

import ast
from collections import Counter
from ac3.core import write, read, sha, require
from ac3.datasets.inputs import source
from ac3.datasets.transfer import TRANSFER
from ac3.datasets.repairs import CELLS, mutation
from ac3.verification.inspect_dsl import parse, keywords, diagnose
from ac3.verification.repair import local_rule
from .repair_study import repair_pair
from .cohort import measure
from .experiments import validate_input
from .common import case_file, batch, recheck
from .planning import network, decode


def replay_transfer(item, root):
    sid, trial = item
    x = source(sid).inputs
    target = root / "transfer" / sid / str(trial)
    if (target / "result.json").exists():
        r = read(target / "result.json")
        require(r["input"] == sha(x.raw()), "Changed transfer input")
        return r
    profile = dict(case=sid, trial=trial, input=sha(x.raw()))
    if x.blocked:
        profile.update(status="blocked", causes=x.blocked)
    else:
        validate_input(x)
        f = source(sid)
        graph = network(x)
        answer = read(case_file(root, x.scene, "agent", trial) / "answer.json")
        proposal = answer["parsed"].copy()
        # A shorter order may drop complete pallet waves. Only remove blocks no longer present.
        waves = [[k for k in w if k in graph.nodes] for w in proposal["waves"]]
        proposal["waves"] = [w for w in waves if w]
        text, tree, audit = decode(x, proposal, graph)
        write(target / "scheduling.json", audit)
        write(target / "tree.json", tree)
        profile.update(recheck(f, text, target), original_call=answer["n"])
    write(target / "result.json", profile)
    return profile


def transfers(root, workers=4):
    return batch(
        [(s, i) for s in TRANSFER for i in range(1, 2 if s.endswith("missing") else 4)],
        lambda args: replay_transfer(args, root),
        workers,
    )


def double(sid, structural, field):
    """Add an orthogonal payload fault to the independently defined D3/D4 family."""
    x = source(sid).inputs
    program, label = mutation(x, structural)
    tree, calls = parse(program)
    candidates = [c for c in calls if c.binding and c.get("material")]
    require(candidates, "A separate payload consumer is required")
    c = candidates[-1] if field == "owner" else candidates[0]
    payload = keywords(c.raw)["payload"]
    if field == "owner":
        alternative = next(d for d in x.devices if d != c.device)
        payload.args[0] = ast.Constant(alternative + "." + c.behavior)
    elif field == "missing":
        payload.keywords = [kv for kv in payload.keywords if kv.arg != "material"]
    else:
        raise ValueError("Unexpected defect")
    code = ast.unparse(ast.fix_missing_locations(tree)) + "\n"
    diagnostics = diagnose(x, code)["issues"]
    require(
        any(
            v["code"] == ("BINDING_OWNER" if field == "owner" else "MISSING_FIELD") for v in diagnostics
        ),
        "Second defect not applied",
    )
    return dict(
        uid=sha(["double", sid, sha(code)])[:16], case=sid, kind="double", code=code, issues=diagnostics
    )


def two_faults(root, workers=4):
    trials = [double(s, q, field) for s in CELLS for q in (3, 4) for field in ("owner", "missing")]
    require(len({a["uid"] for a in trials}) == len(trials), "Duplicate fault")

    def evaluate(item):
        f = source(item["case"])
        uid = item["uid"]
        folder = root / "repair" / uid
        before = recheck(f, item["code"], folder / "negative")
        require(not before["passed"], "Synthetic example unexpectedly valid")
        # A fixed single-edit control with no model resampling. Evaluate both with identical inputs.
        baseline = []
        old = item["code"]
        for k in (1, 2):
            issues = diagnose(f.inputs, old)["issues"]
            changed, action = local_rule(f.inputs, old, issues)
            if not changed:
                break
            evidence = measure(f, old, changed, [action], folder / f"one_at_time{k}")
            baseline.append(evidence)
            if evidence["passed"]:
                break
            old = changed
        write(folder / "single_edit_control.json", baseline)
        return repair_pair(item, root)

    return batch(trials, evaluate, workers)


def immutability_checks(root):
    from .common import previous
    from .patching import header

    checks = []
    with previous() as z:
        for file in root.glob("repair/*/verdict.json"):
            v = read(file)
            case = v["case"]
            orig = (file.parent / "initial.py").read_bytes().decode("utf-8")
            require(sha(orig) == v["initial"], "Changed initial program")
            if v.get("passed"):
                code = (file.parent / "final.py").read_bytes().decode("utf-8")
                require(sha(code) == v["source"] and header(orig) == header(code), "Modified order")
                checks.append(v["uid"])
    return checks
