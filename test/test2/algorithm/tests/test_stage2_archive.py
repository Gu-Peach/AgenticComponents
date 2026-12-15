"""第二阶段报告一致性核验。没有本地大体积归档时只跳过依赖结果的测试。"""

from collections import Counter
import csv
from html.parser import HTMLParser
import json
from pathlib import Path
import sys
import unittest
from urllib.parse import urlsplit, unquote

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from stage2.benchmark import DEFAULT
from stage2.problem import file_sha
from stage2.statistics_report import summary


def load(file):
    return json.loads(file.read_text(encoding="utf-8"))


class Tags(HTMLParser):
    """汇集普通 HTML 锚点和 SVG 图层标识，检查本地导航和离线资源。"""

    def __init__(self):
        super().__init__()
        self.targets = []
        self.ids = []

    def handle_starttag(self, tag, attrs):
        for k, v in attrs:
            if not v:
                continue
            if k == "id":
                self.ids.append(v)
            elif k in ("href", "src"):
                self.targets.append(v)


@unittest.skipUnless((DEFAULT / "report.json").exists(), "需要本轮完整的 Stage 2 本地实验归档")
class ArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load(DEFAULT / "protocol.json")
        cls.runs = load(DEFAULT / "runs.json")
        cls.report = load(DEFAULT / "report.json")
        cls.scenes = cls.registry["plan"]["stage1"]["scenes"]

    def test_scenes_configs_and_seeds(self):
        self.assertEqual(len(self.scenes), 18)
        self.assertEqual(self.report["configurations"], 48)
        self.assertEqual(self.report["method_cells"], 192)
        self.assertEqual(len(self.runs), 624)
        self.assertEqual(sum(r["layout"] == "original" for r in self.runs), 18 * 13)
        self.assertEqual(len({x["path"] for x in self.runs}), 624)
        self.assertEqual(len({(x["scene"], x["layout"]) for x in self.runs}), 48)
        by = Counter((r["scene"], r["layout"], r["method"]) for r in self.runs)
        self.assertEqual(len(by), 192)
        for (_, _, method), count in by.items():
            self.assertEqual(count, 10 if method == "B2" else 1)
        self.assertEqual(
            {r["seed"] for r in self.runs if r["method"] == "B2"}, set(self.registry["plan"]["random_seeds"])
        )

    def test_summary_denominators(self):
        calculated = summary(self.runs)
        for row in calculated:
            original = self.report["summary"][row["scope"]][row["method"]]
            self.assertEqual(original, row)
        self.assertEqual(self.report["operations"], 711)
        self.assertEqual(self.report["operations"], load(DEFAULT / "requirements.json")["transition_count"])
        for x in self.runs:
            if x["accepted"]:
                self.assertEqual(x["level"], "E2")
                self.assertTrue(x["geometry"] and x["goal"])
                self.assertFalse(x["diagnostic"])
            if x["scope"] == "navigation":
                self.assertFalse(x["admissible"])

    def test_freeze_and_single_submission(self):
        for row in self.runs:
            src = DEFAULT / row["path"]
            report = load(src / "replay.json")
            self.assertEqual(report["request_sha256"], file_sha(src / "request.json"))
            self.assertEqual(report["candidate_sha256"], row["candidate_sha256"])
            self.assertEqual(report["goal_sha256"], self.registry["inputs"][row["scene"]]["task-spec.json"])
            self.assertEqual(
                report["bundle_sha256"], self.registry["inputs"][row["scene"]][".generated/scene.bundle.json"]
            )
        if (DEFAULT / "evidence-reuse.json").is_file():
            records = load(DEFAULT / "evidence-reuse.json")
            self.assertFalse(set(records["identical"]) & set(records["changed"]))
            self.assertTrue(
                {r["path"] for r in self.runs}.issubset(set(records["identical"] + records["changed"]))
            )

    def test_both_projections_and_coordinates(self):
        for sid in self.scenes:
            folder = DEFAULT / sid
            labels = load(folder / "views/anchors.json")
            raw = load(folder / "original/Ours/points.json")
            lookup = {p["id"]: p["position_m"] for p in raw["points"]}
            self.assertTrue(len(labels["points"]) >= 1)
            for i, m in enumerate(labels["points"], 1):
                self.assertEqual(m["number"], i)
                self.assertEqual(lookup[m["id"]], m["position_m"])
            for meta in labels["images"]:
                image = DEFAULT / ("figures" if meta["view"] == "top" else "oblique") / (sid + ".png")
                with Image.open(image) as pic:
                    self.assertEqual(pic.size, tuple(meta["size"]))
                    self.assertGreaterEqual(pic.width, 1600)
                    pic.verify()
                self.assertEqual(len(labels["points"]), len(meta["labels"]))
                for left, top in meta["labels"]:
                    self.assertTrue(0 < left < meta["size"][0] and 0 < top < meta["size"][1])

    def test_all_links_resolve_offline(self):
        catalog = {}
        paths = [DEFAULT / "index.html", DEFAULT / "figures/index.html"] + [
            DEFAULT / s / "index.html" for s in self.scenes
        ]
        for filename in paths:
            page = Tags()
            page.feed(filename.read_text(encoding="utf-8"))
            self.assertEqual(len(page.ids), len(set(page.ids)), f"重复 HTML ID {filename}")
            catalog[filename.resolve()] = page
        for filename, page in catalog.items():
            for link in page.targets:
                value = urlsplit(link)
                self.assertFalse(value.scheme or value.netloc, "需要外部连接 " + link)
                resource = (filename.parent / unquote(value.path)).resolve() if value.path else filename
                self.assertTrue(resource.is_relative_to(DEFAULT.resolve()))
                self.assertTrue(resource.is_file(), f"失效链接 {filename} 指向 {link}")
                if value.fragment:
                    self.assertIn(unquote(value.fragment), catalog[resource].ids, f"失效锚点 {link}")

    def test_csv_and_offsets(self):
        for name, expected in (
            ("runs", 624),
            ("configurations", 192),
            ("points", self.report["points"]),
            ("selection", 48),
            ("observed", self.report["same_frame_observations"]),
            ("fixed-offsets", 42),
        ):
            with (DEFAULT / "tables" / (name + ".csv")).open(encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.reader(handle))
            self.assertEqual(len(rows) - 1, expected)
            self.assertTrue(all(len(row) == len(rows[0]) for row in rows))
        probes = load(DEFAULT / "probes.json")
        self.assertEqual({p["offset_m"] for p in probes}, {-0.025, 0, 0.025})
        for record in probes:
            if not record["offset_m"]:
                continue
            path = DEFAULT / record["path"] / "probe.json"
            if path.exists():
                self.assertEqual(load(path)["source"], record["source"])


if __name__ == "__main__":
    unittest.main()
