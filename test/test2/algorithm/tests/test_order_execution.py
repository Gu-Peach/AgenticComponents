"""重现阶段一试验中的误报、漏报。测试输入只取静态场景和订单文字，使用可控的选择器。"""

import copy
from functools import lru_cache
from pathlib import Path
import sys
import unittest

ALGORITHM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ALGORITHM / "src"))
from project_paths import DATASET, SOURCE
from stage1.prepare_scene import read_json
from stage1.agents.order_intent import observations, decode_intent
from stage1.joint_plan import (
    templates_for,
    choice_menu,
    decision_menu,
    expand_decisions,
    compile_choices,
    assess_choices,
)
from stage1.sag.build import build_sag
from stage1.routing import Network


@lru_cache(maxsize=None)
def setup_scene(sid):
    data = DATASET.parent / sid
    graph = build_sag(data, SOURCE.parent / sid)
    instruction = read_json(data / "tasks.json")[0]["instruction"]
    return graph, observations(graph, instruction)


def decode(sid, unit, count, product, ops, lots, *, rules=None, targets=None, unresolved=None):
    graph, obs = setup_scene(sid)
    answer = {
        "unit": unit,
        "count": count,
        "product": product,
        "operations": ops.split(),
        "lots": lots.split(),
        "destinations": targets or {},
        "rules": rules or {},
        "evidence": [obs["instruction"]],
        "unresolved": unresolved or [],
    }
    return graph, decode_intent(answer, obs, graph)


def select(graph, intent):
    templates = templates_for(graph, intent)
    menu = choice_menu(intent, templates, share_intakes=True)
    choices = decision_menu(menu)
    answer = {
        "choices": {k: next(iter(v)) for k, v in choices["decisions"].items()},
        "sequence": list(choices["steps"]),
    }
    drafts = compile_choices(expand_decisions(menu, answer), templates)
    return templates, drafts


def run_choice(graph, intent):
    templates, drafts = select(graph, intent)
    result, _ = assess_choices(graph, intent, templates, drafts)
    return result


