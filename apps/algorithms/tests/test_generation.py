import unittest, tempfile
from pathlib import Path
from algorithms.harness.runner import run
from algorithms.tests.fixtures import workcell
from algorithms.scene.assembly import builtin_snapshot, assemble
from algorithms.planning.order import ORDERS
from algorithms.generation import load_compiler, compile_program
from algorithms.contracts import digest, read, save


class GeneratedPrograms(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_verified_cell(self):
        snapshot = workcell()
        proposal = run(self.root / "plan", snapshot, "输送并抓取这件缸体放回原带中心")
        self.assertEqual(proposal["status"], "planned")
        task = self.root / "execute"
        record = run(task, snapshot, "输送并抓取这件缸体放回原带中心", "generate", resume=self.root / "plan")
        self.assertEqual(record["status"], "ready", record.get("error"))
        self.assertEqual(proposal["points"], record["points"])
        self.assertEqual(read(task / "program-view.json")["programHash"], record["program"]["hash"])
        self.assertEqual(record["compiled"]["treeHash"], digest((task / "tree.json").read_bytes()))
        original = record["program"]
        scene = assemble(snapshot, self.root)
        for bad in [
            original["source"].replace("arm, 'pick_and_place'", "imposter, 'pick_and_place'"),
            original["source"].replace("pick_and_place", "release_unsafe"),
            original["source"].replace("subject_id(material)", "quantity(3, 'mm')"),
            original["source"].replace("receiver.center", "belt.exit"),
            original["source"] + "\nprint('not declarative')",
        ]:
            with self.subTest(change=bad[-85:]):
                self.assertNotEqual(bad, original["source"])
                save(task / "process.py", bad.encode())
                with self.assertRaises(ValueError):
                    ir = load_compiler().SceneParser(bad).compile()
                    draft = {**original, "source": bad, "hash": digest(bad.encode()), "body": ir["body"]}
                    compile_program(scene, draft, record["points"], task)

    def test_generated_orders_are_independent(self):
        source = builtin_snapshot("S08")
        first = run(self.root / "one", source, "焊接1件工件", "plan-and-run")
        second = run(self.root / "four", source, ORDERS["S08"], "plan-and-run")
        for name, n, result in (("one", 1, first), ("four", 4, second)):
            self.assertEqual(result["status"], "ready", result.get("error"))
            self.assertEqual(read(self.root / name / "task-spec.json")["expected"]["material_count"], n)
            self.assertEqual(len(read(self.root / name / "program-view.json")["states"]), 1 + 6 * n)
            self.assertEqual(
                read(self.root / name / "scene.bundle.json")["source_hashes"]["process.py"],
                result["program"]["hash"],
            )
        self.assertNotEqual(first["program"]["hash"], second["program"]["hash"])
        self.assertNotEqual(first["compiled"]["goalHash"], second["compiled"]["goalHash"])
