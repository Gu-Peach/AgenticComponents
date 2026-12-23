import tempfile
from pathlib import Path
import unittest
from ac3.core import LAB, WORK, read, sha
from ac3.datasets.inputs import source
from ac3.datasets.repairs import calibration, mutation, CELLS
from ac3.verification.inspect_dsl import diagnose
from ac3.verification.repair import local_rule, patch_text
from ac3.generation.planner import rule
from ac3.robustness.conditions import conditions
from ac3.robustness.freeze import verify_overlay
from ac3.robustness.score import stale_feedback


class DiagnosisTests(unittest.TestCase):
    def test_known_defects_and_legal_equivalents(self):
        with tempfile.TemporaryDirectory() as folder:
            rows = calibration(Path(folder))
        self.assertEqual(len(rows), 54)
        self.assertTrue(all(row["correct"] for row in rows))

    def test_24_permutations_independent_of_node_names(self):
        for s in CELLS:
            x = source(s).inputs
            for i in range(1, 5):
                with self.subTest(case=s, mutation=i):
                    code, label = mutation(x, i)
                    before = diagnose(x, code)["issues"]
                    self.assertIn(label["category"], [r["code"] for r in before])
                    patch, info = local_rule(x, code, before)
                    self.assertEqual(info["type"], "local")
                    self.assertNotEqual(code, patch)
                    self.assertEqual(diagnose(x, patch)["issues"], [])

    def test_locality(self):
        with self.assertRaises(ValueError):
            patch_text("with process\n    pass\n", [{"start": 1, "end": 2, "text": "rewritten"}])
        with self.assertRaises(ValueError):
            patch_text(
                "root\n1\n2\n",
                [{"start": 2, "end": 3, "text": "x"}, {"start": 2, "end": 2, "text": "y"}],
            )

    def test_false_early_advance(self):
        req = dict(
            activationId="a", requestId="1", subjectId="M02", device="R1", behavior="pick", runId="test"
        )
        raw = {**req, "status": "succeeded"}
        forged = {**raw, "subjectId": "M01"}
        d = {
            "events": [(1, "submit", req), (3, "physical", [raw]), (3, "injected", [forged])],
            "activations": [dict(id="a", requestId="1", state="succeeded")],
            "status": "succeeded",
        }
        checks, diag = stale_feedback(d, {"request": "1", "tick": 3}, {"complete": True})
        self.assertFalse(checks["rejected_wrong_identity"])
        d["events"].append((4, "physical", [raw]))
        checks, diag = stale_feedback(d, {"request": "1", "tick": 3}, {"complete": True})
        self.assertTrue(all(checks.values()))

    def test_no_overlay_can_change_frozen_program(self):
        signature = {
            "engine": "version",
            "process": "source",
            "compiled": "tree",
            "model": "glb",
            "goal": "goal",
            "task": sha("order"),
            "feed_assignment": sha([]),
            "environment": {"task-spec.json": "goal"},
        }
        meta = dict(
            source="source",
            request={"version": "version"},
            task="order",
            feeds=[],
            model="glb",
            compiled=True,
            program_hash="tree",
            hashes={"task-spec.json": "goal"},
        )
        verify_overlay(meta, {"hashes": signature}, {})
        for bad in (
            dict(program_hash="different"),
            dict(task="new"),
            dict(hashes={"task-spec.json": "goal", "other": "extra"}),
        ):
            with self.assertRaises(ValueError):
                verify_overlay({**meta, **bad}, {"hashes": signature}, {})

    def test_expected_classes(self):
        cfg = list(conditions(source("S01").inputs))
        self.assertEqual(len({v["id"] for v in cfg}), len(cfg))
        self.assertEqual(sum(r["expect"] == "probe" for r in cfg), 2)
        self.assertIn("retain", [r["expect"] for r in conditions(source("S03").inputs)])
        self.assertIn("stop", [r["expect"] for r in conditions(source("S08").inputs)])
