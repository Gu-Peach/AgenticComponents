"""在临时场景副本中注入 S01 候选停位，重新编译并运行参考程序，用逐件交付、空盘退出和运动学探针核验该候选。"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np
from stage1.prepare_scene import ROOT, read_json


def write_json(path, data):
    """以 UTF-8 写出场景与证据，禁止写入 NaN 或无穷大坐标。"""
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def replay(source, station, intent, arms, task, *, strict_reference=False):
    """检查候选与参考订单的数量和出口是否相符。严格模式还要求选臂一致。回放后核对实际停位和正运动学误差。"""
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
            chosen = next(b["deliver"] for b in intent["branches"] if b["category"] == category)
            if delivery["target"] != chosen:
                raise ValueError("Order outlets differ from the S01 reference replay fixture")
            if strict_reference and delivery["handler"] != assignments[category]:
                raise ValueError("Selected handler differs from the unmodified reference program; replay unavailable")
            renamed[delivery["handler"]] = assignments[category]
            delivery["handler"] = assignments[category]
        process = (source/manifest["process"]).read_text(encoding="utf-8")
        pattern = r"\b(?:" + "|".join(map(re.escape, renamed)) + r")\b"
        (folder/manifest["process"]).write_text(process if strict_reference else re.sub(pattern, lambda m: renamed[m[0]], process), encoding="utf-8")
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
        # 同时核对仿真实际采用的停位与若干关节构型的 TCP，避免两套运动学模型基准不一致。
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
