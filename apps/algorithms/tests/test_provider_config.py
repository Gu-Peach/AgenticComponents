"""Check server-only model settings without using credentials or making requests."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from algorithms.contracts import Issue
from algorithms.harness import agents


class ProviderConfig(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for context in (
            patch.object(agents, "APPS", self.root),
            patch.dict(os.environ, {"DASHSCOPE_API_KEY": "legacy", "LLM_MODEL": "other"}, clear=True),
        ):
            context.start()
            self.addCleanup(context.stop)

    def test_beijing_default_and_override(self):
        url = "https://cn-beijing.maas.qianwenaiapi.com/compatible-mode/v1"
        env = self.root / ".env"
        settings = f"DASHSCOPE_API_KEY=fixture\nDASHSCOPE_BASE_URL={url}/\n"
        env.write_text(settings, encoding="utf-8-sig")
        self.assertEqual(agents.config("dashscope"), (url + "/chat/completions", "qwen3.8-flash", "fixture"))
        env.write_text(settings + "DASHSCOPE_MODEL=custom-model\n", encoding="utf8")
        self.assertEqual(agents.config("dashscope")[1], "custom-model")

    def test_untrusted_hosts_and_insecure_scheme_are_rejected(self):
        self.assertIn("dashscope.aliyuncs.com", agents.config("dashscope")[0])
        for url in (
            "http://cn-beijing.maas.qianwenaiapi.com",
            "https://cn-beijing.maas.qianwenaiapi.com.example.org",
            "https://cn-beijing.maas.qianwenaiapi.com@example.org",
        ):
            with self.subTest(url=url), self.assertRaises(Issue):
                (self.root / ".env").write_text("DASHSCOPE_BASE_URL=" + url, encoding="utf8")
                agents.config("dashscope")
