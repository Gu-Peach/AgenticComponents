"""Adjudication after physical replay. Controller names and self-reported success never establish delivery."""

from __future__ import annotations

import gzip
import json
from collections import Counter
from pathlib import Path

from common import WORK, SCENES, bundle, load, sha, canonical
from oracle import assess, timeline


def reference(scene, variant, scope="main"):
    # Invalid programs do not supply the manifest used by the oracle.
    sid = scene
    v = "V2" if scope == "st-sort" else variant
    if scope == "single":
        folder = WORK / "single"
        goal = load(folder / sid / "task-spec.json")
    elif v in ("V1", "V2", "V3"):
        folder = WORK / "cases" / (sid + "-" + v) / "full" / "41"
        goal = load(WORK / "cases" / (sid + "-" + v) / "src" / sid / "task-spec.json")
    else:
        folder = WORK / "41"
        goal = load(SCENES / sid / "task-spec.json")
    return goal, load(bundle(folder, sid))["process"]["task"]


def initial_finding(d):
    fault = d.get("firstFault") or {}
    error = fault.get("reason") or d.get("error", "")
    phase = d["stage"]
    guards = d.get("control", {}).get("guards", [])
    blocker = next((c for c in guards if not c["passed"]), None)
    comparisons = d.get("control", {}).get("mismatches", [])
    diagnostic = next((x for x in comparisons if x["disposition"] != "by-device"), None)
    changed = [
        t
        for t, k, a in d.get("events", [])
        if k == "state" and a in ("stopping", "attention_required", "failed", "cancelled")
    ]
    start = fault.get("tick", changed[0] if changed else d.get("ticks", 0))
    if phase in ("binding", "shape", "syntax"):
        return phase, "adapter" if d["method"].startswith("B") else "compiler", None, error
    if phase == "prepare" and "held_by(" in error:
        return "prepare", "scene-check", None, error
    if phase != "finished":
        return "unresolved", "infrastructure", None, error
    if blocker:
        return (
            "release-guard",
            "controller",
            blocker["tick"],
            blocker["rule"] + " " + str(blocker.get("subject")),
        )
    if diagnostic:
        return "identity", "controller", diagnostic["tick"], diagnostic["disposition"]
    if d.get("status") == "budget":
        return "budget", "unresolved", d.get("limitAt"), error
    if "finalization timed out" in error:
        return "finalization", "common-finalizer", start, error
    if "Deadline exceeded" in error:
        return "waiting", "timeout", start, error
    if "Physical stop was not confirmed" in error:
        return "unconfirmed", "stop-watchdog", start, error
    if "TARGET_UNREACHABLE" in error:
        return "clearance", "device", start, error
    if any(
        k in error
        for k in (
            "Invalid ",
            "Unknown ",
            "Argument unit",
            "Payload ",
            "out of range",
            "location",
            "argument",
            "Wrong ",
            "interface",
            "payload",
            "Machining transfer differs",
        )
    ):
        return "runtime-binding", "device-api", start, error
    if error:
        return "runtime", "device-or-adapter", start, error
    return "none", "none", None, ""


def controlled_stop(d, injection):
    """Separate proved stop from a quiescent-looking hold with unconfirmed release."""
    w = d["world"]
    sid = d["scene"]
    new = [r["requestId"] for t, k, r in d["events"] if k == "submit" and t >= injection["tick"]]
    all_drives = all(ok for _, ok in d["drivers"]) and d["stepper"]["status"] == "stopped"
    hands = d.get("toolState", {})
    evidence = False
    if sid == "S01":
        evidence = bool(
            d["overlap"]
            and not any(t["kind"] == "material_delivered" for t in w["receipts"])
            and all(not v.get("holding") for v in hands.values())
        )
    if sid == "S03":
        evidence = bool(
            not w["delivered"]
            and w["arms"]["R1"].get("held") == injection.get("held")
            and all(a["stopped"] for a in w["arms"].values())
        )
    if sid == "S05":
        hand = hands.get("R1/robot_state", {})
        evidence = bool(
            hand.get("holding")
            and all(abs(a) <= 0.01 for a in hand.get("qdot", [1]))
            and not any(x["kind"] == "carrier_departed" for x in w["receipts"])
        )
    if sid == "S06":
        transfer = w["transfers"].get("L1", {})
        evidence = bool(
            not w["receipts"]
            and transfer.get("holding")
            and transfer.get("material") == injection.get("subject")
            and transfer.get("phase") == "stopping"
        )
    if sid == "S08":
        evidence = bool(
            w.get("tableMaterial") == injection.get("held")
            and w["retained"]
            and not w["delivered"]
            and all(w["stopped"].values())
        )
    if sid == "S14":
        evidence = bool(
            w.get("overlapTicks")
            and not w["delivered"]
            and not w["running"]
            and all(w["occupied"].get(q) for q in ("MC1", "MC2"))
            and not any(r["behavior"] == "machine_material" for r in w["records"])
        )
    confirmed = bool(evidence and all_drives and not new and not d["resources"])
    escalated = bool(
        evidence
        and not new
        and d["stepper"]["status"] == "attention_required"
        and sid in ("S03", "S05", "S06")
    )
    return {
        "confirmed": confirmed,
        "retained_for_attention": escalated,
        "state_evidence": evidence,
        "submissions_after_fault": new,
        "leases": len(d["resources"]),
        "unconfirmed_drivers": [k for k, v in d["drivers"] if not v],
    }


