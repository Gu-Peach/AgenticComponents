"""Offline scoring and causal integrity checks."""

from __future__ import annotations

import json
import unittest

from twin.a0 import fixture
from twin.metrics import call_summary, first_answer
from twin.skills import schema


def attempt(decision, turn, try_no, http, passed):
    return dict(
        run="test",
        decision=decision,
        stage="choose",
        turn=turn,
        attempt=try_no,
        http=http,
        verdict="pass" if passed else "reject",
        input_tokens=50 if http == 200 else None,
        output_tokens=10 if http == 200 else None,
        status="ok" if http == 200 else "HTTP_429",
    )


class Scoring(unittest.TestCase):
    def test_http_and_correction_do_not_inflate_decisions(self):
        rows = [
            attempt("a", 1, 1, 429, False),
            attempt("a", 1, 2, 200, True),
            attempt("b", 1, 1, 200, False),
            attempt("b", 2, 1, 200, True),
            attempt("c", 1, 1, 200, True),
        ]
        scored = call_summary(rows)
        self.assertEqual(scored["decisions"], 3)
        self.assertEqual(scored["first_http"]["correct"], 1)
        self.assertEqual(scored["first"]["correct"], 2)
        self.assertEqual(scored["final"]["correct"], 3)
        self.assertEqual(scored["requests"], 5)
        self.assertEqual(scored["correction_calls"], 1)
        self.assertEqual(scored["transport_retries"], 1)
        self.assertEqual(scored["input_tokens"], 200)

    def test_unfulfilled_turn_counts_as_failure(self):
        r = call_summary([attempt("a", 1, 1, 429, False)])
        self.assertEqual(r["first"]["correct"], 0)
        self.assertEqual(r["final"]["percent"], 0.0)
        self.assertIsNone(call_summary([])["first"]["percent"])

    def test_role_scoring_excludes_throttled_attempt(self):
        blocked = attempt("A", 1, 1, 429, False) | {"stage": "allocate"}
        answer = attempt("A", 1, 2, 200, True) | {"stage": "allocate"}
        self.assertIs(first_answer([blocked, answer], "allocate"), answer)
        self.assertIsNone(first_answer([blocked], "allocate"))

    def test_hidden_versions(self):
        for full in (True, False):
            f = fixture(full, "new-run")
            self.assertNotIn("exceptions.md", json.dumps(f))
            self.assertNotIn("gate_ms", json.dumps(f))
            for k in ("observation", "memory", "task"):
                self.assertEqual(f[k]["runId"], "new-run")
        self.assertEqual(
            fixture(False, "r")["observation"]["observedAtMs"]
            - fixture(False, "r")["memory"]["details"]["lastProgressMs"],
            2000,
        )

    def test_decisions_exclude_mixed_fields(self):
        rule = schema("protocols/decision.schema.json")
        wait = {"action": "WAIT", "reason": "无授权", "wakeOn": ["接单"], "evidenceRefs": ["o"]}
        self.assertTrue(rule.is_valid(wait))
        self.assertFalse(rule.is_valid(wait | {"candidateId": "C1"}))
        self.assertFalse(rule.is_valid(wait | {"action": "NOTIFY"}))
        self.assertFalse(rule.is_valid(wait | {"action": "PROPOSE C1"}))
        self.assertFalse(rule.is_valid(wait | {"evidenceRefs": []}))
