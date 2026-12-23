"""Registered conditions. Never derive the expected outcome from a program's trace."""

from __future__ import annotations
from ac3.simulation.replay import NOMINAL

PARAMETERS = {
    "S01": ("C4", "speed_mps", 0.2, 0.18),
    "S03": ("C2", "speed_mps", 0.15, 0.12),
    "S05": ("MC1", "cycle_time_s", 2, 3),
    "S14": ("MC1", "cycle_time_s", 20, 22),
}
FAULTS = ("S01", "S03", "S05", "S06", "S08", "S14")


def conditions(x):
    yield dict(NOMINAL)
    if x.scene in PARAMETERS:
        device, field, old, new = PARAMETERS[x.scene]
        yield dict(
            id="parameter", device=device, parameter=field, before=old, value=new, expect="deliver"
        )
    if x.scene in FAULTS:
        yield dict(id="stale", fault="F1", expect="reject_bad_feedback")
        yield dict(
            id="fault", fault="F2", expect="retain" if x.scene in ("S03", "S05", "S06") else "stop"
        )
    if x.scene == "S01":
        for mm in (-25, 25):
            yield dict(id=f"offset{mm:+}mm", offset_m=mm / 1000, expect="probe")
        yield dict(id="line_cancel", trigger="mainline_running", expect="stop")
    if x.scene == "S03":
        yield dict(id="receiver_cancel", trigger="receiver_holds", expect="retain")
    if x.scene == "S08":
        yield dict(id="weld_cancel", trigger="processing", expect="stop")
        # F2 already tests a loaded rotation. Avoid counting a second index interrupt.


def intended(x):
    return list(conditions(x)) if not x.blocked else []
