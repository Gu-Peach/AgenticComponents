"""验证阶段一的输入边界和路线结构，包括候选停位隔离、合法设备 ID 以及分流与汇合依赖。"""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from stage1.planner import DATASET, make_request, validate, read_json
from entity_labels import dataset_labels


class DeviceRouteTests(unittest.TestCase):
    def test_route_request_is_independent_of_candidate_stops(self):
        """修改场景中的候选停位与设备位置目录，检查第一阶段请求仍与原请求一致。"""
        instruction = "将两类来料分别送到收料处"
        scene, original = make_request(DATASET, instruction, "offline")
        scene["sorting_station"] = {"id": "sorting", "position_m": [1, 2, 3], "status": "candidate"}
        scene["instances"]["C2"]["locations"].append("C2.proposed_stop")
        scene["instances"]["R1"]["access"] = {"inbound":"隐藏分配"}
        scene["views"][0]["visible"][0]["anchor_px"] = [0,0]
        scene["requirements"] = {"all":["秘密参考路线"]}
        with patch("stage1.planner.read_json", return_value=scene) as load:
            _, updated = make_request(DATASET, instruction, "offline")
            self.assertEqual(load.call_args.args,(DATASET/"scene.json",))
        self.assertEqual(original, updated)

    def test_shared_transport_and_branches_use_only_devices(self):
        """用共用来料和双分支样例检验合法路线，并拒绝载荷冒充设备、未知前序等错误。"""
        scene, request = make_request(DATASET, "请处理来料", "offline")
        observed = json.loads(request["messages"][1]["content"][0]["text"])
        self.assertEqual(set(observed),{"instruction","entities","skills","carriers","connections"})
        self.assertTrue(observed["skills"])
        for skill in observed["skills"].values():
            self.assertIn("capabilities", skill)
            self.assertNotIn("behaviors", skill)
        routes = [
            {"id": "feed", "subject": "满盘", "devices": ["F1", "C1", "C2"], "after": []},
            {"id": "a", "subject": "灰件", "devices": ["R1", "C4"], "after": ["feed"]},
            {"id": "b", "subject": "棕件", "devices": ["R2", "C3"], "after": ["feed"]},
            {"id": "exit", "subject": "空盘", "devices": ["C2"], "after": ["a", "b"]},
        ]
        labels = dataset_labels(DATASET, scene)
        routes = labels.routes({"routes": routes})["routes"]
        validate({"routes": routes}, scene)
        for change in ({"behavior": "transport_to_position"}, {"devices": [labels.ref("Pallet")]},
                       {"devices": ["unknown"]}, {"after": ["exit"]}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate({"routes": [dict(routes[0], **change), *routes[1:]]}, scene)
