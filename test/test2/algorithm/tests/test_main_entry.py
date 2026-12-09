"""用归档的模型回答测试统一入口 main.py，覆盖单一输入类型的阶段衔接，以及上游失败后的下游阻塞。"""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ALGORITHM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ALGORITHM))
from main import main
from paired_experiment import OUTPUT, fingerprint, sha
from stage1.prepare_scene import read_json


class MainEntryTests(unittest.TestCase):
    def test_stage_handoff_and_single_variant_use_the_same_requests(self):
        """分两次运行 S12 确定性输入，核对两阶段消息指纹、输出 JSON 和源码快照。"""
        source = OUTPUT / "S12/deterministic"
        expected = [read_json(source / stage / "request.json")["messages_sha256"]
                    for stage in ("stage1", "stage2")]
        responses = [(source / stage / "attempt-1/response.txt").read_text(encoding="utf-8")
                     for stage in ("stage1", "stage2")]
        seen = []

        def recorded_response(endpoint, payload, timeout, *, capture):
            seen.append(fingerprint(payload["messages"]))
            content = responses[len(seen) - 1]
            capture.update(content=content, request_id="offline-test")
            return json.loads(content)

        model = read_json(source / "stage1/status.json")["model"]
        with TemporaryDirectory() as tmp, patch.dict(os.environ, VLM_MODEL=model, VLM_ENDPOINT="https://offline.invalid"), \
                patch("paired_experiment.send_request", side_effect=recorded_response):
            args = ["--historical", "--scenes", "S12", "--variants", "deterministic", "--out", tmp]
            out = Path(tmp)
            main(["stage1", *args])
            self.assertFalse((out / "S12/deterministic/stage2").exists())
            main(["stage2", *args])
            self.assertEqual(seen, expected)
            for file in ("stage1/S12-route.json", "stage2/result.json"):
                self.assertEqual(read_json(out / "S12/deterministic" / file), read_json(source / file))
            self.assertFalse((out / "S12/vague").exists())
            frozen = read_json(out / "protocol.json")["planner_sha256"]
            with ZipFile(out / "planner-source.zip") as archive:
                self.assertEqual(set(archive.namelist()), set(frozen))
                for name in ("stage1/planner.py", "stage2/planner.py", "stage2/rules/motion/warehouse_axes.py"):
                    self.assertEqual(frozen[name], sha(ALGORITHM / "src" / name))

    def test_both_preserves_rejected_route_and_blocks_stage_two(self):
        """模拟模型返回空数组，检查原文得到保留且第二阶段不会发起请求。"""
        def empty_response(endpoint, payload, timeout, *, capture):
            capture.update(content="[]", request_id="offline-test")
            return []

        with TemporaryDirectory() as tmp, patch.dict(os.environ, VLM_MODEL="offline", VLM_ENDPOINT="https://offline.invalid"), \
                patch("paired_experiment.send_request", side_effect=empty_response) as client:
            main(["both", "--scenes", "S12", "--variants", "vague", "--out", tmp])
            folder = Path(tmp) / "S12/vague"
            self.assertEqual(client.call_count, 1)
            self.assertEqual((folder / "stage1/attempt-1/response.txt").read_text(), "[]")
            self.assertEqual(read_json(folder / "stage1/status.json")["status"], "failed")
            self.assertEqual(read_json(folder / "stage2/status.json")["status"], "blocked_by_stage1")
            self.assertFalse((folder / "stage2/request.json").exists())
