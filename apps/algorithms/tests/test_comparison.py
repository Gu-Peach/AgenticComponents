"""Offline regression tests for paired grading, direct generation, and model quotas."""

import json
from pathlib import Path
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor

from algorithms.comparison.author import source_text
from algorithms.comparison.planning import grade
from algorithms.comparison.transport import CAP, read_stream, reserve
from algorithms.comparison.diagnostics import inspect_draft
from algorithms.contracts import Issue


class Comparison(unittest.TestCase):
    def test_budget_counts_failed_attempts_across_workers(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = Path(directory)

            def spend(_):
                try:
                    return reserve("llm", "W05", "dsl", 1, limit=500, ledger=ledger)
                except Issue as error:
                    self.assertEqual(error.code, "BUDGET")
                    return None

            with ThreadPoolExecutor(6) as pool:
                taken = [v for v in pool.map(spend, range(83)) if v is not None]
            self.assertEqual(sorted(taken), list(range(1, CAP + 1)))
            self.assertEqual(reserve("dashscope", "S03", "plan", 0, ledger=ledger), 1)
            with self.assertRaises(Issue):
                reserve("dashscope", "S03", "plan", 2, ledger=ledger)

    def test_blind_plans_require_both_dependencies_and_unique_coverage(self):
        truth = {
            "aliases": {"s01": "B", "s02": "C", "s03": "A"},
            "batches": 1,
            "minWaves": 2,
            "options": ["pair"],
        }
        plan = {
            "steps": [
                {"id": "s01", "after": []},
                {"id": "s02", "after": []},
                {"id": "s03", "after": ["s01", "s02"]},
            ]
        }
        answer = {"waves": [["C", "B"], ["A"]], "quantity": 1, "assignment": "pair"}
        self.assertTrue(grade(answer, plan, truth)["valid"])
        for bad in (
            {"quantity": True},
            {"assignment": None},
            {"waves": [["B", "A"], ["C"]]},
            {"waves": [["A", "B"], ["C", "B"]]},
            {"waves": [["B"], ["C"]]},
            {"waves": "ABC"},
        ):
            self.assertFalse(grade({**answer, **bad}, plan, truth)["valid"])

    def test_stream_preserves_only_returned_content_and_usage(self):
        chunks = [
            {"model": "test-model", "choices": [{"delta": {"content": "with "}}]},
            {"choices": [{"delta": {"content": "process"}, "finish_reason": "stop"}]},
            {"choices": [], "usage": {"total_tokens": 7}},
        ]
        data = [b"data: " + json.dumps(row).encode() for row in chunks]
        record = {}
        self.assertEqual(read_stream(data + [b"data: [DONE]"], record, time.monotonic()), "with process")
        self.assertEqual(record["usage"]["total_tokens"], 7)
        self.assertEqual(record["returnedModel"], "test-model")
        with self.assertRaises(Issue):
            read_stream(data[:1], {}, time.monotonic())

    def test_no_code_completion_or_implicit_semantic_edits(self):
        source = "invoke('wrong', belt, 'transport_to_exit', subject_id=1)"
        self.assertEqual(source_text("```python\n" + source + "\n```"), source)
        self.assertEqual(source_text("解释\n" + source), "解释\n" + source)
        data = {
            "contracts": {
                "belt": {"transport_to_exit": {"arguments": {"subject_id": ["integer", None, True]}}}
            }
        }
        warnings = inspect_draft(source, data, "transfer")
        self.assertTrue(any("subject_id" in item["issue"] for item in warnings))
