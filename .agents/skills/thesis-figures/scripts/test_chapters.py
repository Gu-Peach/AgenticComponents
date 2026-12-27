"""第二、四章归档复算、异常拒绝和可复现导出。"""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import chapter2_figures as chapter2
import chapter4_figures as chapter4
from paired_tables import read_tables
from plot_export import REPOSITORY

WORKBENCH = REPOSITORY / "test/test1/results/workbench"
PROGRAMS = REPOSITORY / "test/test3/results/2026-12-16"


class ChapterTests(unittest.TestCase):
    def test_workbench_counts(self):
        stats = chapter2.evaluate(read_tables(WORKBENCH, chapter2.FILES)[0])
        self.assertEqual(stats["matrix_rows"], 456)
        self.assertEqual([r["direct"] for r in stats["findings"]], [12, 12, 15, 15, 13, 16])
        self.assertEqual([r["incorrect"] for r in stats["findings"]], [13, 13, 0, 0, 13, 0])
        self.assertEqual([(r["cases"], r["ablated"]) for r in stats["ablations"]],
                         [(12, 4), (6, 5), (6, 13)])

    def test_duplicate_input_and_wrong_aggregate(self):
        tables = read_tables(WORKBENCH, chapter2.FILES)[0]
        tables["ablations.csv"][-1]["ablated"] = "6"
        with self.assertRaisesRegex(ValueError, "ablations"):
            chapter2.evaluate(tables)
        tables["matrix.csv"][-1] = tables["matrix.csv"][0]
        with self.assertRaisesRegex(ValueError, "矩阵"):
            chapter2.evaluate(tables)

    def test_distinct_trials_programs_and_rules(self):
        stats = chapter4.evaluate(read_tables(PROGRAMS, chapter4.FILES)[0])
        g = stats["generation"]
        self.assertEqual((g["n"], g["unique"], g["configurations"], g["rules"]), (54, 21, 18, 18))
        self.assertEqual((g["old_first"], g["raw_pass"], g["passed"]), (19, 48, 54))
        r = stats["repair"]["natural"]
        self.assertEqual((r["local"], r["reflow"], r["large"]), (10, 2, 6))
        extension = stats["repair"]["extension"]
        self.assertEqual((extension["n"], extension["baseline"], extension["old_final"], extension["passed"]),
                         (145, "v1-offline", 2, 55))

    def test_reject_inconsistent_rule_or_duplicate_trial(self):
        tables = read_tables(PROGRAMS, chapter4.FILES)[0]
        rows = tables["tables/generation.csv"]
        rows[0]["rule_pass"] = "False"
        with self.assertRaisesRegex(ValueError, "规则组"):
            chapter4.evaluate(tables)
        rows[0] = rows[1]
        with self.assertRaisesRegex(ValueError, "轮次"):
            chapter4.evaluate(tables)

    def test_reject_inconsistent_repair_type(self):
        tables = read_tables(PROGRAMS, chapter4.FILES)[0]
        row = next(r for r in tables["tables/repairs.csv"] if r["kind"] == "natural")
        row["repair_type"] = "unresolved"
        with self.assertRaisesRegex(ValueError, "修改范围"):
            chapter4.evaluate(tables)

    def test_export_manifest_and_identical_render(self):
        command = [sys.executable, "-B", "-X", "utf8", chapter2.__file__, "--input", str(WORKBENCH), "--out"]
        with tempfile.TemporaryDirectory() as tmp:
            outputs = []
            for name in ("one", "two"):
                out = Path(tmp) / name
                subprocess.run([*command, str(out)], check=True, stdout=subprocess.DEVNULL)
                outputs.append({p.name: p.read_bytes() for p in out.iterdir()})
            self.assertEqual(*outputs)
            manifest = json.loads(outputs[0].pop("manifest.json"))
            self.assertEqual((manifest["schema"], manifest["kind"]), ("thesis-figures/1", "data"))
            self.assertEqual(len(outputs[0]), 6)
            for file, data in outputs[0].items():
                self.assertIn(b"AgenticComponents:thesis-figures/1:data", data)
                self.assertEqual(manifest["sha256"][file], hashlib.sha256(data).hexdigest())
            self.assertEqual(len(manifest["inputs"]), 3)
            for path, digest in (manifest["inputs"] | manifest["sources"]).items():
                self.assertFalse(Path(path).is_absolute())
                self.assertEqual(hashlib.sha256((REPOSITORY / path).read_bytes()).hexdigest(), digest)


if __name__ == "__main__":
    unittest.main()
