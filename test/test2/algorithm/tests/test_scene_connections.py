"""检查 S01 发布的输送线接缝如何从设备物理接口解析到第一阶段多模态请求。"""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from stage1.prepare_scene import SOURCE, collect_scene
from stage1.planner import DATASET, make_request


class SceneConnectionTests(unittest.TestCase):
    def test_s01_conveyor_joint_reaches_the_multimodal_request(self):
        """核对接缝两端的实例、物理角色和登记位置，并确认请求包含两张观测图。"""
        prepared, *_ = collect_scene(SOURCE)
        _, request = make_request(DATASET, "S01-sort-001", "offline")
        content = request["messages"][1]["content"]
        observed = json.loads(content[0]["text"])["scene"]
        self.assertEqual(observed["connections"], prepared["connections"])
        joint = next(c for c in observed["connections"] if c["id"] == "C1-C2")
        self.assertCountEqual(
            [(joint[side]["instanceId"], joint[side]["interfaceId"],
              joint[side]["role"], joint[side]["locations"]) for side in ("a", "b")],
            [("C1", "end_positive_x", "conveyor_end", ["C1.exit"]),
             ("C2", "end_negative_x", "conveyor_end", ["C2.entry"])],
        )
        self.assertEqual(observed["drive_groups"]["mainline"]["mode"], "coupled_motion")
        self.assertEqual(sum(part["type"] == "image_url" for part in content), 2)
