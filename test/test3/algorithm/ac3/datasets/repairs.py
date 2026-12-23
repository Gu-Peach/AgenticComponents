"""Construct controlled, program-level negatives without relying on reference node IDs.
Archive fixtures stay offline. Fresh mutants are made from the unprivileged B0 generator.
"""

from __future__ import annotations
import ast
from collections import Counter
from copy import deepcopy
import json
import zipfile

from ac3.core import LAB, ORIGINALS, require, read, write, sha, lines
from ac3.datasets.inputs import source
from ac3.generation.planner import rule
from ac3.verification.inspect_dsl import parse, diagnose, keywords
from ac3.verification.repair import enclosing

CELLS = ("S01", "S03", "S05", "S06-low", "S08", "S14")
LABELS = {
    "S01": ("MISSING_FIELD", "BINDING_OWNER", "RELEASE_ORDER", "NO_RETREAT"),
    "S03": ("MISSING_FIELD", "GRASP", "HANDOFF_ORDER", "NO_DELIVERY"),
    "S05": ("MISSING_FIELD", "LOCATION", "MACHINE_ORDER", "NO_OPERATION"),
    "S06": ("UNIT", "LOCATION", "ACCEPT_ORDER", "SLOT_IDENTITY"),
    "S08": ("UNIT", "TOOL", "INDEX_TARGET", "NO_OPERATION"),
    "S14": ("MISSING_FIELD", "LOCATION", "MACHINE_ORDER", "NO_DELIVERY"),
}


def mutation(x, index):
    """Return code and a hidden label. Select operations by roles and outcomes."""
    base = rule(x)
    root, calls = parse(base)
    parents = enclosing(root)

    def choose(skill, pred=lambda c: True):
        return next(c for c in calls if c.behavior == skill and pred(c))

    def update(c, key, val):
        obj = keywords(c.raw).get("payload", c.raw)
        b = next(k for k in obj.keywords if k.arg == key)
        if val is None:
            obj.keywords.remove(b)
        else:
            b.value = ast.parse(val, mode="eval").body

    def move_before(c, p):
        owner, j = parents[c.raw]
        prev, k = parents[p.raw]
        require(owner is prev and j > k, "Missing ordered pair")
        owner.body.insert(k, owner.body.pop(j))

    def omit(c):
        owner, k = parents[c.raw]
        require(len(owner.body) >= 2, "Mutation would leave an empty group")
        owner.body.pop(k)

    role = x.scene
    if index == 1:
        if x.ops("index"):
            target = choose("rotate_to_station")
            update(target, "angleTag", "quantity(180,'rad')")
        elif x.ops("lift"):
            target = choose("lift_to_level")
            target.arguments["move_to_level"].args[1] = ast.Constant("s")
        elif x.ops("process_machine"):
            target = choose("machine_material")
            update(target, "subject_id", None)
        elif x.ops("handoff"):
            target = choose("pick_and_handoff")
            update(target, "receiver", None)
        else:
            target = choose("pick_and_place")
            update(target, "material", None)
    elif index == 2:
        if x.ops("index"):
            target = choose("process_material")
            update(target, "tool", "'unregistered_tool'")
        elif x.ops("lift"):
            target = choose("release_material")
            rack = x.ops("store")[0]["device"]
            update(target, "target", repr(rack + ".invalid"))
        elif x.ops("process_machine"):
            target = choose("pick_and_place")
            update(target, "target", repr(x.ops("process_machine")[0]["device"] + ".invalid"))
        elif x.ops("handoff"):
            target = choose("pick_and_handoff")
            update(target, "receiver_grasp", repr(target.get("giver_grasp")))
        else:
            target = choose("pick_and_place")
            alt = choose("pick_and_place", lambda v: v.device != target.device)
            keywords(target.raw)["payload"].args[0] = ast.Constant(alt.device + ".pick_and_place")
    elif index == 3:
        if x.ops("index"):
            target = choose("rotate_to_station")
            update(target, "angleTag", "quantity(0,'°')")
        elif x.ops("lift"):
            target = choose("accept_material")
            move_before(target, choose("transport_to_exit"))
        elif x.ops("handoff"):
            target = choose("place_held_material")
            move_before(target, choose("pick_and_handoff"))
        elif x.env.get("dispatch_order"):
            target = choose("pick_and_place", lambda c: c.get("source") == "job.station")
            move_before(target, choose("machine_material"))
        elif x.ops("process_machine"):
            target = choose("machine_material")
            move_before(target, choose("pick_and_place"))
        else:
            target = choose("release_material")
            move_before(target, choose("transport_to_exit"))
    else:
        if x.ops("lift"):
            target = choose("release_material")
            jobs = keywords(keywords(root.body[0].items[0].context_expr)["task"])["jobs"]
            for i, row in enumerate(jobs.elts):
                row.keys.append(ast.Constant("dest"))
                row.values.append(ast.Constant(x.ops("store")[(i + 1) % len(jobs.elts)]["target"]))
            update(target, "target", "job.dest")
        else:
            if x.ops("index"):
                target = choose("process_material")
            elif x.env.get("dispatch_order") or x.ops("handoff"):
                target = choose("release_material")
            elif x.ops("process_machine"):
                target = choose("machine_material")
            else:
                target = choose("move_to_pose")
            omit(target)
    # Remove all comments and method-specific identifiers before creating a model-facing candidate.
    for i, n in enumerate(ast.walk(root)):
        if (
            isinstance(n, ast.Call)
            and ast.unparse(n.func) in ("seq", "repeat", "par", "invoke")
            and n.args
        ):
            n.args[0] = ast.Constant(f"k{i}")
    return ast.unparse(ast.fix_missing_locations(root)) + "\n", dict(
        category=LABELS[role][index - 1],
        device=target.device,
        skill=target.behavior,
        original=sha(base),
    )


