import unittest

from algorithms.verification.autonomy_progress import classify


class ResumeProgress(unittest.TestCase):
    def test_resume_separates_pending_replays_and_never_substitutes_old_passes(self):
        rows = [
            ({"caseId": "A", "buildId": "current", "start": 4, "end": 5, "passed": True}, True),
            ({"caseId": "B", "buildId": "current", "start": 4, "end": 5, "passed": True}, False),
            ({"caseId": "C", "buildId": "current", "start": 4, "end": 5, "passed": False}, False),
            ({"caseId": "D", "buildId": "current", "start": 4, "passed": False}, False),
            ({"caseId": "E", "buildId": "other", "start": 4, "end": 5, "passed": True}, True),
            ({"caseId": "C", "buildId": "current", "start": 1, "end": 2, "passed": True}, True),
        ]
        self.assertEqual(
            classify("ABCDE", rows, "current"),
            {
                "done": ["A"],
                "audit": ["B"],
                "failed": ["C"],
                "unfinished": ["D"],
                "missing": ["E"],
            },
        )
