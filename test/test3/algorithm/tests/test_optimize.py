"""Offline, no credentials or model access required."""

import ast
from collections import Counter
import json
import unittest
from unittest.mock import patch

from ac3.core import read, sha
from ac3.datasets.inputs import source, POSITIVES
from ac3.verification.inspect_dsl import diagnose, parse
from ac3.optimize.experiments import request
from ac3.optimize.planning import network, decode
from ac3.optimize.cohort import first_cases
from ac3.optimize.patching import header
from ac3.optimize.repair_study import extra_inputs
from ac3.optimize.cardinality import improve
from ac3.optimize.validation import double
from ac3.optimize.reconcile import second
from ac3.optimize import alignment, binding_repair
from ac3.optimize.experiments import validate_input
from ac3.datasets.transfer import TRANSFER


class Planning(unittest.TestCase):
    def test_input_and_graph_independent_of_default_tree(self):
        with patch("ac3.generation.planner.synthesize", side_effect=AssertionError("B0 called")), patch(
            "ac3.generation.catalog.extract", side_effect=AssertionError("v1 candidate answer")
        ):
            for s in POSITIVES:
                with self.subTest(case=s):
                    f = source(s)
                    x = f.inputs
                    n = network(x)
                    msg = request(x, n, 1)
                    self.assertFalse(set(json.loads(msg[1]["content"])) - {"订单", "工步", "策略"})
                    for key in [
                        "process.py",
                        "task-spec",
                        "controller_error",
                        "goal_succeeded",
                        "hashes",
                    ]:
                        self.assertNotIn(key, str(msg))
                    first = decode(x, n.default(), n)
                    self.assertEqual(first[0], decode(x, n.default(), n)[0])
                    self.assertEqual(set(n.nodes), {u for w in first[2]["execution"] for u in w})
                    ast.parse(first[0])

    def test_closed_cover_no_rule_fallback(self):
        x = source("S01").inputs
        g = network(x)
        for waves in (
            [["s1", "s4"]],
            [["s1", "s2", "s3", "s4", "s5"]],
            [["s1", "s2", "s3", "s4", "s2"]],
        ):
            with self.assertRaises(ValueError):
                decode(x, {**g.default(), "waves": waves}, g)
        with self.assertRaises(ValueError):
            decode(x, {**g.default(), "clearance": "absent"}, g)

    def test_dependency_projection_and_join(self):
        x = source("S01").inputs
        g = network(x)
        proposal = dict(waves=[["s4", "s1"], ["s3"], ["s2"]], clearance="carrier", stop="observed")
        raw = decode(x, proposal, g, constrained=False)
        code, _, log = decode(x, proposal, g)
        self.assertTrue(log["projected"])
        self.assertEqual(log["execution"], [["s1"], ["s3", "s2"], ["s4"]])
        self.assertNotEqual(raw[0], code)
        self.assertIn("scene.sorting", code)
        self.assertNotIn("stop_conveying", code)

    def test_branch_and_group_identifiers_can_change(self):
        x = source("S03").inputs
        net = network(x)
        net.nodes["supply"].after = ("out",)
        with self.assertRaisesRegex(ValueError, "Cycle"):
            net.schedule(net.default())

    def test_state_before_agv_pickup(self):
        x = source("S17").inputs
        code, _, _ = decode(x, network(x).default())
        self.assertIn("target=Rail.feed", code)
        self.assertEqual(code.count("transport_group'"), 3)
        for op in x.ops("transfer"):
            self.assertIn(op["target"], code)


