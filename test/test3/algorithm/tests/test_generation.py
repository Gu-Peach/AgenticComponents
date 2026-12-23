from __future__ import annotations

import ast
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ac3.core import WORK, LAB, SCENES, read, sha
from ac3.datasets.inputs import BASE_CASES, POSITIVES, IDS, source, project
from ac3.datasets.transfer import TRANSFER
from ac3.generation.catalog import extract, tree_from_answer, map_actions, expr
from ac3.generation.tree import assign_ids, walk
from ac3.generation.planner import rule
from ac3.generation.prompts import generation_messages
from ac3.generation.model import reserve, ledger
from ac3.experiments.constrained import schedule, choices
from ac3.simulation.compiler import compile_at
from ac3.verification.inspect_dsl import diagnose


class DatasetTests(unittest.TestCase):
    def test_full_inventory_and_aliases(self):
        all_cases = [source(s).inputs for s in IDS]
        self.assertEqual(sum(len(x.steps) for x in all_cases), 147)
        self.assertEqual(sum(len(x.operations) for x in all_cases), 711)
        self.assertEqual(sum(len(x.points) for x in all_cases), 2370)
        self.assertEqual([x.scene for x in all_cases if x.blocked], ["S06"])
        x = all_cases[0]
        self.assertEqual(
            (x.op("dock")["device"], x.ops("unload_slot")[0]["target"]), ("C2", "C4.entry")
        )
        self.assertAlmostEqual(x.locations[0]["position_m"][0], -0.445070711)

    def test_capability_and_geometric_rejections(self):
        with self.assertRaisesRegex(ValueError, "Blocked by input"):
            rule(source("S06").inputs)
        self.assertFalse(source("S06-low").inputs.blocked)
        for case in TRANSFER:
            x = source(case).inputs
            self.assertEqual(bool(x.blocked), case.endswith("missing"))
            if x.blocked:
                self.assertTrue(all(r["check"] == "required_skill_unavailable" for r in x.blocked))

    def test_integrity_before_model(self):
        with self.assertRaisesRegex(ValueError, "Non-injective"):
            project({}, {}, {"first": "A", "second": "A"})

    def test_reference_access_not_required(self):
        raw = Path.read_bytes

        def refuse(p):
            if p.name in {"process.py", "replay.json", "scene.bundle.json", "receipts.json"}:
                self.fail(f"Generator read {p.name}")
            return raw(p)

        with patch.object(Path, "read_bytes", refuse):
            for s in POSITIVES:
                x = source(s).inputs
                head, _, cat, loops = extract(x)
                msg = generation_messages(x, head, cat, loops, "M")
                projection = msg[1]["content"]
                for key in (
                    "reference_program",
                    "task-spec.json",
                    "evaluation",
                    "goal_succeeded",
                    "model_sha256",
                    "required_operations",
                    "API_KEY",
                    "R1_pick_place",
                ):
                    self.assertNotIn(key, projection)
                self.assertTrue(rule(x).startswith("with process("))

    def test_rate_limit_atomic(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "cap.sqlite"
            ledger(path).close()

            def reserve_one(i):
                try:
                    return reserve(str(i), "test", path=path, cap=4)
                except RuntimeError:
                    return None

            with ThreadPoolExecutor(6) as pool:
                ids = list(pool.map(reserve_one, range(25)))
            self.assertEqual(sorted(i for i in ids if i), list(range(1, 5)))


class GenerationTests(unittest.TestCase):
    def test_headers_and_coverage(self):
        for scene in POSITIVES:
            with self.subTest(scene=scene):
                x = source(scene).inputs
                head, tree, cat, loops = extract(x)
                assign_ids(tree)
                actions, bindings, trace = map_actions(x, tree)
                self.assertEqual(len(trace), len(x.operations))
                self.assertTrue(all(t["points"] for t in trace.values()))
                self.assertEqual(len({a["id"] for a in actions}), len(bindings))
                self.assertEqual(rule(x), rule(x))
                self.assertFalse(diagnose(x, rule(x))["issues"])

    def test_ir_contains_no_free_python(self):
        for item in ("__import__('os')", "os.system('run')", "a; b", "lambda: 1", "f(*args)"):
            with self.assertRaises((ValueError, SyntaxError)):
                expr(item)
        self.assertEqual(expr("quantity(180, '°')"), "quantity(180, '°')")
        x = source("S01").inputs
        h, d, c, l = extract(x)
        for invalid in ("absent", ["par", next(iter(c))], ["fallback", "missing"]):
            with self.assertRaises(ValueError):
                tree_from_answer(x, dict(tree=invalid), c, l, "M")

    def test_discharge_policy_does_not_change_material_count(self):
        x = source("S01").inputs
        h, d, cat, loops = extract(x)
        opt = choices(x, d)
        decision = dict(priority=opt["priority"], parallel=True, withdraw="pallet", stop=False)
        header, tree = schedule(x, decision, opt)
        self.assertEqual(header, h)
        self.assertTrue(
            all(len(scope) == 1 for n, scope in walk(tree) if n.get("behavior") == "move_to_pose")
        )
        self.assertEqual(sum(n["kind"] == "par" for n, _ in walk(tree)), 2)
        with self.assertRaises(ValueError):
            schedule(x, {**decision, "priority": ["Unknown"]}, opt)

    def test_process_and_angle_have_different_bindings(self):
        s = rule(source("S08").inputs)
        for part in ["station=T1.slot1", "tool='torch'", "process='weld'", "quantity(180, '°')"]:
            self.assertIn(part, s)
        self.assertNotIn("T1.index2", s)

    def test_compile_each_profile_twice(self):
        WORK.mkdir(parents=True, exist_ok=True)
        for scene in POSITIVES:
            with self.subTest(scene=scene):
                f = source(scene)
                code = rule(f.inputs)

                def compile_once():
                    with tempfile.TemporaryDirectory(dir=WORK) as scratch:
                        return compile_at(f, code, Path(scratch), {"id": "nominal"})

                a = compile_once()
                b = compile_once()
                self.assertTrue(a["compiled"], a.get("error"))
                self.assertEqual(a["program_hash"], b["program_hash"])
                self.assertEqual(a["bundle"], b["bundle"])
                self.assertEqual(a["hashes"]["task-spec.json"], sha(f.directory / "task-spec.json"))
