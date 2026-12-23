"""A join is a partial order, not the left-to-right order of the source file."""

from __future__ import annotations
import unittest
from copy import deepcopy

from ac3.core import LAB, read
from ac3.verification.temporal import expand, correlate


class TimingTests(unittest.TestCase):
    def setUp(self):
        self.task = {"pallets": [], "jobs": [{"material": "W"}]}

        def cmd(name, dev):
            return {
                "kind": "invoke",
                "id": name,
                "device": {"kind": "ref", "name": dev},
                "behavior": "step",
                "arguments": {},
            }

        self.tree = {
            "kind": "seq",
            "children": [
                {"kind": "par", "join": "all", "children": [cmd("a", "X"), cmd("b", "Y")]},
                cmd("c", "Z"),
            ],
        }

        def request(name, dev):
            return dict(
                requestId=name,
                activationId="run/" + name + "/1",
                device=dev,
                behavior="step",
                arguments={},
            )

        self.a, self.b, self.c = (request(k, v) for k, v in zip("abc", "XYZ"))
        self.events = [
            [1, "submit", self.b],
            [1, "submit", self.a],
            [2, "physical", [{**self.b, "status": "accepted"}, {**self.a, "status": "accepted"}]],
            [3, "physical", [{**self.b, "status": "succeeded"}]],
            [4, "physical", [{**self.a, "status": "succeeded"}]],
            [4, "submit", self.c],
            [5, "physical", [{**self.c, "status": "accepted"}, {**self.c, "status": "succeeded"}]],
        ]

    def test_join_requires_both(self):
        self.assertTrue(correlate(self.tree, self.task, {"events": self.events})["passed"])
        self.events[4], self.events[5] = self.events[5], self.events[4]
        result = correlate(self.tree, self.task, {"events": self.events})
        self.assertIn(["dependency", "c"], result["violations"])

    def test_different_arguments_not_equivalent(self):
        self.c["arguments"] = {"extra": True}
        self.assertIn(
            ["binding", "c"], correlate(self.tree, self.task, {"events": self.events})["violations"]
        )

    def test_exclusive_selector_and_bounded_expansion(self):
        t = {
            "kind": "branch",
            "mode": "exclusive",
            "cases": [{"condition": {"kind": "literal", "value": True}, "body": self.tree}],
            "otherwise": self.tree,
        }
        self.assertEqual(len(expand(t, self.task)), 3)
        t["cases"].append(deepcopy(t["cases"][0]))
        with self.assertRaises(ValueError):
            expand(t, self.task)
        loop = {
            "kind": "repeat",
            "over": {"kind": "field", "base": {"kind": "ref", "name": "task"}, "field": "jobs"},
            "limit": {"kind": "literal", "value": 0},
            "bind": "item",
            "body": self.tree,
        }
        with self.assertRaises(ValueError):
            expand(loop, self.task)

    def test_materials_and_carrier_are_never_interchangeable(self):
        root = LAB / "results/2026-12-15/programs/S01/M"
        events = expand(read(root / "tree.json"), read(root / "task.json"))
        arrivals = [v["material"] for v in events if v["args"].get("target") == "scene.sorting"]
        self.assertEqual(arrivals, ["P01", "P02", "P03"])
        self.assertEqual(
            len({v["material"] for v in events if v["behavior"] == "release_material"}), 36
        )
        self.assertEqual(len(events), 156)
