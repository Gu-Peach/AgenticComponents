"""Isolate all source inputs. Build the 18 authoritative scenes twice and inventory the contract use."""
from __future__ import annotations

import ast
import os
import platform
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

from inputs import materialize, validate_cases, PAIRED
from common import APPS, BUDGET, HERE, IDS, SCENES, SEEDS, SNAP, WORK, bundle, canonical, command, digest, load, sha, write


def inventory():
    sys.path.insert(0, str(SNAP / "scripts/lib"))
    from device_library import semantic_hash, dispatch_signature
    scenes = {}
    used = defaultdict(set)
    for sid in IDS:
        b = load(bundle(WORK / SEEDS[0], sid))
        ast_tree = ast.parse((SCENES / sid / "process.py").read_text(encoding="utf-8-sig"))
        counts = Counter(x.func.id for x in ast.walk(ast_tree) if isinstance(x, ast.Call) and isinstance(x.func, ast.Name))
        if counts["invoke"] != len(b["calls"]):
            raise ValueError(f"{sid} call inventory mismatch")
        dev = {d["instance_id"]: d["contract"] for d in b["devices"]}
        by_device = {}
        active = set()
        for c in b["calls"]:
            did, beh = c["device"], c["behavior"]
            contract = dev[did]
            impl = next(k for k in contract["transport_behaviors"] if k["behavior_id"] == beh)
            kind = contract["device_type"]
            active.add(kind)
            signature = semantic_hash(dispatch_signature(contract, impl))
            used[kind, beh, signature].add(sid)
            expr = contract["runtime_contract"].get("condition_model", {}).get("expressions", {})
            phases = {}
            for stage, checks in [
                ("pre", impl["condition_contract"]["preconditions"]),
                ("hold", impl["condition_contract"]["sustaining_conditions"]),
                ("post", impl["completion_contract"]["checks"]),
            ]:
                phases[stage] = {x["key"]: "parameter" if x["source"] == "parameter" else
                                 expr.get(x["key"], {}).get("status", "no_expression") for x in checks}
            source = "+".join(sorted({status for phase in phases.values() for status in phase.values()}))
            by_device[did + "." + beh] = dict(device_type=kind, signature=signature, phase=phases, source=source)
        goal = load(SCENES / sid / "task-spec.json")
        authored = load(SCENES / sid / "scene.json")
        scenes[sid] = dict(name=b["name"], budget=BUDGET[sid], profile=b.get("runtime_profile", "default"),
                           devices=len(dev), authored=len(authored["devices"]), active=sorted(active),
                           passive=sorted({c["device_type"] for c in dev.values()} - active),
                           obligations=[q["kind"] for q in goal["all"]],
                           controls={k: counts[k] for k in ("invoke", "seq", "par", "repeat", "branch", "delay", "fail")},
                           conditions=dict(Counter(k["source"] for k in by_device.values())),
                           actions=by_device, model=b["model_sha256"], sources=b["source_hashes"],
                           process_sha256=sha(canonical(b["process"]).encode()), blockers=b["blockers"])
    return dict(scenes=scenes, signatures=[dict(device=k[0], behavior=k[1], signature=k[2], scenes=sorted(ids))
                                         for k, ids in sorted(used.items())])


def prepare():
    lock = WORK / "freeze.json"
    if lock.exists():
        raise SystemExit("Refusing to replace a frozen batch. Use a fresh AC1_WORK directory.")
    WORK.mkdir(parents=True, exist_ok=True)
    expected = materialize(SCENES)
    validate_cases()
    for name in ("src", "scripts", "public/specs"):
        shutil.copytree(APPS / name, SNAP / name, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (SNAP / "public/catalog").mkdir(parents=True, exist_ok=True)
    for name in ("public/catalog/device-contract-overrides.json", "package.json", "package-lock.json", "tsconfig.json"):
        if (APPS / name).is_file():
            shutil.copyfile(APPS / name, SNAP / name)
    matrix = PAIRED / "实验用例矩阵.json"
    shutil.copyfile(matrix, WORK / "matrix.json")
    hashes = {p.relative_to(SNAP).as_posix(): digest(p) for p in sorted(SNAP.rglob("*")) if p.is_file()}
    drift = [p for p, h in hashes.items() if not p.startswith("public/scene/") and digest(APPS / p) != h]
    if drift:
        raise RuntimeError("Source changed during freeze: " + str(drift))
    for seed in SEEDS:
        subprocess.run([sys.executable, "-B", "-X", "utf8", "scripts/build-scene-catalog.py",
                        "--output-root", str(WORK / seed)], cwd=SNAP,
                       env={**os.environ, "PYTHONHASHSEED": seed}, check=True)
    builds = {}
    for sid in IDS:
        paths = [bundle(WORK / seed, sid) for seed in SEEDS]
        builds[sid] = {k: digest(p) for k,p in zip(SEEDS, paths)}
        builds[sid]["published"] = expected[sid]
        if not all(builds[sid][k] == expected[sid] for k in SEEDS):
            raise ValueError(f"Compilation no longer matches the published {sid} input")
        builds[sid]["semantic"] = [sha(canonical(load(p)["process"]).encode()) for p in paths]
    versions = {m: load(APPS / "node_modules" / m / "package.json")["version"]
                for m in ("esbuild", "jolt-physics", "three", "zod", "typescript")}
    write(WORK / "inventory.json", inventory())
    write(lock, dict(schema="test1-freeze/1", commit=command("git","rev-parse","HEAD"),
                     python=platform.python_version(), node=command("node","--version"), deps=versions,
                     platform=platform.system()+"-"+platform.machine(), timestep="1/60", budgets=BUDGET,
                     matrix=digest(WORK/"matrix.json"), design=digest(PAIRED/"protocol.json"),
                     inputs=hashes, builds=builds, inventory=digest(WORK/"inventory.json"),
                     source_delta=command("git","-c","core.safecrlf=false","diff","--name-only","HEAD","--",
                                          "apps/src", "apps/scripts", "apps/public/scene").splitlines()))
    print("Frozen", len(hashes), "files.", sum(x["41"]==x["73"]==x["published"] for x in builds.values()),
          "identical to published bundles.")


if __name__ == "__main__":
    prepare()
