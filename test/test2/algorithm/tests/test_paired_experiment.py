"""核对 18 个场景的双输入构造，以及首次无效回答的留存方式，防止向模糊组泄露设备分配。"""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from paired_experiment import DATASET, SCENES, compact_request, model_call
from artifact_io import fingerprint
from stage1.legacy import make_request, read_json


class PairedExperimentTests(unittest.TestCase):
    def test_every_pair_preserves_original_request_and_keeps_answers_out_of_goal_only_order(self):
        """按当前订单和观测验证默认请求、显式原始组和模糊组，不读取实验输出。"""
        for sid in SCENES:
            with self.subTest(scene=sid):
                ds = DATASET.parent / sid
                task, = read_json(ds/"tasks.json")
                raw = read_json(ds/"scene.json")
                _, original = make_request(ds, task["task_id"], "offline")
                _, explicit = make_request(ds, task["task_id"], "offline", variant="deterministic")
                compact = compact_request(explicit, ds, ds, image_scheme="snapshot")
                self.assertEqual(fingerprint(original["messages"]), compact["messages_sha256"])
                content = compact["messages"][1]["content"]
                original_input = json.loads(content[0]["text"])
                self.assertEqual(original_input["task"], task)
                for key in ("scene_id", "slots", "environment", "connections", "drive_groups", "views"):
                    self.assertEqual(original_input["scene"][key], raw[key])
                self.assertEqual([p["sha256"] for p in content if p["type"]=="image_file"],
                                 [v["sha256"] for v in raw["views"]])
                order, = read_json(ds/"tasks.vague.json")
                scene, vague = make_request(ds, order["task_id"], "offline", variant="vague")
                observed = json.loads(vague["messages"][1]["content"][0]["text"])
                self.assertEqual(observed["task"], order)
                self.assertEqual(original["messages"][0], vague["messages"][0])
                self.assertEqual(original["messages"][1]["content"][1:], vague["messages"][1]["content"][1:])
                self.assertLessEqual(set(order["requirements"]),
                                     {"items_per_pallet", "pallet_count", "sorting_stops_per_pallet", "deliveries_per_item"})
                self.assertFalse(any("access" in d for d in scene["instances"].values()))
                self.assertFalse(any("ramp" in e for e in scene["environment"]))
                self.assertNotRegex(order["instruction"], r"\b[A-Z]+\d+\b|\b\w+\.\w+\b")

    def test_first_invalid_model_content_is_retained(self):
        """模拟模型返回无效 JSON，检查调用次数及归档原文，防止结果被第二次回答覆盖。"""
        ds = DATASET.parent/"S12"
        order, = read_json(ds/"tasks.vague.json")
        _, payload = make_request(ds, order["task_id"], "offline", variant="vague")
        def bad(_endpoint, _payload, _timeout, capture):
            capture.update(content="invalid original", request_id="synthetic-test")
            raise ValueError("invalid JSON")
        with TemporaryDirectory() as tmp, patch("paired_experiment.send_request", side_effect=bad) as mock:
            stage = Path(tmp)/"stage1"
            with self.assertRaisesRegex(ValueError, "invalid JSON"):
                model_call(payload, "unused", ds, stage, {})
            self.assertEqual(mock.call_count, 1)
            self.assertEqual((stage/"attempt-1/response.txt").read_text(), "invalid original")
            self.assertEqual(read_json(stage/"request.json")["messages"], compact_request(payload,ds,stage)["messages"])
