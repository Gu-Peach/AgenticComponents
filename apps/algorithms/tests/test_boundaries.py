"""Exercise the same files consumed by the job worker, without network access."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from algorithms.contracts import PUBLIC, Issue, digest, read, save
from algorithms.harness.runner import run
from algorithms.scene.assembly import assemble, builtin_snapshot
from algorithms.scene.observe import load_observation
from algorithms.planning.order import parse, ORDERS
from algorithms.planning.points import problem
from algorithms.planning.routes import build_graph, plan_routes
from algorithms.tests.fixtures import workcell


class Boundaries(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_stale_frozen_artifacts_never_call_the_generator(self):
        snapshot = workcell()
        order = "输送这件工件至带尾，抓起放回中心"
        original = self.root / "original"
        plan = run(original, snapshot, order)
        self.assertEqual(plan["status"], "planned")
        with patch("algorithms.generation.generate") as generate:
            for i, name in enumerate(
                [
                    "observation/id-map.json",
                    "observation/oblique.png",
                    "stage1/steps.json",
                    "proposal.json",
                    "trajectory.json",
                ]
            ):
                with self.subTest(missing=name):
                    file = original / name
                    hold = file.with_suffix(".held")
                    file.rename(hold)
                    try:
                        res = run(self.root / f"missing-{i}", snapshot, order, "generate", resume=original)
                    finally:
                        hold.rename(file)
                    self.assertEqual(res["error"]["code"], "MISSING_ARTIFACT")
                    self.assertIn(name, res["error"]["message"])
                    self.assertFalse(res["modelCalls"])
            for i, name in enumerate(
                [
                    "stage1/steps.json",
                    "stage1/execution.json",
                    "stage1/status.json",
                    "sag.json",
                    "proposal.json",
                ]
            ):
                with self.subTest(stale=name):
                    path = original / name
                    doc = read(path)
                    save(path, {**doc, "corrupted": True})
                    try:
                        res = run(self.root / f"tampered-{i}", snapshot, order, "generate", resume=original)
                    finally:
                        save(path, doc)
                    self.assertEqual(res["error"]["code"], "STALE")
            generate.assert_not_called()

    def test_order_mapping_and_disconnected_main_line(self):
        snapshot = builtin_snapshot("S01")
        order = ORDERS["S01"]
        output = self.root / "scene"
        res = run(output, snapshot, order)
        self.assertEqual(res["status"], "planned")
        scene = assemble(snapshot, self.root)
        observation, ids = load_observation(scene, output / "observation")
        graph = build_graph(scene, observation, ids)
        labels = ids["entities"]
        task = parse(
            scene,
            {
                "namespace": "observation",
                "map_sha256": digest(ids),
                "scene_id": scene.sid,
                "task_id": "namespace-check",
                "instruction": f"处理3盘，A类送到{labels['C4']}.exit，B类送到{labels['C3']}.exit，空盘从{labels['C2']}.exit退出",
                "requirements": {
                    "pallet_count": 3,
                    "delivery_targets": {"A": labels["C4"] + ".exit", "B": labels["C3"] + ".exit"},
                },
            },
            ids,
        )
        self.assertEqual(task["destinations"], {"A": "C4.exit", "B": "C3.exit"})
        self.assertEqual(task["empty"], "C2.exit")
        first = plan_routes(scene, task, graph)
        plan, execution, status = first.freeze()
        self.assertEqual(problem(scene, graph, plan, execution, status, ids)["schema"], "process-geometry/1")
        with self.assertRaises(Issue) as stale:
            problem(scene, graph, plan, execution, status, {**ids, "inverse": {}})
        self.assertEqual(stale.exception.code, "STALE")
        scene.manifest["connections"] = []
        with self.assertRaises(Issue) as seam:
            plan_routes(scene, task, graph)
        self.assertEqual(seam.exception.code, "BROKEN_SEAM")

    def test_workcells_compile_from_their_registered_assets(self):
        index = read(PUBLIC / "workcells" / "index.json")
        self.assertEqual({row["id"] for row in index["entries"]}, {"W01", "W02", "W03", "W04", "W05"})
        for entry in index["entries"]:
            name = entry["id"]
            with self.subTest(scene=name):
                config = read(PUBLIC / "workcells" / (name + ".json"))
                result = run(self.root / name, config["snapshot"], config["order"], "plan-and-run")
                self.assertEqual(result["status"], "ready", result.get("error"))
                self.assertEqual(result["program"]["hash"], result["compiled"]["hash"])
                self.assertEqual(result["points"]["candidate_sha256"], result["compiled"]["pointsHash"])
                self.assertEqual(
                    result["compiled"]["goalHash"], digest(read(self.root / name / "task-spec.json"))
                )
                self.assertEqual(result["modelCalls"], [])

    def test_coordinate_system_is_not_silently_relabelled(self):
        snapshot = workcell()
        snapshot["coordinate_system"] = {**snapshot["coordinate_system"], "length_unit": "mm"}
        result = run(self.root / "units", snapshot, "输送这件工件并抓放")
        self.assertEqual(result["error"]["code"], "COORDINATES")
        self.assertFalse(result["modelCalls"])