class OrderExecutionTests(unittest.TestCase):
    def test_nominal_exit_is_not_the_drop_point(self):
        graph, intent = decode(
            "S01",
            "pallet",
            3,
            "P1",
            "unload deliver exit_empty",
            "W1#A W1#B",
            rules={"stops": 1, "separate": True},
            targets={"P1": "C1.exit", "W1#A": "C3.exit", "W1#B": "C2.exit"},
        )
        result = run_choice(graph, intent)
        self.assertTrue(result["order_complete"], result["errors"])
        picks = [t for s in result["steps"] for t in s["transitions"] if t["op"] == "unload_slot"]
        self.assertTrue(all(t["to_loc"].endswith(".entry") for t in picks))
        self.assertEqual(result["execution"]["deliveries"], {"P1": 3, "W1#A": 18, "W1#B": 18})
        with self.assertRaisesRegex(ValueError, "交付位置"):
            decode(
                "S01",
                "pallet",
                3,
                "P1",
                "unload deliver exit_empty",
                "W1#A W1#B",
                rules={"stops": 1},
                targets={"P1": "C1.exit", "W1#A": "C2.exit", "W1#B": "C3.exit"},
            )

    def test_grouped_load_and_original_slot_are_independent(self):
        graph, intent = decode(
            "S05", "pallet", 1, "P1", "machine return_slot deliver", "W2#raw", rules={"stops": 9}
        )
        self.assertNotIn("stops", intent["rules"])
        result = run_choice(graph, intent)
        trace = result["execution"]
        self.assertEqual(trace["processed_items"], 9)
        self.assertEqual(len(trace["runs"][0]["slots"]), 9)
        self.assertTrue(result["order_complete"])

    def test_stationary_bin_and_role_correction(self):
        graph, intent = decode(
            "S10",
            "item",
            12,
            "W1",
            "unload deliver keep_empty",
            "W1#piston",
            rules={"processing_actors": ["R1"], "grip": 1},
            targets={"W1": "C1"},
        )
        self.assertEqual(intent["rules"]["unloader"], "R1")
        self.assertEqual(intent["batches"]["count"], 1)
        result = run_choice(graph, intent)
        self.assertEqual(result["execution"]["runs"][0]["slots"], {})
        self.assertEqual(result["execution"]["deliveries"], {"W1#piston": 12})
        self.assertEqual(result["steps"][0]["devices"], ["R1", "C2"])

    def test_assembly_family_and_missing_operation(self):
        graph, intent = decode(
            "S12",
            "assembly",
            5,
            "W2",
            "assemble deliver",
            "W1 W2 W3 W4",
            rules={"parallel_feeds": 4, "stations": 5},
        )
        self.assertEqual(intent["product"], "W4")
        self.assertEqual(intent["lots"], ["W4", "W3", "W2", "W1"])
        result = run_choice(graph, intent)
        self.assertTrue(result["valid"], result["errors"])
        self.assertEqual(len(result["parallel_groups"][0]["steps"]), 4)
        self.assertTrue(
            any(
                t["op"] == "process_tool" and t["subject"] == "W1"
                for s in result["steps"]
                for t in s["transitions"]
            )
        )
        with self.assertRaisesRegex(ValueError, "装配族|总成|lots"):
            decode("S12", "assembly", 5, "W2", "deliver", "W2", rules={"parallel_feeds": 4, "stations": 5})
        gap = {**intent, "unresolved": ["尚无可用加工能力"]}
        self.assertFalse(run_choice(graph, gap)["valid"])

    def test_tool_source_and_concurrent_feeds(self):
        graph, intent = decode(
            "S09",
            "assembly",
            1,
            "W2",
            "assemble fasten tool_return deliver",
            "W1 W3 W2 W4",
            rules={"parallel_feeds": 2, "human_feed": True},
            targets={"W5": "J2.rest"},
        )
        self.assertFalse(intent["destinations"])
        result = run_choice(graph, intent)
        self.assertTrue(result["valid"], result["errors"])
        moves = [t for s in result["steps"] for t in s["transitions"]]
        self.assertEqual([t["op"] for t in moves if t["subject"] == "W5"], ["tool_take", "tool_return"])
        broken = copy.deepcopy(graph)
        broken["edges"] = [t for t in graph["edges"] if t["op"] != "tool_take"]
        with self.assertRaisesRegex(ValueError, "tool_take"):
            templates_for(broken, intent)

    def test_batch_stock_cannot_be_forged_by_a_large_retrieve(self):
        graph, intent = decode(
            "S17",
            "sheet",
            5,
            "W3",
            "cut store deliver group_ship",
            "W1 W2 W4",
            rules={"separate": True, "group_size": 5},
            targets={"W3": "C2.exit", "W1": "C5.exit", "W2": "C5.exit", "W4": "C5.exit"},
        )
        templates, drafts = select(graph, intent)
        result, _ = assess_choices(graph, intent, templates, drafts)
        self.assertTrue(result["order_complete"], result["errors"])
        self.assertTrue(all(c["total"] == 5 for c in result["goal_counts"].values()))
        rows = result["execution"]["runs"]
        self.assertEqual([row["stored"][0]["balance"] for row in rows], [1, 2, 3, 4, 5])
        self.assertFalse(any(row.get("retrieved") for row in rows[:-1]))
        self.assertEqual(len({r["cell"] for r in rows[-1]["retrieved"]}), 3)
        self.assertTrue(all(len(r["tokens"]) == 5 for r in rows[-1]["retrieved"]))
        self.assertIn("L1", result["steps"][0]["devices"])
        broken = copy.deepcopy(templates)
        for t in broken[0]["candidates"]["transitions"].values():
            if t["op"] == "store":
                t["units"] = 1
        rejected, _ = assess_choices(graph, intent, broken, drafts)
        self.assertFalse(rejected["valid"])

    def test_alternating_picks_and_disjoint_terminal_parking(self):
        graph, intent = decode("S18", "pallet", 4, "P1", "load park", "W1#box", rules={"alternate": True})
        self.assertFalse(Network(graph).is_outlet("C9.exit"))
        plan = run_choice(graph, intent)
        self.assertTrue(plan["order_complete"], plan["errors"])
        self.assertEqual(plan["execution"]["pickup_order"], ["R1", "R2"] * 12)
        self.assertEqual(len({x["receipts"][0]["target"] for x in plan["execution"]["runs"]}), 4)
        scoped = copy.deepcopy(intent)
        scoped["batches"]["count"] = None
        partial = run_choice(graph, scoped)
        self.assertTrue(partial["valid"])
        self.assertFalse(partial["order_complete"])
        with self.assertRaisesRegex(ValueError, "批数|箱数"):
            decode("S18", "pallet", 3, "P1", "load park", "W1#box", rules={"alternate": True})

    def test_shared_stack_is_admitted_once(self):
        graph, intent = decode(
            "S16",
            "pallet",
            8,
            "P1",
            "load wrap mobile deliver",
            "W1#box W2#pad",
            rules={"layers": 3, "per_layer": 16, "two_sides": True, "grip": 4},
            targets={"P1": "C20.exit"},
        )
        result = run_choice(graph, intent)
        self.assertTrue(result["order_complete"], result["errors"])
        exe = result["execution"]
        self.assertEqual(exe["loaded"], {"W1#box": 384, "W2#pad": 16})
        self.assertEqual(exe["grips"]["W1#box"], 96)
        self.assertEqual(exe["unique_receipts"], 8)
        self.assertEqual(sum(t["repeat"] == "once_per_order" for t in result["steps"]), 1)
        self.assertTrue(all(len(row["slots"]) == 50 for row in exe["runs"]))

    def test_machine_order_is_bound_to_declared_equipment_number(self):
        graph, intent = decode(
            "S14",
            "item",
            6,
            "W1",
            "machine unload deliver",
            "W2",
            rules={"priority": True, "machine_order": [2, 1]},
        )
        self.assertEqual(intent["product"], "W2")
        result = run_choice(graph, intent)
        self.assertTrue(result["order_complete"], result["errors"])
        self.assertEqual([x["machine"]["actor"] for x in result["cycles"]], ["M1", "M2"])
        self.assertEqual(result["execution"]["processed_items"], 6)
        with self.assertRaisesRegex(ValueError, "先后"):
            decode(
                "S14",
                "item",
                6,
                "W1",
                "machine unload deliver",
                "W2",
                rules={"priority": True, "machine_order": [1, 2]},
            )
