"""Frozen, post-design transfer cases. Reuse local per-operation geometry, never relabel tests
after seeing a candidate's score. A new count changes the case, not a frozen program.
"""

from __future__ import annotations
from copy import deepcopy
import shutil
import threading

from ac3.core import WORK, require, sha, write, read
from .inputs import source

COUNTS = {"S01": (1, 2), "S03": (1, 3), "S05": (2, 3), "S08": (1, 3), "S16": (4, 6), "S17": (2, 4)}
MISSING = {
    "S01": "unload_slot",
    "S03": "handoff",
    "S05": "process_machine",
    "S08": "process_tool",
    "S16": "agv_group",
    "S17": "transfer",
}
TRANSFER = tuple(
    f"{s}-{suffix}" for s, ns in COUNTS.items() for suffix in [*(f"n{n}" for n in ns), "missing"]
)
LOCK = threading.Lock()


def materialize(f, scene):
    root = WORK / "cases" / f.inputs.id / sha(scene)[:12]
    dst = root / f.inputs.scene
    with LOCK:
        if not (dst / "scene.json").exists():
            dst.mkdir(parents=True, exist_ok=True)
            for k in ("device", "contracts"):
                shutil.copytree(f.directory / k, dst / k, dirs_exist_ok=True)
            file = scene["model"]
            (dst / file).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f.directory / file, dst / file)
            write(dst / "task-spec.json", f.goal)
            write(dst / "scene.json", scene)
        require(
            read(dst / "scene.json") == scene and read(dst / "task-spec.json") == f.goal,
            "Transfer fixture changed",
        )
    f.directory = dst


def unavailable(x):
    return [
        dict(
            check="required_skill_unavailable",
            device=t["device"],
            skill=t["behavior"],
            step=t["step"],
            transition=t["transition"],
        )
        for t in x.operations
        if t["behavior"] not in x.devices[t["device"]]["skills"]
    ]


def variant(case):
    require(case in TRANSFER, "Unknown case")
    sid, suffix = case.split("-")
    f = source(sid)
    x = f.inputs
    x.id = case
    if suffix == "missing":
        op = x.ops(MISSING[sid])[0]
        del x.devices[op["device"]]["skills"][op["behavior"]]
        x.blocked = unavailable(x)
        x.hashes.update(capability_projection=sha(x.devices))
        return f
    n = int(suffix[1:])
    old = x.count
    goal = f.goal
    groups = {rule["kind"]: rule for rule in goal["all"]}
    x.batches["count"] = n
    scene = read(f.directory / "scene.json")
    if x.pallets:
        per = len(x.materials) // old
        x.identities["pallet_ids"] = [f"P{v:02d}" for v in range(1, n + 1)]
        x.identities["material_ids"] = [
            f"M{i:02d}_{j:02d}" for i in range(1, n + 1) for j in range(1, per + 1)
        ]
    else:
        x.identities["material_ids"] = x.materials[: n * len(x.materials) // old]
    goal["expected"].update(
        deepcopy(x.identities), pallet_count=len(x.pallets), material_count=len(x.materials)
    )
    if sid == "S01":
        x.instruction = x.instruction.replace("三盘", f"{n}盘")
        rule = groups["category_deliveries"]
        rule["items"] = [r for r in rule["items"] if r["material"] in x.materials]
        groups["all_pallets_empty_and_exited"]["ids"] = x.pallets
    if sid in ("S03", "S08"):
        x.instruction = x.instruction.replace("四件", f"{n}件")
        rule = groups["all_delivered_once"]
        rule["items"] = [r for r in rule["items"] if r["material"] in x.materials]
    if sid == "S05":
        x.instruction = x.instruction.replace("单盘九件", f"连续{n}盘，每盘九件")
        groups["all_pallets_loaded_and_departed"]["ids"] = x.pallets
        rows = groups["processed_and_returned"]
        slots = [row["slot"].split(".")[-1] for row in rows["items"]]
        rows["items"] = [
            dict(material=m, slot=x.pallets[i // per] + "." + slots[i % per])
            for i, m in enumerate(x.materials)
        ]
    if sid == "S16":
        rule = groups["wrapped_pallets_delivered"]
        rule.update(pallets=x.pallets, box_count=n * 48, sheet_count=n * 2)
        x.instruction = (
            x.instruction.replace("八盘", f"{n}盘")
            .replace("384 ", f"{48*n} ")
            .replace("16 张", f"{2*n} 张")
        )
        x.env["stack_nodes"] = x.env["stack_nodes"][:n]
    if sid == "S17":
        x.instruction = x.instruction.replace("五张", f"{n}张").replace("五件", f"{n}件")
        x.env["threshold"] = n
        rule = groups["three_contours_per_sheet"]
        rule["sheets"] = rule["sheets"][:n]
        bins = groups["sorted_groups_delivered"]
        bins["size"] = n
        bins["groups"] = {k: v[:n] for k, v in bins["groups"].items()}
    goal["description"] = f"Transfer {sid} / {n} batches"
    for v in x.operations + x.points + x.slots:
        if "batches" in v:
            vs = v["batches"]
            if vs == list(range(1, old + 1)):
                v["batches"] = list(range(1, n + 1))
            elif sid == "S17" and vs == [old]:
                v["batches"] = [n]
            else:
                v["batches"] = [b for b in vs if b <= n]
        if (
            sid == "S17"
            and v.get("units") == old
            or sid == "S16"
            and v.get("step") == "b1_s1"
            and v.get("units") == old
        ):
            v["units"] = n
    x.stock = [dict(deepcopy(x.stock[(i - 1) % len(x.stock)]), batch=i) for i in range(1, n + 1)]
    scene["environment"] = x.services
    x.hashes.update(transfer=sha([x.instruction, x.identities, x.operations, x.points, x.stock, scene]))
    if sid in ("S16", "S17"):
        materialize(f, scene)
    return f
