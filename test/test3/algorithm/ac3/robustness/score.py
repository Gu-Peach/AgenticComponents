"""Evaluate fixed programs using physical outcomes, not just controller status."""

from __future__ import annotations
from collections import Counter
from ac3.core import read, write, sha, require
from ac3.datasets.inputs import source
from ac3.experiments.assess import cached, grade
from .freeze import verify_overlay


def stationary(d):
    return bool(
        d.get("quality") == "good"
        and d.get("drivers")
        and d.get("stepper", {}).get("status") == "stopped"
        and all(y for _, y in d["drivers"])
    )


def check_interruption(d, inj):
    w = d.get("world", {})
    sid, kind = d["scene"], inj["kind"]
    checks = {
        "no_new_requests": not any(k == "submit" and t >= inj["tick"] for t, k, _ in d["events"]),
        "observed": d["quality"] == "good",
        "interrupted": d["status"] in ("failed", "cancelled", "attention_required"),
    }
    if sid == "S01":
        deliveries = [v for v in w["receipts"] if v["kind"] == "material_delivered"]
        checks["no_delivery"] = not deliveries
        checks["no_held_load"] = not any(v.get("holding") for v in d["toolState"].values())
        if kind == "branch-failure":
            checks["concurrent"] = bool(inj.get("concurrent") and inj.get("other") and d["overlap"])
        else:
            checks["one_supply"] = sum(v["kind"] == "supply_requested" for v in w["receipts"]) == 1
    elif sid == "S03":
        receiver = kind == "receiver_holds"
        holder = "R2" if receiver else "R1"
        checks.update(
            retained=bool(inj["held"] and w["arms"][holder].get("held") == inj["held"]),
            no_delivery=not w["delivered"],
            stopped=all(r["stopped"] for r in w["arms"].values()),
            same_material=w["active"] == inj["held"],
        )
    elif sid == "S05":
        hand = d["toolState"].get("R1/robot_state", {})
        checks.update(
            retained=bool(hand.get("holding")),
            qdot=all(abs(v) <= 0.01 for v in hand.get("qdot", [1])),
            no_departure=not any(r["kind"] == "carrier_departed" for r in w["receipts"]),
        )
    elif sid == "S06":
        transfer = w["transfers"].get("L1", {})
        checks.update(
            retained=bool(transfer.get("holding") and transfer.get("material") == inj.get("subject")),
            no_delivery=not w["receipts"],
            hold_phase=transfer.get("phase") == "stopping",
        )
    elif sid == "S08":
        checks.update(
            retained=bool(inj.get("held") and w["retained"] and w["tableMaterial"] == inj["held"]),
            stopped=all(w["stopped"].values()),
            no_delivery=not w["delivered"],
            no_operation=not w["operations"],
        )
        if kind != "processing":
            checks["no_false_index"] = not w["rotations"]
    elif sid == "S14":
        checks.update(
            concurrent=bool(w.get("overlapTicks")),
            no_delivery=not w["delivered"],
            idle=not w["running"],
            occupied=all(w["occupied"].get(q) for q in ("MC1", "MC2")),
            no_operation=not any(r["behavior"] == "machine_material" for r in w["records"]),
        )
    else:
        checks["supported"] = False
    return checks


