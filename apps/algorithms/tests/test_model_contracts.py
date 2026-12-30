"""Model IDs, local frames and executable signatures reach the planning boundary."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from algorithms.contracts import Issue, PUBLIC, read
from algorithms.harness.runner import run
from algorithms.scene.assembly import assemble, catalog
from algorithms.tests.fixtures import workcell


class CatalogContracts(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.index = catalog()

    def models(self, arm="ur10-pedestal", belt="flat-belt-1500x626"):
        snapshot = workcell()
        specs = [
            "model.robot_arm." + arm,
            "model.conveyor." + belt,
            "model.workpiece.stepped-bored-lathe-part",
        ]
        centers = [[0, 0, 0], [-.27, 0, -.56], [-.42, .7, -.56]]
        for i, key in enumerate(specs):
            entry = self.index[key]
            definition = snapshot["definitions"][i]
            definition.update(
                specId=key, revision=entry["revision"],
                asset={"assetId": "sha256-" + entry["modelSha256"], "sha256": entry["modelSha256"],
                       "schemaSha256": entry["schemaSha256"]},
                spatialInterfaces=read(PUBLIC / entry["schemaUrl"].lstrip("/"))["interfaces"],
            )
            snapshot["instances"][i].update(
                specId=key, specRevision=entry["revision"], paramOverrides={},
                transform={"position": centers[i], "rotation": [0, 0, 0], "scale": [1, 1, 1]},
            )
        return snapshot

    def test_uses_the_same_models_for_planning_and_program_generation(self):
        snapshot = self.models()
        result = run(self.root / "models", snapshot, "输送这件工件至带尾，抓取放回原带中心", "plan-and-run")
        self.assertEqual(result["status"], "ready", result.get("error"))
        self.assertIn("transport_to_exit", result["program"]["source"])
        self.assertIn("pick_and_place", result["program"]["source"])
        scene = assemble(snapshot, self.root)
        np.testing.assert_allclose(scene.point("in-1.center"), [-.2705, .7, -.56])
        self.assertEqual(scene.devices["in-1"]["parameters"]["width_m"], .5)
        self.assertEqual(scene.devices["part-1"]["parameters"]["mass_kg"], 1)

    def test_rotates_both_ends_of_the_curved_segment_and_preserves_capability_limits(self):
        snapshot = self.models(belt="curved-pallet-roller-90")
        snapshot["instances"][1]["transform"]["rotation"][1] = np.pi/2
        scene = assemble(snapshot, self.root)
        entry, exit = scene.point("in-1.entry"), scene.point("in-1.exit")
        np.testing.assert_allclose(np.subtract(exit, entry), [3.000967, 0, -2.999967], atol=1e-6)
        for i, cell in enumerate([snapshot, self.models(arm="fanuc-arc-2000i-weld-gun")]):
            result = run(self.root / str(i), cell, "输送这件工件至带尾，抓取放回原带中心")
            self.assertEqual(result["error"]["code"], "CAPABILITY")
            self.assertNotIn("program", result)

    def test_rejects_an_old_or_swapped_model_even_if_the_glb_is_cached(self):
        for field in ["schemaSha256", "sha256", "spatialInterfaces"]:
            snapshot = self.models()
            definition = snapshot["definitions"][1]
            if field == "spatialInterfaces":
                definition[field] = []
            else:
                definition["asset"][field] = "0" * 64
            with self.assertRaises(Issue) as error:
                assemble(snapshot, self.root)
            self.assertEqual(error.exception.code, "STALE")
