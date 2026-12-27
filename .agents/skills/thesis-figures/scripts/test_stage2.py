"""运行 python -B -X utf8 .agents/skills/thesis-figures/scripts/test_stage2.py。"""

import unittest
from pathlib import Path

from stage2_data import METHODS, SCOPES, first_pass, read_archive, verify_rows


class AggregationTests(unittest.TestCase):
    def setUp(self):
        # A 两个配置，B 一个配置。A1 的两次试验先在配置内部平均。
        self.runs = [
            dict(method=m, scene=s, layout=l, accepted=a, admissible=True)
            for m in METHODS
            for s, l, a in (("A", "original", True), ("A", "original", False),
                            ("A", "variant", True), ("B", "original", False))
        ]
        self.summary = [
            dict(method=m, scope=k, scenes=2, cells=2 if k == "original" else 3,
                 runs=3 if k == "original" else 4, success=1 if k == "original" else 2,
                 accepted=0.25 if k == "original" else 0.5,
                 scene_accepted=0.25 if k == "original" else 0.375)
            for k in SCOPES for m in METHODS
        ]

    def test_equal_weight(self):
        rows = first_pass(self.runs, self.summary)
        self.assertEqual(rows["known"]["B2"]["scene_accepted"], 0.375)
        self.assertEqual(rows["all"]["Ours"]["accepted"], 0.5)
        self.assertEqual(rows["original"]["B0"]["accepted"], 0.25)

    def test_reject_inconsistent_or_missing_summary(self):
        for summaries in (self.summary[:-1], self.summary * 2, [dict(d, accepted=float("nan")) for d in self.summary]):
            with self.assertRaises(ValueError):
                first_pass(self.runs, summaries)

    def test_reject_duplicate_seed(self):
        jobs = [dict(scene="A", layout="original", method="B2", seed=i, path=str(i)) for i in (1, 2)]
        protocol = {"jobs": jobs, "plan": {"expected_counts": {"main_runs_with_seeds": 2}}}
        with self.assertRaisesRegex(ValueError, "重复"):
            verify_rows([jobs[0], jobs[0]], protocol)

    def test_archive_when_available(self):
        root = Path(__file__).resolve().parents[4]
        folder = root / "test/test2/algorithm/results/stage2-geometry-v3"
        if not folder.exists():
            self.skipTest("本地未保存第二阶段 v3 实验结果")
        report = read_archive(folder)
        self.assertEqual(report["runs"], 624)
        self.assertEqual(report["search"]["B2"]["运行次数"], 170)
        self.assertEqual(report["first_pass"]["original"]["Ours"]["success"], 17)


if __name__ == "__main__":
    unittest.main()