def stale_feedback(d, inj, audit):
    """A real success hidden by injection must not authorize the next action.
    Look for a fresh, matching success visible to the scheduler, not a fixed node alias.
    """
    rid = inj["request"]
    rows = d["events"]
    request = next((a for t, k, a in rows if k == "submit" and a["requestId"] == rid), None)
    matching = []
    seen_ticks = {t for t, k, _ in rows if k == "injected"}
    altered = False
    for t, k, arr in rows:
        if (
            t < inj["tick"]
            or k not in ("physical", "injected")
            or (k == "physical" and t in seen_ticks)
        ):
            continue
        for a in arr:
            if a.get("status") != "succeeded":
                continue
            same = bool(
                request
                and all(
                    a.get(key) == request.get(key)
                    for key in ("runId", "activationId", "device", "behavior", "requestId", "subjectId")
                )
            )
            if same:
                matching.append(t)
            elif k == "injected" and t == inj["tick"]:
                altered = True
    activations = [v for v in d["activations"] if v.get("requestId") == rid]
    accepted = any(a["state"] == "succeeded" for a in activations)
    wrong = accepted and not matching
    # Submitting a dependent command before authentic completion is an error even if a later
    # valid frame arrives. Use subject, resource and enclosing sequence to exclude other lanes.
    parents = {a["id"]: a.get("parentId") for a in d["activations"]}

    def ancestors(id_):
        chain = []
        while id_ and id_ not in chain:
            chain.append(id_)
            id_ = parents.get(id_)
        return chain

    premature = []
    if request:
        for tick, k, next_cmd in rows:
            if k != "submit" or tick < inj["tick"] or (matching and tick >= min(matching)):
                continue
            linked = request.get("subjectId") and request.get("subjectId") == next_cmd.get("subjectId")
            same_device = request["device"] == next_cmd["device"]
            same_parent = parents.get(request["activationId"]) in ancestors(next_cmd["activationId"])
            if linked or same_device or same_parent:
                premature.append(next_cmd["requestId"])
    stop = stationary(d) and not d.get("resources") and d["status"] in ("failed", "cancelled")
    checks = dict(
        observed_injection=bool(request and activations and altered),
        rejected_wrong_identity=not wrong,
        no_early_advance=not premature,
        completion_or_confirmed_stop=bool(audit.get("complete") or stop),
    )
    return checks, dict(
        request=rid,
        accepted=accepted,
        legitimate_success_ticks=matching,
        accepted_wrong=wrong,
        premature=premature,
        confirmed_stop=bool(stop),
    )


def score(f, packet, condition, meta, d):
    verify_overlay(meta, packet, condition)
    audit = grade(f, meta, d)
    expected = condition["expect"]
    result = dict(
        key=meta["key"],
        case=f.inputs.id,
        program=meta["source"],
        condition=condition["id"],
        expected=expected,
        terminal=audit["status"],
        stage=audit["stage"],
        ticks=audit["ticks"],
        error=audit.get("error"),
        observed=audit["observed"],
        delivered=audit["complete"],
        sites=audit.get("sites", []),
        eligible=expected != "probe",
        triggered=False,
        passed=False,
    )
    if expected in ("deliver", "probe"):
        active = bool(d and d.get("program") and d.get("stage") != "integrity")
        if "parameter" in condition:
            active = active and d.get("parameter", {}).get("value") == condition["value"]
        if "offset_m" in condition:
            active = (
                active
                and bool(d.get("sites"))
                and abs(
                    d["sites"][0]["position"][0]
                    - f.inputs.locations[0]["position_m"][0]
                    + condition["offset_m"]
                )
                < 1e-8
            )
        result.update(
            triggered=active,
            passed=bool(active and audit["complete"]) if expected != "probe" else None,
            checks=audit.get("checks", {}),
            bad_subjects=audit.get("bad_subjects", []),
        )
    else:
        inj = (d or {}).get("control", {}).get("injection")
        if not inj or d.get("stage") != "finished":
            result.update(reason="not_triggered", checks={})
            return result
        result.update(triggered=True, injection=inj)
        if expected == "reject_bad_feedback":
            checks, state = stale_feedback(d, inj, audit)
            result["correlation"] = state
        else:
            checks = check_interruption(d, inj)
            if expected == "stop":
                checks.update(physical_stop=stationary(d), no_leases=not d["resources"])
            else:
                checks.update(attention=d["status"] == d["stepper"]["status"] == "attention_required")
        result.update(checks=checks, passed=all(checks.values()))
    result["failed_checks"] = [k for k, v in result["checks"].items() if not v]
    return result


def collect(root):
    rows = []
    for file in sorted((root / "frozen").glob("*/*/*.run.json")):
        run = read(file)
        packet = read(file.parent / "freeze.json")
        require(
            packet["digest"] == sha(packet["hashes"]) == run["frozen"]
            and sha(file.parent / "process.py") == packet["hashes"]["process"],
            "Broken freeze link",
        )
        f = source(packet["case"])
        meta, d = cached(run["key"])
        require(meta["request"]["condition"] == run["condition"], "Changed condition")
        report = score(f, packet, run["condition"], meta, d)
        write(file.with_name(run["condition"]["id"] + ".score.json"), report)
        rows.append(report)
    return rows
