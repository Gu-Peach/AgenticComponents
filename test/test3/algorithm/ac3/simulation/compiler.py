"""Build from submitted source only. Scene overlays are applied before publication."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
from copy import deepcopy
from ac3.core import APPS, ALG, read, write, require, sha, env_for_worker
from .layout import bind_layout

COMPILER = APPS / "scripts/build-scene-catalog.py"


def build_worker():
    subprocess.run(["node", str(Path(__file__).with_name("build.mjs"))], cwd=ALG,
                   env=env_for_worker(), check=True)


def stage(fixture, code, root, condition):
    x = fixture.inputs
    src = fixture.directory
    dst = root / x.scene
    dst.mkdir(parents=True)
    manifest = read(src / "scene.json")
    require(manifest["process"] == "process.py" and manifest["goal"] == "task-spec.json",
            "Unsupported manifest")
    # Only explicitly named assets are staged. There is no fallback to a reference program.
    asset = manifest["model"]
    require((src / asset).resolve().is_relative_to(src.resolve()), "Asset escaped scene")
    (dst / asset).parent.mkdir(exist_ok=True, parents=True)
    shutil.copyfile(src / asset, dst / asset)
    shutil.copytree(src / "contracts", dst / "contracts")
    shutil.copytree(src / "device", dst / "device")
    if fixture.goal == read(src / "task-spec.json"):
        shutil.copyfile(src / "task-spec.json", dst / "task-spec.json")
    else:
        write(dst / "task-spec.json", fixture.goal)
    for path, data in fixture.overlay.items():
        require(Path(path).parts[0] in ("device", "contracts") and
                (dst / path).resolve().is_relative_to(dst.resolve()), "Invalid overlay")
        write(dst / path, data)
    targets = deepcopy(x.locations)
    for v in targets:
        if v["sorting"]:
            station = manifest["sorting_station"]
            require(station["support_device"] == v["controller"], "Mismatched line")
            if "offset_m" in condition:
                # S01 line direction is -X in world coordinates.
                require(x.scene == "S01", "Offset frame is not calibrated")
                v["position_m"][0] -= condition["offset_m"]
            station["position_m"] = v["position_m"]
        else:
            f = dst / "device" / (v["controller"] + ".json")
            d = read(f)
            loc = d["locations"][v["reference"]]
            require(loc["frame"] == "scene_world_m", "Wrong point frame")
            loc["position"] = v["position_m"]
            if v.get("orientation_xyzw"):
                loc["material_pose"]["orientation_quaternion"] = v["orientation_xyzw"]
            write(f, d)
    if condition.get("parameter"):
        dev, key = condition["device"], condition["parameter"]
        require(dev in x.devices and key in ("speed_mps", "cycle_time_s"), "Forbidden change")
        path = dst / "device" / f"{dev}.json"
        d = read(path)
        require(d["parameters"][key] == condition["before"], "Parameter baseline mismatch")
        d["parameters"][key] = condition["value"]
        write(path, d)
    planned_feeds = bind_layout(x, manifest, dst)
    write(dst / "scene.json", manifest)
    write(dst / "process.py", code)
    return dst, targets, planned_feeds


def compile_at(fixture, code, root, condition):
    require(len(code) < 1_000_000, "Program too long")
    dst, targets, planned_feeds = stage(fixture, code, root, condition)
    p = subprocess.run([sys.executable, "-B", "-X", "utf8", str(COMPILER), "--root", str(root),
                        "--scene", fixture.inputs.scene], cwd=APPS, env=env_for_worker(),
                       capture_output=True, encoding="utf-8", errors="replace", timeout=90)
    if p.returncode:
        return {"compiled": False, "error": p.stderr.strip().splitlines()[-1][:1500],
                "stage": "compile", "status": "rejected", "source": sha(code)}
    file = dst / ".generated/scene.bundle.json"
    bundle = read(file)
    x = fixture.inputs
    height = None
    if x.change:
        require(x.change["parameter"] == "body_height_m", "Unsupported geometry variant")
        height = x.change["value"]
        # Match the archived bottom-anchored layout. This changes only workpiece geometry.
        for d in bundle["devices"]:
            if d.get("prototype_ref", d["instance_id"]) == x.change["target"]:
                box = d["geometry"]["bounds"]
                box["size"][1] = height
                box["max"][1] = box["min"][1] + height
                d["parameters"]["height_m"] = height
        write(file, bundle)
    require(bundle["source_hashes"]["process.py"] == sha(code), "Program byte mismatch")
    return {"compiled": True, "stage": "compile", "source": sha(code), "targets": targets,
            "hashes": bundle["source_hashes"], "program_hash": sha(bundle["process"]),
            "task": bundle["process"]["task"], "calls": bundle["calls"], "height": height,
            "feeds": planned_feeds, "bundle": sha(file), "model": bundle["model_sha256"]}
