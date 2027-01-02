"""Domain checks for constraints chosen in a normal assistant conversation."""

import tempfile
import unittest
from pathlib import Path

from algorithms.contracts import read
from algorithms.generation import load_compiler
from algorithms.harness.runner import run
from algorithms.scene.assembly import builtin_snapshot


class AutonomousOrders(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.scene = builtin_snapshot("S08")
        self.order = {"instruction": "焊接1件工件并交还", "requirements": {"required_actor": "R1"}}

    def test_actor_must_execute_a_real_transition(self):
        ok = run(self.root / "valid", self.scene, self.order)
        self.assertEqual(ok["status"], "planned", ok.get("error"))
        self.assertTrue(any(t["actor"] == "R1" for s in ok["steps"] for t in s["transitions"]))
        bad = run(self.root / "bad", self.scene, {**self.order, "requirements": {"required_actor": "dummy"}})
        self.assertEqual(bad["status"], "blocked")
        self.assertEqual(bad["error"]["code"], "ACTOR_MISMATCH")
        self.assertNotIn("program", bad)

    def test_limit_is_an_executable_node_and_does_not_change_the_order(self):
        base = self.root / "plan"
        plan = run(base, self.scene, self.order)
        self.assertEqual(plan["status"], "planned", plan.get("error"))

        def build(name, ms):
            item = run(self.root / name, self.scene, self.order, "generate", resume=base, trial_limit_ms=ms)
            self.assertEqual(item["status"], "ready", item.get("error"))
            return item

        fault, revised = build("fault", 1), build("revised", None)
        bound = read(self.root / "fault" / "execution-bound.json")
        self.assertEqual(bound["effectiveMs"], 1)
        self.assertIsNone(bound["contractMs"])
        self.assertNotEqual(fault["program"]["hash"], revised["program"]["hash"])
        for key in ("orderHash", "snapshotHash", "points"):
            self.assertEqual(fault[key], revised[key])
        self.assertEqual(fault["compiled"]["goalHash"], revised["compiled"]["goalHash"])
        src = fault["program"]["source"]
        self.assertEqual(src.count("execution_limit_ms"), 1)
        self.assertIn("invoke('" + bound["node"] + "'", src.splitlines()[bound["line"] - 1])
        self.assertEqual(src.replace(", execution_limit_ms=1)", ")"), revised["program"]["source"])
        for invalid in ("0", "-1", "86400001", "False", "1.5", "'2'"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                load_compiler().SceneParser(
                    src.replace("execution_limit_ms=1", "execution_limit_ms=" + invalid)
                ).compile()

    def test_user_deadline_cannot_be_extended_by_trial_override(self):
        self.order["requirements"]["first_action_ms"] = 37
        for name, trial, actual in [("stricter", 1, 1), ("looser", 300, 37), ("normal", None, 37)]:
            out = self.root / name
            result = run(out, self.scene, self.order, "plan-and-run", trial_limit_ms=trial)
            self.assertEqual(result["status"], "ready", result.get("error"))
            bound = read(out / "execution-bound.json")
            self.assertEqual(bound["effectiveMs"], actual)
            self.assertEqual(bound["contractMs"], 37)
            self.assertIn("execution_limit_ms=" + str(actual) + ")", result["program"]["source"])
        for i, invalid in enumerate((0, -3, False, 3.5, 86400001)):
            bad = run(
                self.root / ("invalid" + str(i)), self.scene, self.order, "plan-and-run", trial_limit_ms=invalid
            )
            self.assertEqual(bad["error"]["code"], "DEADLINE")
            self.assertNotIn("compiled", bad)
