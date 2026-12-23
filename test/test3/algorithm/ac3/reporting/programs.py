"""Readable, replayable program packages. No selection by hidden test score."""

from __future__ import annotations
from collections import defaultdict
import ast
import runpy
from functools import lru_cache

from ac3.core import APPS, read, write, require, sha
from ac3.datasets.inputs import source, POSITIVES
from ac3.experiments.assess import cached, grade
from ac3.verification.inspect_dsl import parse, diagnose
from .metrics import table


@lru_cache(maxsize=1)
def parser():
    # Load only the trusted front-end module. Submitted DSL is passed as source text.
    return runpy.run_path(str(APPS / "scripts/build-scene-catalog.py"))["SceneParser"]


def links(x, code, meta, raw):
    """Trace correlation and provenance. Mark inferred many-to-one mappings explicitly."""
    _, calls = parse(code)
    source_ids = defaultdict(list)
    request_map = defaultdict(list)
    step_map = defaultdict(list)
    for point in x.points:
        source_ids[point["transition"]].append(point["id"])
    for tick, k, req in raw["events"]:
        if k == "submit":
            name = req["activationId"].split("/")[-2]
            request_map[name].append(
                dict(
                    tick=tick,
                    activation=req["activationId"],
                    request=req["requestId"],
                    subject=req.get("subjectId"),
                )
            )
    bind = []
    for call in calls:
        sig = x.devices[call.device]["skills"][call.behavior]
        args = {}
        for name, n in call.arguments.items():
            e = ast.unparse(n)
            kind = "task" if any(k in e for k in ("item.", "job.", "pallet.")) else "device"
            if "quantity(" in e:
                kind = "setpoint"
            elif name in ("grasp", "tool", "process", "giver_grasp", "receiver_grasp"):
                kind = "interface"
            args[name] = {
                "expression": e,
                "from": kind,
                "schema": sig["args"].get(name) or sig["fields"].get(name) or sig["optional"].get(name),
            }
        bind.append(
            dict(
                id=call.node,
                line=call.raw.lineno,
                owner=call.device,
                skill=call.behavior,
                binding=call.binding,
                arguments=args,
                scope=call.scope,
                requests=request_map[call.node],
            )
        )
    require(
        sum(len(b["requests"]) for b in bind) == sum(k == "submit" for _, k, _ in raw["events"]),
        "Activation cannot be traced to a node",
    )
    motion = {"transport_to_position", "transport_to_exit", "release_material", "move_to_location"}
    for t in x.operations:
        owner = t["device"]
        candidates = [c.node for c in calls if c.device == owner and c.behavior == t["behavior"]]
        kind = "skill"
        if t["op"] in ("source", "source_feed"):
            kind = "environment_supply"
        elif t["op"] in ("store", "retrieve"):
            kind = "stock_ledger"
        elif t["op"] in ("convey", "seam_transfer", "deliver_exit", "dock"):
            owners = {owner}
            for v in x.groups.values():
                if owner in v["members"]:
                    owners.update(v["members"])
            candidates = [c.node for c in calls if c.device in owners and c.behavior in motion]
            kind = "drive_or_coupled_service" if candidates else "integrated_transport"
        elif t["op"] == "lift" and not candidates and raw.get("packaging"):
            kind = "dispenser_service"
        step_map[t["step"]].append(
            dict(
                transition=t["transition"],
                actor=owner,
                action=t["op"],
                skill=t["behavior"],
                batches=t["batches"],
                subject=t["subject"],
                points=source_ids[t["transition"]],
                implementation=kind,
                candidate_nodes=candidates,
            )
        )
    return bind, step_map


def publish_programs(root, out, rows, conditions):
    seen = set()
    selected = []
    for row in sorted(rows, key=lambda r: r["trial"]):
        s, m = row["case"], row["method"]
        if s not in POSITIVES or not row["final_pass"] or m not in ("B0", "M", "H") or (s, m) in seen:
            continue
        if m == "H" and not row["used_model"]:
            continue
        seen.add((s, m))
        f = source(s)
        folder = out / "programs" / s / m
        frozen = root / "frozen" / s / row["final"]
        code = (root / row["final_dir"] / "process.py").read_bytes().decode()
        require(sha(code) == sha(frozen / "process.py") == row["final"], "Program fingerprint mismatch")
        packet = read(frozen / "freeze.json")
        entry = read(frozen / "nominal.run.json")
        meta, d = cached(entry["key"])
        report = grade(f, meta, d)
        require(report["complete"], "Representative failed nominal recheck")
        write(folder / "process.py", code)
        write(folder / "freeze.json", packet)
        tree = parser()(code, "process.py").compile()
        write(folder / "tree.json", tree["body"])
        write(folder / "temporal.json", read(frozen / "temporal.json"))
        write(folder / "task.json", meta["task"])
        bind, steps = links(f.inputs, code, meta, d)
        write(folder / "bindings.json", bind)
        write(folder / "actions.json", meta["calls"])
        write(folder / "trace-map.json", steps)
        write(folder / "diagnosis.json", diagnose(f.inputs, code))
        write(folder / "acceptance.json", report)
        tests = [c for c in conditions if c["case"] == s and c["program"] == row["final"]]
        write(folder / "conditions.json", tests)
        selected.append(
            dict(
                case=s,
                method=m,
                trial=row["trial"],
                rounds=row["rounds"],
                code=(folder / "process.py").relative_to(out).as_posix(),
                sha256=row["final"],
                nominal_key=entry["key"],
                ticks=d["ticks"],
                requests=report.get("submissions"),
                observed=report.get("observed"),
                required=report.get("required"),
                conditions=len(tests),
                failures=[t["condition"] for t in tests if t["passed"] is False],
            )
        )
    require(all((s, "B0") in seen for s in POSITIVES), "Missing feasible profile")
    write(out / "programs/S06/blocker.json", source("S06").inputs.blocked)
    table(out / "programs/index.csv", selected)
    return selected


def temporal_checks(root, out):
    """Post-study audit; does not modify acceptance or select candidates."""
    from ac3.verification.temporal import correlate

    results = []
    for path in sorted(root.glob("frozen/*/*/nominal.score.json")):
        raw = read(path)
        if not raw["passed"]:
            continue
        meta, d = cached(raw["key"])
        text = (path.parent / "process.py").read_bytes().decode("utf-8")
        tree = parser()(text, "process.py").compile()["body"]
        graph = correlate(tree, meta["task"], d)
        write(path.parent / "temporal.json", graph)
        results.append(
            dict(
                case=raw["case"],
                source=raw["program"],
                key=raw["key"],
                **{k: v for k, v in graph.items() if k != "events"},
            )
        )
    table(out / "tables/temporal.csv", results)
    return dict(
        tested=len(results),
        passed=sum(r["passed"] for r in results),
        edges=sum(r["edges"] for r in results),
        requests=sum(r["submitted"] for r in results),
    )
