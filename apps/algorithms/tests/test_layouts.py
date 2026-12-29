import unittest
import tempfile
from pathlib import Path
from algorithms.scene.assembly import builtin_snapshot
from algorithms.harness.runner import run
from algorithms.planning.order import ORDERS
from algorithms.contracts import read, digest


class LayoutTests(unittest.TestCase):
    def test_every_published_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            for sid, order in ORDERS.items():
                with self.subTest(scene=sid):
                    result = run(Path(tmp) / sid, builtin_snapshot(sid), order, "plan-and-run")
                    if sid == "S06":
                        self.assertEqual(result["error"]["code"], "TARGET_UNREACHABLE")
                        continue
                    self.assertEqual(result["status"], "ready", result.get("error"))
                    folder = Path(tmp) / sid
                    index = read(folder / "call-map.json")
                    adopted = read(folder / "schedule.json")["compiled"]
                    self.assertEqual(digest(adopted), result["program"]["scheduleHash"])
                    if sid == "S01":
                        self.assertIn(["s02", "s04"], adopted["separateLanes"])
                    if sid == "S08":
                        self.assertEqual(adopted["parallelRegions"], [])
                    self.assertEqual(digest(index), result["program"]["bindingHash"])
                    ids = {s["id"] for s in result["steps"]}
                    self.assertEqual(ids, {step for row in index.values() for step in row["stepIds"]})
                    lines = result["program"]["source"].splitlines()
                    for name, row in index.items():
                        self.assertIn(name, lines[row["line"] - 1])
                    if sid == "S08":
                        self.assertEqual(
                            [row["step"] for row in index.values()], ["s01", "s02", "s03", "s04", "s05"]
                        )
                    if sid in ("S11", "S12"):
                        self.assertTrue(any(len(row["stepIds"]) > 1 for row in index.values()))
                    if sid == "S16":
                        maps = result["points"]["bindings"]["slot_sources"]
                        self.assertEqual(len(maps), 4)
                        for station, slots in maps.items():
                            self.assertEqual(len(slots), 48)
                            self.assertEqual(len(set(slots.values())), 2)
                    selected = {tid for s in result["steps"] for tid in s["transition_ids"]}
                    self.assertEqual(selected, {tid for row in index.values() for tid in row["transitions"]})
                    points = result["points"]
                    self.assertEqual(selected, {p["transition"] for p in points["points"]})
                    inventory = {p["id"]: p for p in points["points"]}
                    for edge in points["segments"]:
                        for key in ("from", "to"):
                            point = inventory[edge[key]]
                            self.assertEqual(point["subject"], edge["subject"])
                            self.assertEqual(point["transition"], edge["transition"])
