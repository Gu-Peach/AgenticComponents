from pathlib import Path
import unittest
from algorithms.verification.st import project
from algorithms.contracts import read, PUBLIC, digest


class STTests(unittest.TestCase):
    def test_catalog(self):
        for entry in read(PUBLIC / "scene/index.json")["entries"]:
            sid = entry["id"]
            with self.subTest(sid=sid):
                bundle = read(PUBLIC / "scene" / sid / ".generated/scene.bundle.json")
                view = project(bundle)
                self.assertEqual(view["programHash"], bundle["source_hashes"]["process.py"])
                self.assertEqual(digest(view["st"].encode()), view["stHash"])
                self.assertIn("PROGRAM ACMain", view["st"])
                self.assertIn("END_PROGRAM", view["st"])
                self.assertEqual({s["source"] for s in view["states"]}, set(view["source"]))
                self.assertTrue(any(p["kind"] == "PROGRAM" for p in view["structure"]))
                for row in view["states"]:
                    self.assertGreater(row["stLines"][0], 0)
                    self.assertGreaterEqual(row["stLines"][1], row["stLines"][0])
                    if row["command"]:
                        self.assertEqual(
                            view["commands"][row["command"]]["behavior"],
                            view["source"][row["source"]]["behavior"],
                        )
                if sid == "S08":
                    self.assertEqual(len(view["states"]), 25)
                    self.assertIn("S08-O", view["origin"])
                    for step, number, states, angle in [
                        ("index_to_robot", 13, [4, 10, 16, 22], 180),
                        ("index_to_operator", 17, [6, 12, 18, 24], 0),
                    ]:
                        self.assertEqual(view["source"][step]["source"]["line"], number)
                        self.assertEqual([s["state"] for s in view["states"] if s["source"] == step], states)
                        for key in states:
                            row = view["states"][key - 1]
                            self.assertEqual(
                                view["commands"][row["command"]]["arguments"]["angleTag"]["value"], angle
                            )
                    bundle["source_hashes"]["process.py"] = "0" * 64
                    newer = project(bundle)
                    self.assertNotEqual(newer["origin"], view["origin"])
                    self.assertNotEqual(newer["stHash"], view["stHash"])
