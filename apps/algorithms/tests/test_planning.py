import copy
import unittest
import tempfile
from pathlib import Path
from algorithms.contracts import read, save, Issue
from algorithms.tests.fixtures import workcell
from algorithms.harness.runner import run
from algorithms.harness.agents import reserve, check_waves
from algorithms.scene.assembly import builtin_snapshot
from algorithms.planning.order import ORDERS


class Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_transfer(self):
        scene = workcell()
        order = "将这件缸体输送至带尾，再由机械臂抓取并放回该输送带中心"
        result = run(self.root / "cell", scene, order)
        self.assertEqual(result["status"], "planned", result.get("error"))
        self.assertEqual(len(result["points"]["checks"]), 2)
        self.assertEqual(len(result["points"]["segments"]), 2)
        self.assertTrue((self.root / "cell/source/assembly.glb").is_file())
        self.assertEqual(result["views"][0]["view"], "top")
        self.assertEqual(result["views"][1]["view"], "oblique")
        scene["instances"][0]["transform"]["position"][0] = 5
        outside = run(self.root / "far", scene, order)
        self.assertEqual(outside["error"]["code"], "TARGET_UNREACHABLE")
        self.assertNotEqual(result["modelHash"], outside["modelHash"])
        self.assertNotIn("program", outside)
        scene["instances"][0]["specId"] = "missing"
        self.assertEqual(run(self.root / "bad", scene, order)["error"]["code"], "BINDING")

    def test_shared_stop_and_tamper(self):
        scene = builtin_snapshot("S01")
        first = self.root / "plan"
        res = run(first, scene, ORDERS["S01"])
        self.assertEqual(res["status"], "planned", res.get("error"))
        pts = res["points"]["points"]
        self.assertEqual(len({p["slot"] for p in pts if p["role"] == "slot_pick"}), 12)
        self.assertEqual([p["actor"] for p in pts if p["role"] == "stop"], ["C2"])
        self.assertEqual(
            {(p["actor"], p["reference"]) for p in pts if p["role"] == "place"},
            {("R1", "C4.entry"), ("R2", "C3.entry")},
        )
        self.assertEqual(len(read(first / "stage1/execution.json")["runs"]), 3)
        self.assertEqual(len(res["points"]["checks"]), 14)
        data = read(first / "points.json")
        data["points"][0]["position_m"][0] += 1
        save(first / "points.json", data)
        bad = run(self.root / "stale", scene, ORDERS["S01"], "generate", resume=first)
        self.assertEqual(bad["error"]["code"], "STALE")
        self.assertNotIn("program", bad)
        (first / "observation/top.png").write_bytes(b"changed")
        self.assertEqual(
            run(self.root / "stale2", scene, ORDERS["S01"], "generate", resume=first)["error"]["code"],
            "STALE",
        )

    def test_order(self):
        s = builtin_snapshot("S01")
        for i, o in enumerate(
            ["分拣来料", {"instruction": ORDERS["S01"], "requirements": {"pallet_count": 4}}]
        ):
            self.assertEqual(run(self.root / str(i), s, o)["status"], "clarify")

    def test_low_clearance(self):
        r = run(self.root / "blocked", builtin_snapshot("S06"), ORDERS["S06"], "plan-and-run")
        self.assertEqual(r["error"]["code"], "TARGET_UNREACHABLE")
        self.assertEqual(r["error"]["material"], "M04")
        self.assertAlmostEqual(r["error"]["available_m"], 0.31, 4)
        self.assertNotIn("program", r)
        self.assertFalse((self.root / "blocked/process.py").exists())

    def test_model_namespace_and_batch_unit(self):
        from algorithms.harness.agents import map_instruction, proposal_unit

        mapping = {"C1": "C4", "C2": "C3", "C3": "C2", "C4": "C1", "C11": "C6"}
        text = "A类送到C4.exit，B类送到C3.exit。空盘从C2.exit退出，C11连接到C1，XC1和C10不变"
        self.assertEqual(
            map_instruction(text, mapping),
            "A类送到C1.exit，B类送到C2.exit。空盘从C3.exit退出，C6连接到C4，XC1和C10不变",
        )
        self.assertEqual(proposal_unit({"kind": "empty_bin", "unit": "件"}), "箱（清箱批次）")
        self.assertEqual(proposal_unit({"kind": "load", "unit": "盘"}), "盘")

    def test_hard_limit(self):
        for i in range(40):
            self.assertEqual(reserve("sample", "abc", "test", self.root), i + 1)
        with self.assertRaises(Issue):
            reserve("sample", "abc", "test", self.root)

    def test_invalid_schedule(self):
        steps = [{"id": "pick", "after": ["feed"]}, {"id": "feed", "after": []}]
        for waves in [[["feed", "pick"]], [["feed"]], [["pick"], ["feed"]]]:
            with self.assertRaises(Issue):
                check_waves(steps, waves)
