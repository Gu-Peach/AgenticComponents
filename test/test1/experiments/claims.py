"""Trace-level reproduction of the cases highlighted in the paper, using only archive contents."""

import gzip
import json
from zipfile import ZipFile
from common import load


def claims(folder):
    data = load(folder / "summary.json")
    cells = {(x["scene"], x["case"], x["method"]): x for x in data["primary"]}
    out = {}
    with ZipFile(folder / "evidence.zip") as z:

        def raw(s, v, m):
            key = cells[s, v, m]["sha256"]
            return json.loads(gzip.decompress(z.read("raw/" + key + ".json.gz")))

        def submitted(run):
            return [(t, f) for t, k, f in run["events"] if k == "submit"]

        # A structurally invalid signature can have the same material outcome as the original program.
        a = raw("S01", "O", "M-A1")
        b = raw("S01", "D2", "M-A1")
        mismatch = [
            f["requestId"]
            for _, f in submitted(b)
            if f["device"] == "R1"
            and f["behavior"] == "pick_and_place"
            and f["payload"]["binding"] == "R2.pick_and_place"
        ]
        out["binding_only"] = dict(
            effects_identical=a["world"] == b["world"],
            activation_timing_identical=a["ticks"] == b["ticks"],
            redirected_labels=mismatch,
        )
        assert mismatch and a["world"] == b["world"]
        delays = {}
        for m in ("M", "M0", "B1", "B2"):
            t = raw("S05", "V3", m)
            home = [v["requestId"] for _, v in submitted(t) if v["behavior"] == "move_to_pose"][-1]
            confirmation = next(
                tick
                for tick, k, items in t["events"]
                if k == "physical"
                and any(e["requestId"] == home and e["status"] == "succeeded" for e in items)
            )
            departure = next(
                tick for tick, v in submitted(t) if v["arguments"].get("target") == "C3.exit"
            )
            delays[m] = departure - confirmation
            assert delays[m] >= 12
        out["S05_minimum_delay_ticks"] = delays
        for s in ("S05", "S08", "S06"):
            trace = {}
            for m in ("M0", "M", "M-A3", "B1", "B2", "B1+", "B2+"):
                q = raw(s, "D4", m)
                w = q["world"]
                gate = next((g for g in q["control"].get("guards", []) if not g["passed"]), None)
                if s == "S05":
                    left = [x for x in w["receipts"] if x["kind"] == "carrier_departed"]
                    releases = [t for t, x in submitted(q) if x["arguments"].get("target") == "C3.exit"]
                    incorrect = [item for a in left for item in a["bodyIds"] if item.startswith("M")]
                    retained = not left and not releases and len(w["machining"]["slots"]) == 9
                    assert not w["machining"]["operations"]
                elif s == "S08":
                    left = w["delivered"]
                    releases = [
                        t
                        for t, x in submitted(q)
                        if x["behavior"] == "carry_material"
                        and x["payload"]["fields"]["source"] == "T1.slot1"
                    ]
                    incorrect = [x["material"] for x in left]
                    retained = w["tableMaterial"] == "M01" and w["retained"] and not releases
                    assert not w["operations"]
                else:
                    left = w["inventory"]["events"]
                    releases = [
                        t
                        for t, x in submitted(q)
                        if x["device"] == "L1" and x["behavior"] == "release_material"
                    ]
                    incorrect = [
                        v["material"]
                        for v in left
                        if v["material"] == "M01" and v["slot"] != "STORE.slot1"
                    ]
                    retained = w["mounts"]["L1"].get("held") == "M01" and not left
                if m in ("M", "B1+", "B2+"):
                    assert gate and retained and not incorrect and not releases
                else:
                    assert not gate and releases
                    assert len(incorrect) == {"S05": 9, "S06": 0, "S08": 4}[s]
                trace[m] = dict(
                    gate_tick=gate["tick"] if gate else None,
                    retained=retained,
                    release_requests=releases,
                    delivery_ticks=[e["tick"] for e in left],
                    bad_materials=incorrect,
                    terminal_tick=q["ticks"],
                    outstanding_leases=len(q["resources"]),
                )
            out[s + "-D4"] = trace
        for m in ("M", "M0", "B1", "B2", "B1+", "B2+"):
            q = raw("S14", "F2", m)
            fault = q["control"]["injection"]
            assert fault["observedOverlap"] > 0 and q["world"]["overlapTicks"] > 0
            assert q["world"]["occupied"] == {"MC2": "M01", "MC1": "M02"}
            assert not any(t >= fault["tick"] for t, a in submitted(q))
            out.setdefault("S14_injection", {})[m] = dict(
                when=fault["tick"], overlap=fault["observedOverlap"]
            )
        out["direct_detection"] = {k: v["direct"] for k, v in data["totals"].items()}
        out["identity_mismatch"] = {k: v["false_match"] for k, v in data["totals"].items() if v["f1"]}
        assert out["identity_mismatch"]["M-A2"] == 5 and out["identity_mismatch"]["M0"] == 1
        assert out["identity_mismatch"]["M"] == 0
        assert {x["diagnosis_shift"] for x in data["relations"]} <= {"", "同阶段"}
    return out
