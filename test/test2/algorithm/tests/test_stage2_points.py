"""验证 S01 共享停位求解：订单约束、整盘逐槽可达性，以及停位或机械臂基座移动后的几何响应。"""
import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from stage1.prepare_scene import SOURCE, read_json
from project_paths import S01_ROUTE
from dataset_versions import historical_dataset
from stage2.rules.motion.arm_workspace import SampledArm
from stage2.rules.motion.shared_pallet_stop import SortingCell
from stage2.intent import check_intent


class SortingPointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.route = read_json(S01_ROUTE)
        original = historical_dataset("S01")
        cls.task = read_json(original/"tasks.json")[0]
        cls.scene = read_json(original/"scene.json")
        loaded, gray, brown, empty = cls.route["routes"]
        cls.intent = {
            "inbound": {"route":loaded["id"], "origin":"F1.work", "entry":"C1.entry",
                        "pass":["C1.exit","C2.entry"], "stop_on":"C2", "mode":"search"},
            "branches":[{"route":r["id"],"category":c,"robot":r["devices"][0],
                         "place":r["devices"][1]+".entry","deliver":r["destination"]}
                        for c,r in (("A",gray),("B",brown))],
            "empty":{"route":empty["id"],"deliver":"C2.exit"}}
        cls.cell = SortingCell(SOURCE, cls.intent, cls.task)

    def test_intent_cannot_override_hidden_reference_or_granted_route(self):
        """检查点位需求必须遵守原路线的设备分工和参考停位的可见性。"""
        check_intent(self.intent, self.scene, self.task, self.route)
        for field, value in (("mode","reuse"), ("pass",["C2.exit","C1.entry"])):
            bad = copy.deepcopy(self.intent)
            bad["inbound"][field] = value
            with self.assertRaises(ValueError):
                check_intent(bad, self.scene, self.task, self.route)
        bad = copy.deepcopy(self.intent)
        bad["branches"][0]["robot"] = "R2"
        with self.assertRaises(ValueError):
            check_intent(bad, self.scene, self.task, self.route)

    def test_shared_stop_moves_all_picks_and_keeps_outfeeds_fixed(self):
        """移动托盘停位，验证十二个抓点随盘移动，而接收带和登记位置保持原坐标。"""
        first = self.cell.process_points(.8)
        second = {p["id"]:p for p in self.cell.process_points(.9)}
        self.assertEqual(len(first),len(second))
        picks = [p for p in first if p["id"].endswith(".pick_tcp")]
        self.assertEqual(len(picks), 12)
        for p in picks:
            new = second[p["id"]]["position_m"]
            np.testing.assert_allclose(np.subtract(new,p["position_m"]),.1*self.cell.flow)
        for p in first:
            if p["id"].endswith(".place_center") or p["role"]=="named":
                np.testing.assert_allclose(second[p["id"]]["position_m"],p["position_m"])

    def test_one_failed_slot_blocks_the_entire_candidate(self):
        """构造一个不可达槽位，验证整盘候选都会因此被淘汰。"""
        with patch.object(self.cell,"test_stop",return_value={"slot12":{"pick_tcp":{"passed":False}}}):
            ranked, _, _, trace = self.cell.search()
        self.assertFalse(ranked)
        self.assertTrue(all(row["failed"]=={"slot12":["pick_tcp"]} for row in trace))

    def test_changed_robot_base_changes_the_feasible_stop(self):
        """移动一台机械臂的基座后重新求解，检查可行停位是否随下游可取范围改变。"""
        robot = copy.deepcopy(self.cell.devices["R1"])
        robot["geometry"]["world_position"][0] -= 2.4
        with patch.dict(self.cell.arms, {"R1": SampledArm(robot)}):
            ranked, _, _, trace = self.cell.search()
        middle = min(trace, key=lambda row: abs(row["s_m"] - np.mean(self.cell.domain)))
        self.assertIn("slot7", middle["failed"])
        self.assertTrue(ranked)
        self.assertGreater(ranked[0], middle["s_m"] + .1)
