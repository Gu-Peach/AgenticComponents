from pathlib import Path
import tempfile
import unittest
from algorithms.contracts import PUBLIC, Issue, read
from algorithms.planning.order import parse
from algorithms.planning.routes import plan_routes
from algorithms.scene.assembly import assemble, builtin_snapshot
from algorithms.harness.runner import run


class Targets(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_free_text_storage_agrees_with_a_structured_order(self):
        data = read(PUBLIC / "workcells/W03.json")
        scene = assemble(data["snapshot"], self.root)
        for order in [
            data["order"],
            data["order"]["instruction"],
            "3件箱子存到 STORE.slot1、STORE.slot6、STORE.slot11，再顺序取出",
        ]:
            roles = plan_routes(scene, parse(scene, order, {}), {})
            self.assertEqual(roles.meta["slots"], ["STORE.slot1", "STORE.slot6", "STORE.slot11"])
        altered = "3件箱子放至第2列第三至第一层，依次取出"
        result = run(self.root / "reverse", data["snapshot"], altered, "plan-and-run")
        self.assertEqual(result["status"], "ready", result.get("error"))
        self.assertEqual(
            [row["reference"] for row in result["points"]["bindings"]["slots"]],
            ["STORE.slot7", "STORE.slot6", "STORE.slot5"],
        )
        conflict = {**data["order"], "instruction": altered}
        with self.assertRaisesRegex(Issue, "指定库位不一致"):
            plan_routes(scene, parse(scene, conflict, {}), {})

    def test_conflicting_explicit_targets_require_correction(self):
        for key, text, pattern in [
            ("S08", "将1件支架转到90°工位焊接", "标定"),
            ("S06", "将1件箱体存到第5列第1层", "容量"),
            ("S01", "分拣一盘，停靠两次，A类送到C4.exit，B类送到C3.exit", "单次停靠"),
            ("S10", "把1件活塞送到皮带尾端", "整箱"),
            ("W04", "加工4件，先送第一台车床再送第二台", "派工顺序"),
        ]:
            with self.subTest(key=key):
                snapshot = (
                    builtin_snapshot(key)
                    if key.startswith("S")
                    else read(PUBLIC / f"workcells/{key}.json")["snapshot"]
                )
                scene = assemble(snapshot, self.root)
                with self.assertRaisesRegex(Issue, pattern):
                    plan_routes(scene, parse(scene, text, {}), {})