class Repair(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = first_cases()

    def test_exactly_paired(self):
        ids = {r["uid"] for r in self.cases}
        self.assertEqual(len(ids), 42)
        self.assertEqual(Counter(q["kind"] for q in self.cases), {"controlled": 24, "natural": 18})
        extension = extra_inputs()
        self.assertEqual(len(extension), 145)
        self.assertFalse(ids & {r["uid"] for r in extension})

    def test_controlled_single_and_double(self):
        with patch("ac3.generation.planner.synthesize", side_effect=AssertionError("full solution")):
            for it in self.cases[:24]:
                x = source(it["case"]).inputs
                result, delta = improve(x, it["code"], it["issues"])
                self.assertTrue(delta)
                self.assertEqual(header(it["code"]), header(result))
                self.assertFalse(diagnose(x, result)["issues"])
        for sid in ("S03", "S08", "S14"):
            it = double(sid, 3, "missing")
            out, edits = improve(source(sid).inputs, it["code"], it["issues"])
            self.assertGreaterEqual(len(edits), 2)
            self.assertEqual(header(out), header(it["code"]))

    def test_window_not_next_axis_move(self):
        for it in self.cases[:24]:
            if not any(r["code"] in ("ACCEPT_ORDER", "HANDOFF_ORDER") for r in it["issues"]):
                continue
            _, calls = parse(improve(source(it["case"]).inputs, it["code"], it["issues"])[0])
            if it["case"].startswith("S06"):
                targets = [c.behavior for c in calls if c.device == "L1"]
                self.assertEqual(targets[:3], ["lift_to_level", "accept_material", "lift_to_level"])
            else:
                self.assertLess(
                    next(i for i, c in enumerate(calls) if c.behavior == "place_held_material"),
                    next(
                        i
                        for i, c in enumerate(calls)
                        if c.device == "R2" and c.behavior == "move_to_pose"
                    ),
                )

    def test_NO_generated_actions_from_empty_code(self):
        with self.assertRaises(ValueError):
            improve(source("S01").inputs, "", [])

    def test_unchanged_task_for_large_reflow(self):
        for it in self.cases[24:]:
            if it["case"] not in ("S12", "S16"):
                continue
            x = source(it["case"]).inputs
            reduced, edits = improve(x, it["code"], it["issues"])
            self.assertIn("prune_explicit", [e["op"] for e in edits])
            self.assertLess(len(parse(reduced)[1]), len(parse(it["code"])[1]))
            result, how = second(x, reduced, [])
            self.assertEqual(header(it["code"]), header(result))
            self.assertTrue(how)


class SupplementaryStudy(unittest.TestCase):
    def setUp(self):
        self.x = source("S10").inputs
        g = network(self.x)
        self.text = decode(self.x, g.default(), g)[0]

    def test_syntax_normalization_preserves_task(self):
        broken = self.text.replace("with seq(", "seq(", 1)
        repaired, notes = binding_repair.surface(broken)
        self.assertEqual(header(self.text), header(repaired))
        self.assertEqual([n["op"] for n in notes], ["block"])
        self.assertEqual(len(parse(self.text)[1]), len(parse(repaired)[1]))

    def test_motion_completion_preserves_all_work(self):
        partial = "".join(
            l
            for l in self.text.splitlines(True)
            if "move_to_pose" not in l and "stop_conveying" not in l
        )
        result, edits = alignment.choose(self.x, partial)
        self.assertEqual(edits[0]["regime"], "motion_only")
        self.assertEqual(header(partial), header(result))
        self.assertEqual(
            alignment.inventory(result, work_only=True), alignment.inventory(partial, work_only=True)
        )
        self.assertEqual(alignment.inventory(result), alignment.inventory(self.text))

    def test_refuse_to_replace_missing_processing_or_changed_material(self):
        broken = self.text.replace("item.material", "other.material", 1)
        broken = "".join(l for l in broken.splitlines(True) if "stop_conveying" not in l)
        self.assertIsNone(alignment.projected(self.x, broken))
        almost_empty = "".join(
            l for l in self.text.splitlines(True) if "invoke(" not in l or "move_to_pose" in l
        )
        self.assertIsNone(alignment.projected(self.x, almost_empty))

    def test_refuse_unrelated_or_changed_order(self):
        from ac3.optimize.patching import provenance

        with self.assertRaisesRegex(ValueError, "task declaration"):
            provenance(self.text, self.text.replace("count=1", "count=3", 1))
        with self.assertRaises(ValueError):
            alignment.choose(self.x, "pass")

    def test_join_check_uses_capabilities(self):
        x = source("S13").inputs
        g = network(x)
        program = decode(x, g.default(), g)[0]
        self.assertTrue(alignment.covers_joins(x, program))
        self.assertFalse(alignment.covers_joins(x, program.replace("with par(", "with seq(")))

    def test_no_replacement_for_blocked_input(self):
        negative = [source(k).inputs for k in TRANSFER if k.endswith("missing")]
        self.assertEqual(len(negative), 6)
        for x in negative + [source("S06").inputs]:
            with self.assertRaises(ValueError):
                validate_input(x)
            with self.assertRaises(ValueError):
                network(x)

    def test_bounded_local_rebinding(self):
        valid, notes = binding_repair.restore(self.x, self.text)
        self.assertEqual(header(self.text), header(valid))
        self.assertEqual(alignment.inventory(valid), alignment.inventory(self.text))
        self.assertFalse([n for n in notes if n["op"] == "remove_unmatched"])


class IndividualUse(unittest.TestCase):
    def test_blocked_case_never_opens_file_or_submits(self):
        from ac3.optimize.single import emit_case, repair_one

        with patch("ac3.optimize.single.recheck", side_effect=AssertionError("blocked simulation")):
            self.assertTrue(emit_case("S06", 1, "never-read.json")["blocked"])
            self.assertTrue(repair_one("S06", "never-read.py")["blocked"])

    def test_unsafe_proposal_not_silently_replaced(self):
        from ac3.optimize.single import emit_case
        from ac3.core import write
        from pathlib import Path
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as scratch:
            bad = write(Path(scratch) / "malformed.json", dict(waves=[["unknown"]]))
            with self.assertRaises(ValueError):
                emit_case("S01", 1, bad)

    def test_public_prompt_and_archive_independent_candidate(self):
        from ac3.optimize.single import emit_case
        from ac3.core import write
        from pathlib import Path
        from tempfile import TemporaryDirectory

        x = source("S01").inputs
        g = network(x)
        with TemporaryDirectory() as scratch, patch("ac3.optimize.single.WORK", Path(scratch)), patch(
            "ac3.optimize.experiments.ask", side_effect=AssertionError("Unexpected model call")
        ):
            self.assertEqual(emit_case("S01", 2)["messages"], request(x, g, 2))
            proposal = write(Path(scratch) / "decision.json", g.default())
            result = emit_case("S01", 2, proposal)
            self.assertEqual(result["source"], sha(decode(x, g.default(), g)[0]))
            self.assertEqual(sha(Path(result["path"])), result["source"])
