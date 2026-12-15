"""用发布几何与可复算的模型替身检查完整工步链、隔离、因果、闭集选择及冻结重放。"""

import copy
import itertools
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ALGORITHM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ALGORITHM))
from main import main
from project_paths import DATASET, SOURCE
from stage1.agents.goal_parser import goal_input, quoted_counts, validate_goals
from stage1.flow_graph import derive_flow
from stage1.planner import read_json
from stage1.process_steps import neutral_sag, plan
from stage1.sag.build import build_sag
from stage1.sag.seams import seam_distance
from stage1.search import Search
from stage1.symbolic import auto_compose, step_conditions, validate_plan


def goal(i, p, ref, count, target=None, category=None):
    return {
        "id": i,
        "predicate": p,
        "subject": {"ref": ref, "category": category, "count_per_batch": count},
        "target": target,
        "process_kind": None,
        "required_actors": [],
        "required_devices": [],
        "notes": "",
    }


def sorting_goals():
    return {
        "batches": {"unit": "pallet", "count": 3, "repeat_same_workflow": True},
        "goals": [
            goal("ga", "delivered", "W1", 6, "C3.exit", "A"),
            goal("gb", "delivered", "W1", 6, "C2.exit", "B"),
            goal("ge", "carrier_exited", "P1", 1, "C1.exit"),
        ],
        "constraints": {
            "ordering": [{"before": "ga", "after": "ge"}, {"before": "gb", "after": "ge"}],
            "distinct_targets": [["ga", "gb"]],
            "concurrency": [{"goals": ["ga", "gb"], "mode": "parallel"}],
            "stops_per_batch": 1,
            "same_origin_slot": False,
        },
        "unresolved": [],
    }


def feasible_draft(sag, goals, candidates):
    """测试替身在有限候选中寻找一个合格实例，不接触任何参考工艺。"""
    for paths in itertools.product(*candidates["goal_paths"].values()):
        single = {
            **candidates,
            "goal_paths": {gid: [path] for gid, path in zip(candidates["goal_paths"], paths)},
        }
        draft = auto_compose(single, goals)
        verdict, route = validate_plan(draft, goals, candidates, sag)
        if verdict["valid"]:
            return draft, verdict, route
    raise AssertionError(("测试候选缺少可行组合", candidates["goal_paths"]))


class ProcessStepTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sag = build_sag(DATASET, SOURCE)
        cls.goals = sorting_goals()
        cls.candidates = Search(cls.sag, cls.goals).build()

    def test_sag_uses_no_reference_process_or_environment(self):
        def changed(path):
            raw = read_json(path)
            if path.name in ("task-spec.json", "process.py"):
                self.fail("规划不应读取参考文件")
            if path.name in ("scene.bundle.json", "scene.json"):
                raw["environment"] = [{"target": "forbidden_reference"}]
                raw["calls"] = ["forbidden_reference"]
                raw["process"] = {"body": "forbidden_reference", "task": "forbidden_reference"}
            return raw

        with patch("stage1.sag.build.read_json", side_effect=changed):
            self.assertEqual(build_sag(DATASET, SOURCE), self.sag)
        self.assertNotIn("forbidden_reference", json.dumps(goal_input(self.sag, "生产订单")))
        graph = build_sag(DATASET.parent / "S09", SOURCE.parent / "S09")
        masked = neutral_sag(graph)
        self.assertNotIn("J1.wheel", json.dumps(masked))
        self.assertIn("J1.wheel", graph["locations"])
        for e in graph["edges"]:
            self.assertNotIn(
                graph["devices"][e["actor"]]["device_type"], ("workpiece", "workpiece_carrier", "workbench")
            )
        self.assertTrue(any(e["op"] == "tool_take" for e in graph["edges"]))
        self.assertTrue(
            any(e["op"] == "process_tool" and "fasten" in e["process_kinds"] for e in graph["edges"])
        )

    def test_direction_and_vertical_separation(self):
        u = {"entry": [0, 0, 0], "exit": [1, 0, 0], "width": 0.4}
        self.assertIsNotNone(seam_distance(u, {"entry": [1, 0, 0], "exit": [2, 0, 0], "width": 0.4}))
        for a, b in (([0, 0, 0.5], [1, 0, 0.5]), ([1, 0, 0], [0, 0, 0]), ([1, 2, 0], [2, 2, 0])):
            self.assertIsNone(seam_distance(u, {"entry": a, "exit": b, "width": 0.4}))

    def test_tool_prerequisite_and_empty_gripper_after_return(self):
        """紧固必须先有工具，归还必须经过使用；删除取工具时同一计划立即失败。"""
        graph = build_sag(DATASET.parent / "S09", SOURCE.parent / "S09")
        proc = goal("g1", "processed", "W4", 1)
        proc["process_kind"] = "fasten"
        parsed = {
            "goals": [proc, goal("g2", "tool_returned", "W5", 1)],
            "batches": {"unit": "item", "count": 1, "repeat_same_workflow": False},
            "constraints": {"ordering": [{"before": "g1", "after": "g2"}]},
            "unresolved": [],
        }
        c = Search(graph, parsed).build()
        draft, p, _ = feasible_draft(graph, parsed, c)
        ops = [c["transitions"][x]["op"] for s in p["steps"] for x in s["transition_ids"]]
        self.assertLess(ops.index("tool_take"), ops.index("process_tool"))
        self.assertLess(ops.index("process_tool"), ops.index("tool_return"))
        for step in draft["steps"]:
            step["transition_ids"] = [
                t for t in step["transition_ids"] if c["transitions"][t]["op"] != "tool_take"
            ]
        v, _ = validate_plan(draft, parsed, c, graph)
        self.assertFalse(v["valid"])
        self.assertIn("missing_precondition", {e["code"] for e in v["errors"]})

    def test_unknown_total_does_not_fabricate_a_successful_batch(self):
        parsed = copy.deepcopy(self.goals)
        parsed["batches"]["count"] = None
        parsed = validate_goals(parsed, self.sag, read_json(DATASET / "tasks.json")[0]["instruction"])
        draft, _, _ = feasible_draft(self.sag, self.goals, self.candidates)
        v, _ = validate_plan(draft, parsed, self.candidates, self.sag)
        self.assertFalse(v["valid"])
        self.assertIsNone(v["goal_counts"]["ga"]["total"])
        self.assertTrue(v["goal_coverage"]["ga"])

    def test_group_pickup_needs_real_stock_and_release_before_agv(self):
        graph = build_sag(DATASET.parent / "S17", SOURCE.parent / "S17")
        cut = goal("cut", "processed", "W3", 5)
        cut["process_kind"] = "cut"
        deliver = goal("deliver", "delivered", "W1", 5, "C5.exit", "A")
        deliver["required_actors"] = ["A1"]
        parsed = {
            "goals": [cut, deliver],
            "batches": {"unit": "group", "count": 1, "repeat_same_workflow": False},
            "constraints": {
                "ordering": [{"before": "cut", "after": "deliver"}],
                "group_sizes": [{"goal": "deliver", "count": 5, "evidence": "每类五件"}],
            },
            "unresolved": [],
        }
        # 现场只有板料样件，待验证的五件库存先作为独立测试条件给出。
        self.assertFalse(Search(graph, parsed).build()["goal_paths"]["deliver"])
        graph["materials"]["W3"]["initial_count"] = 5
        candidates = Search(graph, parsed).build()
        self.assertTrue(candidates["goal_paths"]["deliver"])
        for path in candidates["goal_paths"]["deliver"]:
            transitions = [candidates["transitions"][t] for t in path]
            pickup = next(i for i, t in enumerate(transitions) if t.get("rack_pickup"))
            put, release, move = transitions[pickup - 2 : pickup + 1]
            self.assertEqual([put["op"], release["op"]], ["store", "retrieve"])
            self.assertEqual(put["to_loc"], release["from_loc"])
            self.assertEqual(release["to_loc"], move["from_loc"])
            self.assertEqual(move["units"], 5)
            self.assertIn(release["effects"][1], move["consume"])
            startup, done = step_conditions([put, release, move])
            self.assertEqual(startup, put["requires"])
            self.assertEqual(done, move["effects"])
        order = "五张板切出 A 件，按类别分箱，每类五件由 A1 成组送至 C5.exit。"
        # 通过普通逐件覆盖仍不足以证明成组交付。只有业务数量得到核对才允许放行。
        self.assertEqual(quoted_counts("由 A1 送至 C5.exit"), set())
        self.assertEqual(quoted_counts("二十一件"), {21})
        validate_goals(parsed, graph, order, require_group_manifest=True)
        missing = copy.deepcopy(parsed)
        del missing["constraints"]["group_sizes"]
        with self.assertRaisesRegex(ValueError, "group_sizes"):
            validate_goals(missing, graph, order, require_group_manifest=True)
        draft, _, _ = feasible_draft(graph, parsed, candidates)
        verdict, _ = validate_plan(draft, missing, candidates, graph)
        self.assertIn("group_size_missing", {e["code"] for e in verdict["errors"]})
        short = copy.deepcopy(parsed)
        short["goals"][1]["subject"]["count_per_batch"] = 1
        with self.assertRaisesRegex(ValueError, "单批载荷不足"):
            validate_goals(short, graph, order, require_group_manifest=True)

    def test_order_parser_and_counted_sort_with_parallel_join(self):
        text = read_json(DATASET / "tasks.json")[0]["instruction"]
        self.assertEqual(validate_goals(self.goals, self.sag, text), self.goals)
        bad = copy.deepcopy(self.goals)
        bad["goals"][0]["target"] = "C4.exit"
        with self.assertRaises(ValueError):
            validate_goals(bad, self.sag, text)
        draft, plan, route = feasible_draft(self.sag, self.goals, self.candidates)
        self.assertTrue(all(plan["goal_coverage"].values()))
        self.assertEqual(plan["goal_counts"]["ga"]["total"], 18)
        self.assertTrue(
            any(e["reasons"] == ["order"] or "order" in e["reasons"] for e in plan["dependencies"])
        )
        self.assertTrue(
            all(
                d in self.sag["devices"] and not d.startswith(("P", "W"))
                for r in route["routes"]
                for d in r["devices"]
            )
        )
        self.assertTrue(derive_flow(plan, self.sag)["carrier_paths"])
        bad = copy.deepcopy(draft)
        bad["steps"][0]["transition_ids"].append("invented")
        verdict, _ = validate_plan(bad, self.goals, self.candidates, self.sag)
        self.assertFalse(verdict["valid"])
        self.assertEqual(verdict["id_hallucinations"]["invalid"], 1)
        bad = copy.deepcopy(draft)
        bad["steps"] = [s for s in bad["steps"] if "ga" not in s["goal_ids"]]
        verdict, _ = validate_plan(bad, self.goals, self.candidates, self.sag)
        self.assertFalse(verdict["valid"])
        self.assertFalse(verdict["goal_coverage"]["ga"])

    def test_default_cli_repairs_then_offline_replays_and_blocks_unknown_ids(self):
        sent = []

        def remote(endpoint, payload, timeout, *, capture):
            sent.append(payload)
            if len(sent) == 1:
                observation = json.loads(payload["messages"][1]["content"])
                self.assertEqual(
                    set(observation) & {"requirements", "environment", "process", "calls"}, set()
                )
                self.assertEqual(observation["protocol"], "order-intent/2")
                data = {
                    "unit": "pallet",
                    "product": "P1",
                    "count": 3,
                    "operations": ["unload", "deliver", "exit_empty"],
                    "lots": ["W1#A", "W1#B"],
                    "rules": {"stops": 1, "separate": True},
                    "evidence": ["连续处理三盘来料"],
                    "destinations": {"W1#A": "C3.exit", "W1#B": "C2.exit", "P1": "C1.exit"},
                }
            else:
                content = payload["messages"][1]["content"]
                self.assertEqual(sum(p["type"] == "image_url" for p in content), 2)
                menu = json.loads(content[0]["text"])
                self.assertEqual(menu["protocol"], "step-choices/2")
                data = {
                    "sequence": list(menu["steps"]),
                    "choices": {k: next(iter(options)) for k, options in menu["decisions"].items()},
                }
                if len(sent) == 2:
                    data["sequence"].append("unknown")
                if len(sent) > 2:
                    self.assertIn("repair_feedback", json.loads(content[0]["text"]))
            capture.update(
                content=json.dumps(data, ensure_ascii=False),
                request_id=f"local-{len(sent)}",
                finish_reason="stop",
            )
            return data

        with TemporaryDirectory() as tmp, patch.dict(
            os.environ, VLM_MODEL="offline", VLM_ENDPOINT="https://offline.invalid"
        ), patch("paired_experiment.send_request", side_effect=remote):
            args = ["--scenes", "S01", "--out", tmp]
            main(["stage1", *args])
            root = Path(tmp)
            stage = root / "S01/deterministic/stage1"
            self.assertTrue(read_json(stage / "steps.json")["valid"])
            self.assertTrue((stage / "S01-route.json").is_file())
            self.assertEqual(len(sent), 3)
            self.assertTrue((stage / "repair-1/attempt-1/response.txt").is_file())
            main(["stage1", *args])
            main(["verify", "--out", tmp])
            main(["report", "--out", tmp])
            self.assertEqual(len(sent), 3)
            self.assertIn("step_recall", read_json(stage / "result.json"))
            with TemporaryDirectory() as rerun:
                main(["stage1", "--scenes", "S01", "--control-from", tmp, "--out", rerun])
                main(["verify", "--out", rerun])
                status = read_json(Path(rerun) / "S01/deterministic/stage1/status.json")
                self.assertEqual(status["reused_calls"], ["goal-parser", "composer", "repair-1"])
                self.assertEqual(len(sent), 3)
            (stage / "composer/attempt-1/response.txt").write_text("{}", encoding="utf8")
            with self.assertRaisesRegex(RuntimeError, "指纹"):
                main(["verify", "--out", tmp])

    def test_ablation_inputs_and_repair_budget(self):
        """B/C 的模型输入没有检索结果，D 禁止修复，去图组保留同一目标和封闭候选。"""
        draft, _, _ = feasible_draft(self.sag, self.goals, self.candidates)
        proposals = []
        for step in draft["steps"]:
            for tid in step["transition_ids"]:
                t = self.candidates["transitions"][tid]
                proposals.append({k: t[k] for k in ("id", "op", "actor", "subject", "from_loc", "to_loc")})
        scene = read_json(DATASET / "scene.json")
        text = read_json(DATASET / "tasks.json")[0]["instruction"]
        for group in ("B", "C", "D", "E-no-images"):
            with self.subTest(group=group):
                calls = []

                def ask(role, payload):
                    calls.append(role)
                    if role == "goal-parser":
                        return self.goals
                    parts = payload["messages"][1]["content"]
                    data = json.loads(parts[0]["text"])
                    self.assertEqual(any(p["type"] == "image_url" for p in parts), group != "E-no-images")
                    if group in ("B", "C"):
                        self.assertNotIn("candidates", data)
                        return {**copy.deepcopy(draft), "proposals": proposals, "goals_document": self.goals}
                    self.assertIn("candidates", data)
                    return {"steps": []}

                v, _ = plan(
                    self.sag,
                    scene,
                    DATASET,
                    text,
                    "offline",
                    {"goals": "解析", "compose": "编排"},
                    group,
                    ask,
                    lambda *_: None,
                )
                self.assertEqual(v["valid"], group in ("B", "C"), v["errors"])
                self.assertEqual(len(calls), {"B": 1, "C": 2, "D": 2, "E-no-images": 4}[group])