def calibration(root):
    """Reference-only diagnostics. This function has no model client."""
    rows = []
    with zipfile.ZipFile(ORIGINALS / "evidence.zip") as z:
        names = set(z.namelist())
        for key in CELLS:
            sid = key[:3]
            for variant in ["O", "V1", "V2", "V3", "D1", "D2", "D3", "D4"]:
                x = source(sid).inputs
                base = f"inputs/edits/{sid}-{variant}/"
                filename = base + "process.py"
                if filename not in names:
                    filename = f"inputs/original/{sid}/process.py"
                code = z.read(filename).decode("utf-8-sig")
                if base + "device/T1.json" in names and x.ops("index"):
                    # The legal variant adds a waypoint; derive angles from its own station configuration.
                    setup = json.loads(z.read(base + "device/T1.json"))["model"]["indexing_policy"]
                    angles = [a for a in setup["stations_deg"] if a != setup["home_deg"]] + [
                        setup["home_deg"]
                    ]
                    x.points = [dict(role="index", angle_deg=a) for a in angles]
                findings = diagnose(x, code)["issues"]
                category = None
                if variant.startswith("D"):
                    category = LABELS[sid][int(variant[-1]) - 1]
                    category = {("S01", "D4"): "MISSING_BRANCH", ("S06", "D4"): "SLOT_IDENTITY"}.get(
                        (sid, variant), category
                    )
                rows.append(
                    dict(
                        case=sid,
                        variant=variant,
                        file=filename,
                        source=sha(code),
                        label=category,
                        diagnosis=findings,
                        correct=(
                            any(i["code"] == category for i in findings) if category else not findings
                        ),
                    )
                )
    with zipfile.ZipFile(LAB / "evidence/S01-pilot.zip") as z:
        for row in json.loads(z.read("summary.json")):
            code = z.read(row["variant"] + "/process.py").decode("utf-8-sig")
            result = diagnose(source("S01").inputs, code)
            rows.append(
                dict(
                    case="S01",
                    variant=row["variant"],
                    source=sha(code),
                    label="fault" if not row["test_passed"] else None,
                    diagnosis=result["issues"],
                    correct=bool(result["issues"]) != row["test_passed"],
                )
            )
    lines(root / "calibration.jsonl", rows)
    return rows