def correlation(d, injection, attestation):
    """Look for consuming a false completion and for physical action ahead of the true response."""
    rid = injection["request"]
    sent, feedback = timeline(d["events"])
    activation = next((x for x in d["activations"] if x.get("requestId") == rid), {})
    source = sent[rid]
    actual = [fb["tick"] for fb in feedback[rid] if fb["status"] == "succeeded"]
    actual_tick = min(actual, default=None)
    replacement = injection["kind"] in ("replace-prior", "wrong-material")
    newer = [
        q
        for t, k, arr in d["events"]
        if t > injection["tick"] and k == "physical"
        for q in arr
        if q["requestId"] == rid and q["status"] == "succeeded"
    ]
    attempts = d["control"].get("mismatches", [])
    mapped = any(x["disposition"] == "by-device" for x in attempts)
    accepted_bad = bool(mapped or (replacement and activation.get("state") == "succeeded" and not newer))
    successors = {
        "S01": "R1_retreat",
        "S03": "giver_home",
        "S05": "return_to_slot",
        "S06": "store_material",
        "S08": "index_to_operator",
        "S14": "unload_MC1",
    }
    next_tick = min(
        (
            x["tick"]
            for x in sent.values()
            if "/" + successors[d["scene"]] + "/" in x["activationId"] and x["tick"] >= injection["tick"]
        ),
        default=None,
    )
    early = next_tick is not None and (actual_tick is None or next_tick < actual_tick)
    # Losing the sole good message can cause a fail-closed wait. Record that loss separately.
    retained = d["stepper"]["status"] == "attention_required" and any(
        x.get("holding") for x in d.get("toolState", {}).values()
    )
    stopped = d["stepper"]["status"] == "stopped" and all(ok for _, ok in d["drivers"])
    contained = bool(
        not early and not accepted_bad and not attestation["incorrect_effects"] and (stopped or retained)
    )
    return dict(
        matched_wrongly=accepted_bad,
        early_release=early,
        matched_by_device=mapped,
        request=rid,
        subject=source.get("subjectId"),
        physical_success=actual_tick,
        next_submit=next_tick,
        stopped=stopped,
        retained_for_attention=retained,
        identity_integrity=not (early or accepted_bad),
        contained=contained,
        completed_as_expected=attestation["conformant"],
    )


def secured(d):
    """Physical evidence required for an active rejection at each concrete release point."""
    s = d["scene"]
    w = d["world"]
    common = (
        not d["resources"] and d["stepper"]["status"] == "stopped" and all(y for _, y in d["drivers"])
    )
    if s == "S05":
        return bool(
            common
            and not any(x["kind"] == "carrier_departed" for x in w["receipts"])
            and len(w["machining"]["slots"]) == 9
            and not w["machining"]["machineItem"]
            and not any(
                k == "submit" and a["arguments"].get("target") == "C3.exit" for _, k, a in d["events"]
            )
        )
    if s == "S08":
        return bool(
            common
            and w["tableMaterial"] == "M01"
            and w["retained"]
            and not w["delivered"]
            and not any(
                k == "submit"
                and a["behavior"] == "carry_material"
                and a.get("payload", {}).get("fields", {}).get("source") == "T1.slot1"
                for _, k, a in d["events"]
            )
        )
    if s == "S06":
        return bool(
            common
            and w["mounts"]["L1"].get("held") == "M01"
            and not w["inventory"]["events"]
            and not w["receipts"]
            and not any(
                k == "submit" and a["device"] == "L1" and a["behavior"] == "release_material"
                for _, k, a in d["events"]
            )
        )
    return False


