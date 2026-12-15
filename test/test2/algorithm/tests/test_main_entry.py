"""用本地模拟回答测试统一入口，覆盖分阶段调用与整链调用的一致性及上游失败阻塞。"""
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
from paired_experiment import fingerprint, sha
from stage1.prepare_scene import read_json


class MainEntryTests(unittest.TestCase):
    def test_stage_handoff_and_single_variant_use_the_same_requests(self):
        """分两次运行 S12 确定性输入，核对两阶段消息指纹、输出 JSON 和源码快照。"""
        # 最小供料段用于核对模型消息和点位展开。测试不依赖本地是否保留旧实验结果。
        route = {"routes": [{"id": "supply", "subject": "供料", "devices": ["F1", "C1"], "after": []}]}
        intent = {"segments": [{"route": "supply", "uses": [
            {"purpose": "供料与取件", "refs": ["F1.out", "C1.pick"]}], "unresolved": []}]}
        responses = [json.dumps(x, ensure_ascii=False) for x in (route, intent)]
        seen = []

        def recorded_response(endpoint, payload, timeout, *, capture):
            seen.append(fingerprint(payload["messages"]))
            content = responses[len(seen) - 1]
            capture.update(content=content, request_id="offline-test")
            return json.loads(content)

        with TemporaryDirectory() as tmp, patch.dict(os.environ, VLM_MODEL="offline", VLM_ENDPOINT="https://offline.invalid"), \
                patch("paired_experiment.SCENES", ("S12",)), \
                patch("paired_experiment.send_request", side_effect=recorded_response):
            args = ["--historical", "--scenes", "S12", "--variants", "deterministic"]
            out = Path(tmp) / "split"
            source = Path(tmp) / "joint" / "S12/deterministic"
            main(["both", *args, "--out", str(source.parent.parent)])
            self.assertEqual(read_json(source/"stage1/S12-route.json"), route)
            self.assertEqual([p["id"] for p in read_json(source/"stage2/result.json")["points"]],
                             ["F1.out", "C1.pick"])
            expected = [read_json(source / stage / "request.json")["messages_sha256"]
                        for stage in ("stage1", "stage2")]
            self.assertEqual(seen, expected)
            seen.clear()
            main(["stage1", *args, "--out", str(out)])
            self.assertFalse((out / "S12/deterministic/stage2").exists())
            main(["stage2", *args, "--out", str(out)])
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
            main(["both", "--method", "transport-chains", "--scenes", "S12", "--variants", "vague", "--out", tmp])
            folder = Path(tmp) / "S12/vague"
            self.assertEqual(client.call_count, 1)
            self.assertEqual((folder / "stage1/attempt-1/response.txt").read_text(), "[]")
            self.assertEqual(read_json(folder / "stage1/status.json")["status"], "failed")
            self.assertEqual(read_json(folder / "stage2/status.json")["status"], "blocked_by_stage1")
            self.assertFalse((folder / "stage2/request.json").exists())
