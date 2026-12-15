"""四类几何后端、预算和统计不变量。实景检查只读 v10，未归档时保留纯数值单元测试。"""

from pathlib import Path
import json
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from stage1.process_experiment import ROOT
from stage2.benchmark import matrix
from stage2.planner import CONFIG
from stage2.geometry import Budget, Evidence, Exhausted, segment_box_gap
from stage2.frames import domains, decode
from stage2.problem import configure, load_problem
from stage2.solvers.agv import solve_agv
from stage2.solvers.carrier_storage import carrier_ledger, storage
from stage2.solvers.contacts import supported_center
from stage2.solvers.linear_axes import solve_axes
from stage2.solvers.kinematics import CalibratedArm
from stage2.search import samples, solve
from stage2.navigation_sensitivity import align_grid
from stage2.ablations import connected
from stage2.statistics_report import summary

CFG = json.loads(CONFIG.read_text(encoding="utf-8"))


def budget():
    return Budget(CFG["development_limits"])


def altered(sid, value):
    return {**next(c for c in CFG["layout_variants"] if c["scene"] == sid), "value": value}


class GeometryTests(unittest.TestCase):
    def test_budget_is_hard(self):
        b = budget()
        b.use("ik_targets", b.limits["ik_targets"])
        with self.assertRaises(Exhausted):
            b.use("ik_targets")
        self.assertEqual(b.counts["ik_targets"], 40000)

    def test_segment_contact_and_interior(self):
        # 两端均在障碍外，只有路径内部侵入。
        k, x = segment_box_gap([-2, 0, 0], [3, 0, 0], [-1, -1, -1], [1, 1, 1])
        self.assertAlmostEqual(k, -1)
        self.assertTrue(np.allclose(x, [0, 0, 0]))
        self.assertAlmostEqual(segment_box_gap([1, 2, -3], [1, 2, 3], [-1, -1, -1], [1, 1, 1])[0], 1)
        self.assertAlmostEqual(segment_box_gap([1, 0, 0], [1, 0, 0], [-1, -1, -1], [1, 1, 1])[0], 0)

    def test_rigid_support_along_z(self):
        b = {"entry": [3.0, 0.25, -3.0], "exit": [3.0, 0.25, -1.0], "width": 1}
        data = {
            "bindings": {"line.stop": {"type": "line", "support": "line", "payload": "tray"}},
            "carriers": {"tray": {}},
            "devices": {
                "tray": {
                    "geometry": {
                        "world_position": [1.0, 0.1, 5.0],
                        "bounds": {"min": [0.6, 0.1, 4.4], "max": [1.4, 0.25, 5.6]},
                    }
                }
            },
            "belts": {"line": b},
            "locations": {"line.stop": {"origin": "belt_surface"}},
        }
        space = domains(data)
        self.assertAlmostEqual(space["line.stop"]["low"][0], 0.6)
        self.assertAlmostEqual(space["line.stop"]["high"][0], 1.4)
        stop, _ = decode(space, {"line.stop": [1.0]})
        self.assertTrue(np.allclose(stop["line.stop"], [3.0, 0.25, -2.0]))

    def test_entry_boundary_vs_calibrated_center(self):
        loc = "lane.in"
        data = {
            "devices": {"lane": {"locations": {loc: {}}}},
            "locations": {loc: {"owner": "lane", "role": "entry", "position": [0, 0, 0]}},
            "belts": {"lane": {"entry": [0, 0, 0], "exit": [0, 0, -2]}},
        }
        size = [0.3, 0.4, 0.2]
        self.assertAlmostEqual(supported_center(data, loc, {}, size)[2], -np.linalg.norm(size) - 0.02)
        data["devices"]["lane"]["locations"][loc]["reference"] = "material_bottom_center"
        self.assertTrue(np.allclose(supported_center(data, loc, {}, size), [0, 0.2, 0]))

    def test_seed_and_domain(self):
        d = {"A": {"low": [-0.8], "high": [0.4]}, "B": {"low": [0.0, 1.0, 2.0], "high": [1.0, 1.0, 3.0]}}
        v = samples(d, "B2", 17, 10)
        self.assertEqual(v, samples(d, "B2", 17, 10))
        self.assertNotEqual(v, samples(d, "B2", 29, 10))
        self.assertTrue(all(x["B"][1] == 1 for x in v))
        self.assertEqual(len(samples(d, "B0", None, 10)), 1)

    def test_margins_and_pass_are_separate(self):
        t = {"step": "s", "id": "t", "actor": "arm", "subject": "workpiece"}
        report = Evidence()
        report.check(t, "signed_gap", -0.001, 0.002)
        self.assertEqual(report.margin(), -0.5)
        self.assertFalse(report.record()["geometry_feasible"])

    def test_navigation_geometry(self):
        cell = {"regions": [[0, 0, 8, 10]], "obstacles": [[0, 4, 3, 4.2], [5, 4, 8, 4.2]], "grid": 0.45}
        self.assertEqual(connected(cell, [4, 1.6], [4, 8], 1.01), "blocked")
        self.assertEqual(connected(cell, [4, 1.6], [4, 8], 0.99), "connected")
        proposed = align_grid(cell, 0.99)
        self.assertTrue(0 < proposed["grid_m"] <= cell["grid"])
        self.assertEqual(proposed["center_m"], 4.0)

    def test_matrix_and_weighting(self):
        jobs = list(matrix(CFG))
        self.assertEqual(len(jobs), 624)
        self.assertEqual(len(set(j["path"] for j in jobs)), 624)
        self.assertEqual(len({(r["scene"], r["layout"]) for r in jobs}), 48)
        self.assertEqual(len([j for j in jobs if j["method"] == "B2"]), 480)
        data = []
        for j in jobs:
            hit = j["scene"] == "S01"
            data.append(
                {
                    **j,
                    "layout_label": "",
                    "label": "feasible",
                    "admissible": True,
                    "scope": "workbench",
                    "geometry": hit,
                    "accepted": hit,
                    "goal": hit,
                    "level": "E2",
                    "verdict": "",
                    "reason": "",
                    "ik": 0,
                    "sweep": 0,
                    "astar": 0,
                    "solver_s": 1.0,
                    "first_s": 0.1 if hit else None,
                    "replay_s": 1.0,
                    "common_s": 0.0,
                    "candidates": 1,
                    "backtracks": 0,
                    "checkpoints": {k: hit for k in ("5", "30", "120")},
                }
            )
        for row in summary(data):
            if row["scope"] == "all":
                self.assertAlmostEqual(row["accepted"], 6 / 48)
                self.assertAlmostEqual(row["scene_accepted"], 1 / 18)


