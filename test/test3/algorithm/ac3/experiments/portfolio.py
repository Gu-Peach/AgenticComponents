"""Select the first eligible submission per attempt without ever reading stress outcomes."""

from __future__ import annotations

from collections import Counter
from ac3.core import WORK, SCENES, read, write, sha, require
from ac3.datasets.inputs import source, POSITIVES, BASE_CASES
from ac3.datasets.transfer import TRANSFER
from ac3.robustness.freeze import launch
from .assess import initial
from .repair import body, ASSIGN
from .generate import path


def rel(p, root):
    return p.relative_to(root).as_posix()


def select(root, folder, kind="primary"):
    rec = read(folder / "initial.json")
    a = read(folder / "assessment.json")
    case, method = rec["case"], rec["method"]
    c = dict(
        case=case,
        method=method,
        trial=rec["trial"],
        series=kind,
        initial=rec.get("source", ""),
        input_hash=rec["input"],
        initial_dir=rel(folder, root),
        initial_status=rec["status"],
        compiled=a["compiled"],
        assembled=a["assembled"],
        passed=a["complete"],
        stage=a["stage"],
        terminal=a["status"],
        error=a.get("error"),
        first_key=a.get("key", ""),
        tokens=rec.get("tokens", 0),
        calls=rec.get("calls", 0),
        generation_seconds=rec["seconds"],
        rounds=0,
        changed_lines=0,
        final_pass=a["complete"],
        final_key=a.get("key", ""),
        final=rec.get("source", "") if a["complete"] else "",
        final_dir=rel(folder, root) if a["complete"] else "",
        ticks=a.get("ticks"),
    )
    if kind == "primary" and method in ASSIGN:
        if method == "B1":
            # Count the exact same first draft under B2; B1 remains the one-shot baseline.
            yield dict(c)
            c["method"] = "B2"
        if not c["passed"] and rec["status"] != "blocked":
            dest = folder / "repairs" / ASSIGN[method]
            info = read(dest / "repair.json")
            require(info["input"] == sha(body(folder)), "First draft differs from repair input")
            c.update(
                rounds=info["rounds"],
                repair=info["method"],
                changed_lines=sum(z["lines"] for z in info["history"]),
                final_pass=info["passed"],
                final=info["final"] or "",
                final_dir=rel(dest / "final", root) if info["passed"] else "",
                final_key=info["history"][-1].get("key", ""),
            )
            for rev in info["history"]:
                q = rev["action"].get("request", {})
                c["tokens"] += q.get("usage", {}).get("total_tokens", 0)
                c["calls"] += len(list((dest / f"r{rev['round']}" / "model").glob("attempt-*.json")))
    yield c


def policy_record(root, p):
    dec = read(p)
    q = p.parent / "retry/result.json"
    last = read(q) if q.exists() else dec
    return dict(
        case=dec["case"],
        trial=dec["trial"],
        series="supplement",
        method="H",
        initial_status=dec["status"],
        initial=dec.get("source", ""),
        passed=dec["passed"],
        final_pass=last["passed"],
        final=last.get("source", "") if last["passed"] else "",
        final_dir=rel(q.parent if q.exists() else p.parent, root) if last["passed"] else "",
        initial_dir=rel(p.parent, root),
        rounds=int(q.exists()),
        final_key=last.get("key", ""),
        used_model=dec["used_model"],
        same_as_rule=last.get("unchanged"),
    )


def cases(root, *, with_extra=True, with_transfer=True):
    dataset = [("primary", root)]
    if with_transfer:
        dataset.append(("transfer", root / "transfer"))
    for kind, part in dataset:
        for p in sorted(part.glob("generation/*/*/*/initial.json")):
            yield from select(root, p.parent, kind)
    if with_extra:
        for p in sorted(root.glob("constrained/*/*/decision.json")):
            yield policy_record(root, p)
        for p in sorted(root.glob("examples/*/*/result.json")):
            v = read(p)
            yield dict(
                case=v["case"],
                trial=v["trial"],
                series="supplement",
                method="B1e",
                initial_status=v["status"],
                initial=v.get("source", ""),
                passed=v["passed"],
                final_pass=v["passed"],
                final=v.get("source", "") if v["passed"] else "",
                final_dir=rel(p.parent, root) if v["passed"] else "",
                initial_dir=rel(p.parent, root),
                rounds=0,
                final_key=v.get("key", ""),
            )


def jobs(root, rows, reference=True):
    if reference:
        for s in POSITIVES:
            p = SCENES / s.split("-")[0] / "process.py"
            yield s, p.read_bytes().decode("utf-8-sig"), None, "reference"
    for r in rows:
        if not r["final_pass"]:
            continue
        code = body(root / r["final_dir"])
        require(sha(code) == r["final"], "Final source changed")
        yield r["case"], code, r["final_key"], r["final_dir"]


def stress(root, *, workers=4, reference=True):
    return launch(root, jobs(root, cases(root), reference), workers=workers)
