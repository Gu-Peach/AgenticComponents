"""Independent event and point checks. Never consult expected program text."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
from functools import lru_cache
import json
import math
import sys
import struct
from ac3.core import APPS, T1, read, one, sha, require

sys.path.append(str(T1 / "algorithm/workbench"))
sys.path.append(str(APPS / "scripts/lib"))
import oracle
from scene_geometry import SceneGeometry, quaternion, qmul


def fields(call):
    return {**call.get("arguments", {}), **call.get("payload", {}).get("fields", {})}


@lru_cache(maxsize=8)
def world_rotation(path, node_name, model_sha):
    with path.open("rb") as stream:
        stream.seek(12)
        size, _ = struct.unpack("<II", stream.read(8))
        geo = SceneGeometry(json.loads(stream.read(size)))
    return quaternion(geo.world(geo.resolve(node_name)))


def physical_bindings(f, meta, d, issued):
    """Compare target, actual completion frame and per-subject multiplicity separately."""
    x = f.inputs
    checks, samples = {}, []
    by_request = {rid: p for p in d.get("positions", []) for rid in p["requests"]}
    for target in meta.get("targets", []):
        controller, prototype = target["controller"], target["payload"]
        ref = "scene.sorting" if target["sorting"] else target["reference"]
        handoff = target["kind"] == "handoff"
        command = "pick_and_handoff" if handoff else "transport_to_position"
        calls = [
            v
            for v in issued.values()
            if v["device"] == controller and v["behavior"] == command and fields(v).get("target") == ref
        ]
        wanted = x.materials if handoff else (x.pallets or [prototype])
        counts = Counter()
        for call in calls:
            rid = call["requestId"]
            subject = fields(call).get("material")
            if not subject and x.pallets:
                index = fields(call).get("subject_id", 0) - 1 - len(x.materials)
                subject = (
                    x.pallets[index]
                    if isinstance(index, int) and 0 <= index < len(x.pallets)
                    else "unresolved"
                )
            if not subject:
                subject = next(
                    (
                        r["material"]
                        for r in d["world"].get("records", [])
                        if r.get("request") == rid and "material" in r
                    ),
                    None,
                )
            counts[subject] += 1
            frame = by_request.get(rid, {})
            pose = frame.get("poses", {}).get(subject)
            sample = dict(
                ref=ref,
                request=rid,
                material=subject,
                target=target["position_m"],
                tick=frame.get("tick"),
                ok=False,
            )
            if pose:
                actual = [a - b for a, b in zip(pose["p"], d["centers"][prototype])]
                err = math.dist(actual, target["position_m"])
                limit = 0.01 if handoff else 0.025
                sample.update(actual=actual, error_m=err, tolerance_m=limit, ok=err <= limit)
                if target.get("orientation_xyzw"):
                    root = f.directory
                    node = read(root / f"device/{prototype}.json")["node_binding"]["node"]
                    base = world_rotation(
                        root / read(root / "scene.json")["model"], node, x.hashes["model"]
                    )
                    q = qmul(pose["q"], base)
                    dot = abs(sum(a * b for a, b in zip(q, target["orientation_xyzw"])))
                    angle = math.degrees(2 * math.acos(min(1, dot)))
                    sample.update(angle_deg=angle, ok=sample["ok"] and angle <= 2.0)
            samples.append(sample)
        checks["once:" + ref] = counts == Counter(wanted)
    if meta.get("targets"):
        checks["measured-targets"] = bool(samples) and all(row["ok"] for row in samples)
    if x.axes:
        commands = []
        for call in issued.values():
            for k in ("position_m", "move_to_level"):
                value = fields(call).get(k)
                if isinstance(value, dict):
                    commands.append((call["device"], value.get("unit"), value.get("value")))
        checks["axes"] = len(commands) == len(x.axes) and all(
            key == t["key"] and unit == "m" and abs(actual - t["value"]) <= 1e-6
            for (key, unit, actual), t in zip(commands, x.axes)
        )
    if x.push:
        strokes = [
            v["arguments"]["position_m"]["value"]
            for v in issued.values()
            if v["behavior"] == "move_to_position"
        ]
        levels = [
            v["arguments"]["move_to_level"]["value"]
            for v in issued.values()
            if v["behavior"] == "lift_to_level"
        ]
        expected = [v for p in x.push for v in (p, 0)]
        lifts = [p["position_m"][1] for p in x.points if p["role"] == "lift"]
        checks["strokes"] = len(expected) == len(strokes) and all(
            abs(a - b) < 1e-6 for a, b in zip(strokes, expected)
        )
        checks["platform-levels"] = len(lifts) == len(levels) and all(
            abs(a - b) < 1e-6 for a, b in zip(levels, lifts)
        )
    return checks, samples


def plan_effects(f, d, issued, task):
    x = f.inputs
    checks = {}
    calls = list(issued.values())
    invoked = Counter((r["device"], r["behavior"]) for r in calls)
    for op in x.operations:
        if op["op"] in (
            "load_slot",
            "unload_slot",
            "handoff",
            "place_held",
            "process_tool",
            "process_machine",
            "index",
            "assemble",
            "tool_take",
            "tool_return",
            "transfer",
            "human_transfer",
            "agv_group",
            "lift_accept_release",
            "lift_release",
        ):
            key = op["device"], op["behavior"]
            checks["skill:" + "/".join(key)] = invoked[key] > 0
    if x.slots and not meta_packaging(x):
        required = Counter()
        for slot in x.slots:
            for batch in slot["batches"]:
                pid = x.pallets[batch - 1]
                required[(slot["device"], pid + "." + slot["slot"])] += 1
        actual = Counter()
        for c in calls:
            if c["behavior"] != "pick_and_place":
                continue
            for key in ("source", "target"):
                endpoint = fields(c).get(key)
                if endpoint and endpoint.split(".")[0] in x.pallets:
                    actual[(c["device"], endpoint)] += 1
        if x.profile != "row-pallet-loading@1":
            checks["planned-slots"] = required == actual
    if x.profile == "indexed-assembly-pipeline@1" and x.stock[0]["ids"]:
        actual = [r["material"] for r in d["world"]["records"] if r["behavior"] == "carry_material"]
        checks["stock-order"] = actual == [m for v in x.stock for m in v["ids"]]
    if meta_packaging(x):
        evidence = d.get("packaging", {})
        for i, p in enumerate(task["pallets"], 1):
            groups = [r for r in evidence.get("groups", []) if r["pallet"] == p["id"]]
            planned = [
                (a["source"], a["grip_size"])
                for a in x.ops("load_slot")
                if i in a["batches"]
                for _ in range(a["units"] // a["grip_size"])
            ]
            checks["grips:" + p["id"]] = [
                (r["source"], len(r["members"])) for r in groups
            ] == planned and [m for r in groups for m in r["members"]] == [
                j["material"] for j in p["items"]
            ]
    return checks


def meta_packaging(x):
    return x.profile == "layered-packaging@1"


def transport_groups(f, w, audit):
    """Movable storage assignment. Check every measured group against the original order
    plus the frozen upstream bin assignment, never a bin inferred from the group name."""
    cfg = one(r for r in f.goal["all"] if r["kind"] == "sorted_groups_delivered")
    bins = {o["subject"]: o["device"] for o in f.inputs.ops("store")}
    for group, members in cfg["groups"].items():
        category = one(b["category"] for b in f.inputs.env["bins"] if b["group"] == group)
        exchange = oracle.select(w["handoffs"], group=group)
        transit = oracle.select(w["records"], behavior="transport_group", members=members)
        release = oracle.once(
            w["records"], behavior="release_material", members=members, target=cfg["receiver"]
        )
        deposits = [oracle.once(w["deposits"], material=m) for m in members]
        good = bool(
            len(members) == cfg["size"]
            and len(transit) == 1
            and release
            and [e["phase"] for e in exchange] == ["pickup", "dropoff"]
            and all(e["members"] == members for e in exchange)
            and all(
                r and r["bin"] == bins[category] and r["tick"] <= exchange[0]["tick"] for r in deposits
            )
            and exchange[0]["tick"] <= exchange[1]["tick"] <= release["tick"]
        )
        audit["units"][group] = dict(
            ok=good, bin=bins[category], members=members, release=release and release["tick"]
        )


def review(f, meta, d):
    """Test1 evidence monitors are reused where applicable. Resolve additional parameters
    from the new case and preserve the original raw evidence unmodified."""
    if not d.get("world"):
        return dict(
            complete=False,
            checks={},
            units={},
            observed=0,
            reason=d.get("error", "No physical evidence"),
        )
    x = f.inputs
    issued, outcomes = oracle.timeline(d["events"])
    task = meta["task"]
    a = oracle.assess(d, f.goal, task)
    if x.scene == "S01":
        a["observed_parallel"] = a["checks"].pop("parallel-arms")
    if x.scene == "S06":
        inv = d["world"]["inventory"]["events"]
        ins = [r["tick"] for r in inv if r["kind"] == "stored"]
        outs = [r["tick"] for r in inv if r["kind"] == "retrieved"]
        a["checks"]["store-before-retrieval"] = bool(ins and outs and max(ins) < min(outs))
    if x.scene == "S08":
        angles = [p["angle_deg"] for p in x.points if p["role"] == "index"]
        a["units"] = oracle.verify_weld(f.goal, d["world"], issued, outcomes, angles)
    if x.scene == "S17":
        transport_groups(f, d["world"], a)
    flags, samples = physical_bindings(f, meta, d, issued)
    a["sites"] = samples
    a["checks"].update(flags)
    a["checks"]["receipt-identity"] = bool(issued) and all(
        rid in issued
        and all(
            all(
                ack.get(k) == issued[rid].get(k)
                for k in ("activationId", "runId", "device", "behavior", "subjectId")
            )
            for ack in replies
            if ack.get("status") in ("accepted", "succeeded")
        )
        for rid, replies in outcomes.items()
    )
    a["checks"].update(plan_effects(f, d, issued, task))
    a["checks"]["terminal"] = d["status"] == "succeeded"
    a["checks"]["frozen"] = bool(
        d.get("program")
        and d["program"] == d.get("programAfter")
        and d["source"] == meta["source"]
        and d["goal"] == meta["hashes"]["task-spec.json"]
    )
    a["complete"] = bool(
        all(a["checks"].values())
        and a["units"]
        and all(r["ok"] for r in a["units"].values())
        and not a["incorrect_effects"]
    )
    a["conformant"] = a["complete"]
    a["failing"] = [k for k, v in a["checks"].items() if not v]
    a["bad_subjects"] = [k for k, v in a["units"].items() if not v["ok"]]
    return a