@unittest.skipUnless((ROOT / "protocol.json").exists(), "需要 v10 工步归档")
class DatasetGeometryTests(unittest.TestCase):
    def test_flat_release_uses_rotated_mesh(self):
        """料箱内的侧立外廓和水平出料时的物理支承高度不同。"""
        a = configure(load_problem(ROOT, "S10"))
        candidate = solve(a, CFG, "B0")["candidate"]
        centers = [p for p in candidate["points"] if p["role"] == "deposit"]
        self.assertEqual(len(centers), 12)
        for p in centers:
            base = a["locations"][p["reference"]]["position"][1]
            self.assertAlmostEqual(p["support_offset_m"], 0.010, places=5)
            self.assertAlmostEqual(p["position_m"][1] - base, p["support_offset_m"], places=6)
            self.assertAlmostEqual(p["size_m"][1], 0.020, places=5)
            self.assertAlmostEqual(np.linalg.norm(p["orientation_xyzw"]), 1.0)

    def test_common_stop_observability(self):
        data = configure(load_problem(ROOT, "S01"))
        ref = next(iter(data["bindings"]))
        self.assertNotIn("position", data["locations"][ref])
        self.assertNotIn("reach_cost", json.dumps(data))
        result = solve(data, CFG, "B0")
        self.assertTrue(result["geometry_feasible"])
        points = result["candidate"]["points"]
        self.assertEqual(len({p["slot"] for p in points if p["role"] == "slot_pick"}), 12)
        self.assertEqual(sum(p["role"] == "stop" for p in points), 1)
        self.assertEqual(len(result["candidate"]["injection"]), 1)
        # 换用任意编号不能改变计算。场景 ID 仅用于读取、归档和图题。
        data["scene_id"] = "anonymous"
        self.assertEqual(
            solve(data, CFG, "B0")["candidate"]["candidate_sha256"], result["candidate"]["candidate_sha256"]
        )

    def test_fk_matches_sampling(self):
        d = load_problem(ROOT, "S03")
        for a in [dev for dev in d["devices"].values() if dev["kind"] == "robot_arm"]:
            model = CalibratedArm(a)
            q = np.array([[0.01, 0.6, -0.5, 0.0, 0.5, -0.2], [0.0] * 6])
            self.assertTrue(np.allclose(model.states(q)[0], model.fk(q), atol=1.0e-9))

    def test_yaw_is_relative_to_nominal(self):
        base = load_problem(ROOT, "S03")
        obj = configure(base, altered("S03", -15))
        d = domains(obj)["R2.handoff"]
        self.assertEqual((d["low"][-1], d["high"][-1]), (-20, -10))
        self.assertNotIn("yaw_deg", base["bindings"]["R2.handoff"])

    def test_warehouse_not_ordinal(self):
        base = load_problem(ROOT, "S06")
        for value, expected in ((0.30, True), (0.34, False), (0.46, False)):
            report = solve_axes(configure(base, altered("S06", value)), {}, budget())
            self.assertEqual(not report.errors, expected)
            if not expected:
                self.assertEqual(report.errors[0]["check"], "loaded_sweep")
                self.assertAlmostEqual(report.errors[0]["physical_gap_m"], 0.31 - value, places=5)

    def test_loader_independent_strokes(self):
        base = load_problem(ROOT, "S13")
        for value, expected in ((1.45, True), (1.4, False)):
            a = configure(base, altered("S13", value))
            ev, groups = carrier_ledger(a)
            ev.merge(solve_axes(a, groups, budget()))
            self.assertEqual(not ev.errors, expected)
            strokes = [p["stroke_m"] for p in ev.points if p["role"] == "push"]
            self.assertEqual(len(strokes), 3)
            self.assertTrue(np.allclose(np.diff(strokes), [-0.3, -0.3]))
        self.assertEqual(base["devices"]["G1"]["axis"]["limits_m"][1], 1.55)

    def test_actual_group_and_release_count(self):
        for sid, expected in [("S16", 18), ("S17", 6)]:
            a = configure(load_problem(ROOT, sid))
            ev = solve_agv(a, budget(), CFG["navigation_profiles"])
            self.assertEqual(len(ev.moves), expected)
            self.assertFalse(ev.errors)
        a = load_problem(ROOT, "S16")
        ev, groups = carrier_ledger(a)
        self.assertFalse(ev.errors)
        self.assertEqual(
            sum(len(groups[t["id"]]) * len(t["batches"]) for t in a["operations"] if t.get("grip_size") == 4),
            96,
        )
        a = load_problem(ROOT, "S18")
        ev = storage(a, Evidence())
        self.assertEqual(len({p["reference"] for p in ev.points if p["role"] == "park"}), 4)

    def test_different_support_and_remote_exit(self):
        a = load_problem(ROOT, "S02")
        self.assertEqual(len({v["support"] for v in a["bindings"].values()}), 3)
        self.assertEqual(load_problem(ROOT, "S15")["locations"]["C2.exit"]["support"], "C1")
        self.assertEqual(load_problem(ROOT, "S17")["locations"]["C5.exit"]["support"], "C7")

    def test_broken_layer_blocks_order(self):
        a = load_problem(ROOT, "S02")
        loc = a["devices"]["P1"]["locations"]["P1.lower01"]
        loc["position"][2] += 0.1
        ev, _ = carrier_ledger(a)
        self.assertIn("vertical_support", {e["check"] for e in ev.errors})


if __name__ == "__main__":
    unittest.main()