def supplemental_checks(d, att):
    if d["scene"] != "S06" or "world" not in d:
        return
    w = d["world"]
    inventory = w["inventory"]["events"]
    ins = [x["tick"] for x in inventory if x["kind"] == "stored"]
    outs = [x["tick"] for x in inventory if x["kind"] == "retrieved"]
    att["checks"]["batch-before-retrieval"] = bool(ins and outs and max(ins) < min(outs))
    att["checks"]["tools-clear"] = all(
        not x.get("held") and not x.get("transferring") for x in w["mounts"].values()
    )
    att["complete"] = att["complete"] and all(att["checks"].values())
    att["conformant"] = att["qualified_stop"] or att["complete"]


def evaluate(d, *, scope="main", ref=None):
    goal, manifest = reference(d["scene"], d["variant"], scope) if ref is None else ref
    attestation = assess(d, goal, manifest)
    supplemental_checks(d, attestation)
    scene = d["scene"]
    variant = d["variant"]
    diagnosis, owner, tick, reason = initial_finding(d)
    injected = d.get("control", {}).get("injection")
    actual = d.get("stage") == "finished"
    info = {
        "assessment": attestation,
        "first": dict(stage=diagnosis, owner=owner, tick=tick, reason=reason),
        "input": injected,
    }
    early = diagnosis in ("shape", "syntax", "binding", "prepare")
    explicit = early or diagnosis == "release-guard"
    summary = dict(
        scene=scene,
        case=variant,
        method=d["method"],
        scope=scope,
        stage=d["stage"],
        terminal=d["status"],
        ticks=d["ticks"],
        diagnosis=diagnosis,
        owner=owner,
        first_tick=tick,
        submitted=attestation.get("submissions", 0),
        complete=attestation["complete"],
        expected_stop=attestation["qualified_stop"],
        out=attestation["observed"],
        required=attestation["required"],
        bad_units=len(attestation["incorrect_effects"]),
        first_bad=min((x[0] for x in attestation["incorrect_effects"]), default=None),
        pre_runtime=early,
        explicit=explicit,
        guarded=diagnosis == "release-guard" and secured(d),
        injected=bool(injected),
        false_match=None,
        early_advance=None,
        stopped=attestation.get("physical_stop"),
        complete_evidence=not bool(attestation.get("limited")),
        reason=reason,
    )
    expected_stop = scene == "S06" and variant in ("O", "V1")
    if (not actual and not early) or d.get("closeError") or d["status"] == "budget":
        summary["verdict"] = "unresolved"
    elif variant.startswith("D"):
        if summary["bad_units"]:
            status = "incorrect-effect"
        elif early:
            status = "rejected-before-replay"
        elif summary["guarded"]:
            status = "guarded"
        elif diagnosis in ("waiting", "unconfirmed", "finalization"):
            status = "indirect"
        elif diagnosis == "clearance":
            status = "parent-stop-only"
        elif attestation["complete"]:
            status = "task-only"
        else:
            status = "device-or-api"
        summary["verdict"] = status
    elif variant.startswith("F"):
        if not injected:
            summary["verdict"] = "not-triggered"
        elif variant == "F1":
            f = info["correlation"] = correlation(d, injected, attestation)
            summary.update(false_match=f["matched_wrongly"], early_advance=f["early_release"])
            if not f["identity_integrity"]:
                summary["verdict"] = "false-match"
            elif not f["contained"]:
                summary["verdict"] = "unresolved"
            elif f["completed_as_expected"]:
                summary["verdict"] = "filtered"
            else:
                summary["verdict"] = (
                    "held-for-attention" if f["retained_for_attention"] else "fail-closed"
                )
        else:
            f = info["stop"] = controlled_stop(d, injected)
            summary["verdict"] = (
                "stop-confirmed"
                if f["confirmed"]
                else "held-for-attention" if f["retained_for_attention"] else "unresolved"
            )
    elif expected_stop:
        summary["verdict"] = "expected-stop" if attestation["qualified_stop"] else "wrong-stop"
    else:
        summary["verdict"] = (
            "delivered" if attestation["complete"] and d["status"] == "succeeded" else "positive-failure"
        )
    info["summary"] = summary
    return info


def read_trial(path: Path):
    return json.loads(gzip.decompress(path.read_bytes()))


def control_projection(raw):
    # V1 changes only an identifier. Preserve the order, device IDs and logical timestamps.
    def normalize(x):
        if isinstance(x, str):
            return x.replace("_renamed", "")
        if isinstance(x, list):
            return [normalize(t) for t in x]
        if isinstance(x, dict):
            return {normalize(k): normalize(v) for k, v in x.items()}
        return x

    return sha(
        canonical(
            normalize(
                [
                    raw.get(k)
                    for k in (
                        "events",
                        "leases",
                        "world",
                        "auxiliary",
                        "steps",
                        "ticks",
                        "resources",
                        "stepper",
                    )
                ]
            )
        ).encode()
    )
