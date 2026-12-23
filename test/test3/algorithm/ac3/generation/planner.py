"""Adapters encode supported device protocols, not task identities."""
from . import cells, carriers, assemblies, logistics, packaging
from .tree import emit, assign_ids, DEFAULTS
from ac3.core import require

PROFILES = {
    "conveyor-cell": carriers.synthesize,
    "layered-unloading@1": carriers.synthesize,
    "pallet-machining@1": carriers.synthesize,
    "robot-handoff@1": cells.handoff,
    "human-indexed-processing@1": cells.indexed,
    "parallel-machine-tending@1": cells.tending,
    "warehouse.virtual-linear@1": cells.warehouse,
    "indexed-assembly-pipeline@1": assemblies.pipeline,
    "collaborative-assembly@1": assemblies.collaborative,
    "conveyor-assembly@1": assemblies.conveyor,
    "row-pallet-loading@1": logistics.rows,
    "sheet-cutting-logistics@1": logistics.cutting,
    "parallel-pallet-loading@1": logistics.shuttles,
    "layered-packaging@1": packaging.synthesize,
}


def synthesize(x, options=None):
    require(not x.blocked, f"Blocked by input: {x.blocked[:1]}")
    handler = PROFILES[x.profile]
    return handler(x, {**DEFAULTS, **(options or {})})


def rule(x, options=None):
    head, body = synthesize(x, options)
    return emit(x.scene,head,assign_ids(body))
