"""检查 S01 发布的输送线接缝如何从设备物理接口解析到第一阶段多模态请求。"""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from stage1.prepare_scene import SOURCE, collect_scene
from stage1.planner import DATASET, make_request
from entity_labels import dataset_labels


class SceneConnectionTests(unittest.TestCase):
    def test_s01_conveyor_joint_reaches_the_multimodal_request(self):
        """核对接缝两端的实例、物理角色和登记位置，并确认请求包含两张观测图。"""
        prepared, *_ = collect_scene(SOURCE)
        _, request = make_request(DATASET, "根据现场规划一条路线", "offline")
        content = request["messages"][1]["content"]
        observed = json.loads(content[0]["text"])
        labels = dataset_labels(DATASET)
        self.assertEqual(observed["connections"], labels.scene(prepared)["connections"])
        joint = next(c for c in observed["connections"] if c["id"] == labels.connections["C1-C2"])
        self.assertCountEqual(
            [(joint[side]["instanceId"], joint[side]["interfaceId"],
              joint[side]["role"], joint[side]["locations"]) for side in ("a", "b")],
            [(labels.ref("C1"), "end_positive_x", "conveyor_end", [labels.ref("C1.exit")]),
             (labels.ref("C2"), "end_negative_x", "conveyor_end", [labels.ref("C2.entry")])],
        )
        self.assertNotIn("drive_groups",observed)
        self.assertEqual(sum(part["type"] == "image_url" for part in content), 2)
