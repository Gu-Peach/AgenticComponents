"""Replay the solved S01 target using an isolated, rebuilt copy of the reference fixture."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np
from prepare_scene import ROOT, read_json


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def replay(source, station, intent, arms, task):
    apps = ROOT / "apps"
    with TemporaryDirectory(prefix="ac-s01-replay-") as scratch:
        root = Path(scratch)
        folder = root / "S01"
        folder.mkdir()
        manifest = read_json(source / "scene.json")
        manifest["sorting_station"] = station
        write_json(folder/"scene.json", manifest)
        model = folder / manifest["model"]
        model.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / manifest["model"], model)
        for sub in ("device", "contracts"):
            shutil.copytree(source/sub, folder/sub)
        goal = read_json(source/manifest["goal"])
        required = task["requirements"]
        if (goal["expected"]["pallet_count"] != required["pallet_count"]
                or goal["expected"]["material_count"] != required["pallet_count"]*sum(required["items_per_pallet"].values())
                or required["deliveries_per_item"] != 1):
            raise ValueError("Order quantities differ from the S01 reference replay fixture")
        assignments = {b["category"]: b["robot"] for b in intent["branches"]}
        renamed = {}
        deliveries = next(g["items"] for g in goal["all"] if g["kind"] == "category_deliveries")
        for delivery in deliveries:
            category = delivery["category"]
            if delivery["target"] != required["delivery_targets"][category]:
                raise ValueError("Order outlets differ from the S01 reference replay fixture")
            renamed[delivery["handler"]] = assignments[category]
            delivery["handler"] = assignments[category]
        process = (source/manifest["process"]).read_text(encoding="utf-8")
        pattern = r"\b(?:" + "|".join(map(re.escape, renamed)) + r")\b"
        (folder/manifest["process"]).write_text(re.sub(pattern, lambda m: renamed[m[0]], process), encoding="utf-8")
        write_json(folder/manifest["goal"], goal)
        subprocess.run([sys.executable, "-B", str(apps/"scripts/build-scene-catalog.py"),
                        "--root", str(root), "--scene", "S01"], check=True, capture_output=True)
        report_path = root/"report.json"
        env = {**os.environ, "AC_S01_REPLAY_ROOT": str(root), "AC_SCENE_REPORT": str(report_path)}
        test = subprocess.run(["node", str(apps/"node_modules/vitest/vitest.mjs"), "run",
                               "tests/assembly/s01-integration.test.ts"], cwd=apps, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                              encoding="utf-8", errors="replace", timeout=320)
        if not report_path.exists():
            raise RuntimeError("Replay could not produce evidence:\n" + test.stdout[-2400:])
        report = read_json(report_path)
        if report["sortingTarget"] != station["position_m"]:
            raise RuntimeError("Replay used a different process point")
        fk_error = max(float(np.linalg.norm(arms[k].fk(probe["q"])[0] - probe["tcp"]))
                       for k, probes in report["fkProbes"].items() for probe in probes)
        if fk_error > 1e-6:
            raise RuntimeError(f"FK mismatch with the workbench: {fk_error} m")
        receipts = report["receipts"]
        return {"passed": test.returncode == 0 and report["status"] == "succeeded",
                "status": report["status"], "simulation_error": report.get("error"),
                "world_target_m": report["sortingTarget"], "ticks": report["ticks"],
                "overlap_ticks": report["overlapTicks"], "fk_crosscheck_max_error_m": fk_error,
                "deliveries": report["deliveries"],
                "empty_carriers_exited": [r["subjectId"] for r in receipts if r["kind"] == "carrier_departed"],
                "experiment_source_sha256": report["sourceHashes"]["scene.json"],
                "fixture": "S01 reference DSL, candidate physics, no full-link collision proof"}
