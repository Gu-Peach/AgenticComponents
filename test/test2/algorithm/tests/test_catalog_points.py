"""校验跨场景几何变换：双端交接保持抓点间距、移动停位带动整组槽位、切割轮廓闭合且引用可解析。"""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from stage2.catalog_points import geometry_catalog, resolve
from stage1.prepare_scene import read_json
from project_paths import DATASET, SOURCE
from entity_labels import dataset_labels


def catalog(scene_id):
    scene = read_json(DATASET.parent / scene_id / "scene.json")
    return geometry_catalog(scene, SOURCE.parent / scene_id)


class CatalogPointTests(unittest.TestCase):
    def test_midpoint_and_separation_of_two_oriented_grasps(self):
        """检查变换后的两抓点仍以指定交接位置为中点，并保持原间距。"""
        p, _, _ = catalog("S03")
        ref = dataset_labels(DATASET.parent/"S03").ref
        a, b = (np.array(p[ref(f"Bottle/grasping/{k}@R1.handoff")]["position_m"]) for k in ("head", "tail"))
        np.testing.assert_allclose((a+b)/2, p[ref("R1.handoff")]["position_m"])
        np.testing.assert_allclose(np.linalg.norm(a-b), np.linalg.norm(
            np.subtract(p[ref("Bottle/grasping/head")]["position_m"], p[ref("Bottle/grasping/tail")]["position_m"])))

    def test_stop_changes_world_slots_without_moving_local_slots(self):
        """验证同一模板在不同工位的世界系槽位平移量等于停位差。"""
        points, groups, _ = catalog("S02")
        ref = dataset_labels(DATASET.parent/"S02").ref
        for key in ("Pallet:lower", "Pallet:lower@C5.station1", "Pallet:lower@C5.station3"):
            self.assertEqual(len(groups[ref(key)]), 12)
        delta = np.subtract(points[ref("C5.station3")]["position_m"], points[ref("C5.station1")]["position_m"])
        for first, last in zip(groups[ref("Pallet:lower@C5.station1")], groups[ref("Pallet:lower@C5.station3")]):
            np.testing.assert_allclose(np.subtract(points[last]["position_m"], points[first]["position_m"]), delta)
            self.assertEqual(points[points[first]["source"]]["frame"], "carrier_local_m")

    def test_closed_contours_keep_last_waypoint_and_reject_unknown_refs(self):
        """验证轮廓点复用首角完成闭合，同时检查未知点引用会触发校验错误。"""
        points, groups, _ = catalog("S17")
        plan = {"routes": [{"id": "cut"}]}
        use = {"refs": list(groups), "purpose": "切割三种轮廓"}
        intent = {"segments": [{"route": "cut", "uses": [use], "unresolved": []}]}
        selected, bindings = resolve(plan, points, groups, intent)
        self.assertEqual(len(selected), 12)
        sequence = bindings[0]["uses"][0]["point_ids"]
        self.assertEqual(len(sequence), 15)
        for i in (0, 5, 10):
            self.assertEqual(sequence[i], sequence[i + 4])
        use["refs"] = ["invented.point"]
        with self.assertRaisesRegex(ValueError, "Unknown point"):
            resolve(plan, points, groups, intent)
