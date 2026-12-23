"""Individual creation and repair without a network request or access to prior solutions."""

from __future__ import annotations
import ast
from pathlib import Path

from ac3.core import WORK, read, write, sha, require
from ac3.datasets.inputs import source
from ac3.experiments.assess import cached
from ac3.simulation.replay import engine_version
from ac3.verification.inspect_dsl import diagnose, parse
from . import alignment, cardinality, binding_repair
from .common import recheck, HERE
from .cohort import measure
from .experiments import request, validate_input
from .planning import network, decode


def emit_case(sid, trial, proposal=None):
    x = source(sid).inputs
    if x.blocked:
        return dict(case=sid, blocked=x.blocked)
    validate_input(x)
    graph = network(x)
    msg = request(x, graph, trial)
    if proposal is None:
        return dict(case=sid, trial=trial, messages=msg)
    content = read(proposal)
    require(isinstance(content, dict), "Expected a JSON object containing waves or parsed")
    if "parsed" in content:
        content = content["parsed"]
    code, tree, notes = decode(x, content, graph)
    dest = WORK / "opt2-single" / sid / "generation" / sha([x.raw(), content, sha(code)])
    write(dest / "proposal.json", content)
    write(dest / "messages.json", msg)
    write(dest / "scheduling.json", notes)
    write(dest / "tree.json", tree)
    write(dest / "process.py", code)
    return dict(case=sid, source=sha(code), path=str(dest / "process.py"), projected=notes["projected"])


def first_typed(f, item, root):
    """Produce only the first candidate. Never replay both competing second steps."""
    uid = item["uid"]
    initial = item["code"]
    write(root / "repair" / uid / "initial.py", initial)
    dest = root / "typed" / uid / "1"
    try:
        out, edits = binding_repair.normalize_and_patch(f.inputs, initial, item["issues"])
        base = initial
        if edits:
            try:
                parse(initial)
            except (ValueError, SyntaxError):
                base, _ = binding_repair.surface(initial)
                require(
                    base.splitlines()[0]
                    == ast.unparse(ast.parse(initial.splitlines()[0] + "\n    pass")).splitlines()[0],
                    "Changing the order is prohibited",
                )
                write(dest.parent / "syntax_normalized.py", base)
        stage = measure(f, base, out, edits, dest)
    except (
        SyntaxError,
        AttributeError,
        KeyError,
        IndexError,
        ValueError,
        TypeError,
        RecursionError,
        StopIteration,
    ) as exc:
        stage = dict(changed=False, passed=False, status="invalid_edit", error=str(exc)[:180])
    write(dest / "result.json", stage)
    return stage


def repair_one(sid, path, policy="main"):
    require(policy in ("main", "extended"), "Unknown policy")
    f = source(sid)
    x = f.inputs
    if x.blocked:
        return dict(case=sid, blocked=x.blocked)
    validate_input(x)
    require(Path(path).stat().st_size < 4_000_000, "Draft is too long")
    initial = Path(path).read_bytes().decode("utf-8")
    require(len(initial) < 1_000_000, "Draft is too long")
    versions = {p.name: sha(p) for p in HERE.glob("*.py")}
    uid = sha([sha(initial), sha(x.raw()), policy, versions, engine_version()])
    base = WORK / "opt2-single" / sid / policy
    dest = base / "cases" / uid
    raw = recheck(f, initial, dest / "initial")
    meta, trace = cached(raw["key"])
    diagnostics = diagnose(x, initial, meta, trace)
    write(dest / "diagnosis.json", diagnostics)
    report = dict(
        case=sid,
        policy=policy,
        initial=sha(initial),
        initial_key=raw["key"],
        first_pass=raw["passed"],
        folder=str(dest),
    )
    if raw["passed"]:
        report.update(passed=True, source=sha(initial), repair_type="unchanged", rounds=0)
        final = dest / "initial/process.py"
    else:
        item = dict(case=sid, uid=uid, kind="user", code=initial, issues=diagnostics["issues"])
        if policy == "main":
            verdict = cardinality.validate(item, base)
            attempts = verdict["rounds"]
            folder = base / "refinement" / uid
            patches = [folder / "joint", folder / "second"]
        else:
            first = first_typed(f, item, base)
            verdict = alignment.trial(item, base)
            folder = base / "alignment" / uid
            patches = [base / "typed" / uid / "1", folder / "2"]
            attempts = int(first["changed"]) + int(
                not first["passed"] and read(patches[1] / "result.json").get("changed", False)
            )
        require(attempts <= 2, "Repair budget exceeded")
        write(dest / "verdict.json", verdict)
        report.update(
            passed=verdict["passed"],
            source=verdict.get("source"),
            rounds=attempts,
            repair_type=verdict.get("repair_type", "unresolved"),
        )
        for i, revision in enumerate(patches, 1):
            for name in ("result.json", "patch.diff", "assessment.json", "temporal.json", "process.py"):
                if (revision / name).exists():
                    write(dest / f"edit-{i}" / name, (revision / name).read_bytes())
        final = folder / "final.py"
    if report["passed"]:
        require(sha(final) == report["source"], "Source changed after acceptance")
        write(dest / "final.py", final.read_bytes())
    write(dest / "summary.json", report)
    return report
