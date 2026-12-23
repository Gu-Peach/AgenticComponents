"""Negative controls on copies of measured ledgers. Never passed back to generation."""

from __future__ import annotations

from copy import deepcopy
from collections import Counter
from ac3.core import read, sha, lines, require
from ac3.datasets.inputs import source, POSITIVES
from ac3.experiments.assess import cached
from .evidence import review


def count_only(f, d):
    x = f.inputs
    w = d["world"]
    exp = f.goal["expected"]
    sid = x.scene
    if sid in ("S01", "S04", "S10"):
        return sum(r["kind"] == "material_delivered" for r in w["receipts"]) == exp["material_count"]
    if sid in ("S02", "S05", "S07"):
        return sum(r["kind"] == "carrier_departed" for r in w["receipts"]) == exp["pallet_count"]
    if sid == "S06":
        return len(w["receipts"]) == exp["material_count"]
    if sid == "S09":
        return sum(r.get("target") == x.env["exit"] for r in w["records"]) == 1
    if sid in ("S11", "S12"):
        return w["deliveredCount"] == x.count
    if sid in ("S13", "S15"):
        return w["delivered"] is True
    if sid == "S16":
        return len(w["delivered"]) == exp["pallet_count"]
    if sid == "S17":
        return len(w["delivered"]) == sum(len(v) for v in f.goal["all"][1]["groups"].values())
    if sid == "S18":
        return len(w["parked"]) == exp["pallet_count"]
    return len(w["delivered"]) == exp["material_count"]


def substitute(d, field):
    for tick, kind, replies in d["events"]:
        if kind != "physical":
            continue
        for ack in replies:
            if ack["status"] == "succeeded" and ack.get(field):
                ack[field] = "foreign_" + str(ack[field])
                return dict(tick=tick, request=ack["requestId"], field=field)
    raise ValueError("No identity-bearing completion")


def challenge(root):
    """Predefined scope: one accepted rule solution per positive fixture, two matched
    same-count substitutions plus one missing completion. No simulated runs added."""
    out = []
    for case in POSITIVES:
        f = source(case)
        first = root / "generation" / case / "B0/01"
        record = read(first / "assessment.json")
        require(record["complete"], "Missing valid control " + case)
        meta, d = cached(record["key"])
        for mode in ("intact", "subjectId", "activationId", "missing"):
            copy = deepcopy(d)
            patch = {}
            if mode == "missing":
                for tick, k, rows in copy["events"]:
                    if k == "physical" and any(r["status"] == "succeeded" for r in rows):
                        target = next(r for r in rows if r["status"] == "succeeded")
                        patch = dict(tick=tick, request=target["requestId"])
                        rows.remove(target)
                        break
            elif mode != "intact":
                patch = substitute(copy, mode)
            basic = copy["status"] == "succeeded"
            count = basic and count_only(f, copy)
            audit = review(f, meta, copy)
            out.append(
                dict(
                    case=case,
                    source=meta["key"],
                    condition=mode,
                    mutation=patch,
                    valid=mode == "intact",
                    terminal=basic,
                    count=count,
                    ledger=audit["complete"],
                    failed=audit.get("failing", []),
                    failed_units=audit.get("bad_subjects", []),
                )
            )
    lines(root / "controls.jsonl", out)
    return out
