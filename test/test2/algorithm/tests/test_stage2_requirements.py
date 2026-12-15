"""防止把符号工步直接当作几何结论，或在投影时丢失共同停位和批次目标。"""

import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from stage2.requirements import checks_for, exit_review, inventory_case, solver_coverage


class RequirementTests(unittest.TestCase):
    def test_solver_coverage_counts_orders_once_and_keeps_context_separate(self):
        cases = [
            {
                "scene_id": "cell",
                "variant": "a",
                "by_check": {"arm": ["t1"], "slot": ["t2"], "storage": ["t3"]},
            },
            {"scene_id": "cell", "variant": "b", "by_check": {"axis": ["t1"], "mobile": ["t2"]}},
            {
                "scene_id": "fixed",
                "variant": "c",
                "by_check": {"human": ["t1"], "rotation": ["t2"], "conveyance": ["t3"]},
            },
            {"scene_id": "blocked", "variant": "d", "status": "blocked_by_stage1"},
        ]
        self.assertEqual(
            solver_coverage(cases),
            {"arm": ["cell/a"], "carrier_storage": ["cell/a"], "linear_axes": ["cell/b"], "agv": ["cell/b"]},
        )

    def test_actuator_and_operation_select_different_checks(self):
        devices = {
            "Pusher": {"device_type": "linear_rail", "transfer_kind": "pusher"},
            "Arm": {"device_type": "robot_arm"},
            "Laser": {"device_type": "machine_tool"},
        }
        row = {"actor": "Pusher", "op": "load_slot", "units": 4}
        self.assertEqual(set(checks_for(row, devices)), {"axis", "push", "slot"})
        row.update(actor="Arm", grip_size=4)
        self.assertEqual(set(checks_for(row, devices)), {"arm", "slot", "group_grip"})
        cut = {"actor": "Laser", "op": "process_machine", "axes": ["X", "Y"], "process_kinds": ["cut"]}
        self.assertEqual(set(checks_for(cut, devices)), {"cut", "axis"})
        self.assertIn("unclassified", checks_for({"op": "unknown", "actor": "Arm"}, devices))

    def test_group_consumers_and_keep_batch_parking(self):
        graph = {
            "devices": {
                "belt": {"device_type": "conveyor"},
                "A": {"device_type": "robot_arm"},
                "B": {"device_type": "robot_arm"},
                "G": {"device_type": "linear_rail"},
            },
            "locations": {"halt": {"owner": "belt", "declared_owner": "drive"}},
        }
        lock = ["stopped_at", "pallet", "halt"]

        def action(id_, op, actor, requires=(), effects=()):
            return {
                "id": id_,
                "op": op,
                "actor": actor,
                "requires": requires,
                "effects": effects,
                "consume": [],
                "from_loc": "halt",
                "to_loc": "halt",
            }

        actions = [
            action("stop", "dock", "belt", effects=[lock]),
            action("a", "unload_slot", "A", [lock]),
            action("b", "unload_slot", "B", [lock]),
            action("lift", "carry_rail", "G", effects=[["aligned", "G", "rack.cell"]]),
        ]
        plan = {
            "steps": [{"id": "s", "after": [], "repeat": "per_batch", "transitions": actions}],
            "cycles": [],
            "parallel_groups": [],
        }
        runs = [
            {"batch": i, "receipts": [{"state": "parked", "target": f"park{i}", "lot": "pallet"}]}
            for i in range(1, 5)
        ]
        result = inventory_case(graph, plan, {"runs": runs, "scope": "order"})
        self.assertEqual(result["stop_groups"][0]["uses"], ["a", "b"])
        self.assertEqual(result["transitions"][-1]["alignment_target"], "rack.cell")
        self.assertEqual(result["controller_aliases"]["halt"]["support_candidate"], "belt")
        self.assertEqual([x["location"] for x in result["parking"]], ["park1", "park2", "park3", "park4"])

    def test_remote_exit_is_diagnostic_not_a_collision_verdict(self):
        graph = {
            "locations": {
                "whole.exit": {"role": "exit", "owner": "belt", "position": [0, 0, 5]},
                "next.entry": {"role": "entry", "owner": "next", "position": [0, 0, 1]},
            },
            "belts": {"belt": {"entry": [0, 0, 0], "exit": [0, 0, 1]}},
        }
        edge = {"op": "seam_transfer", "from_loc": "whole.exit", "to_loc": "next.entry"}
        review = exit_review(edge, graph)
        self.assertEqual(review["overrun_m"], 4)
        self.assertEqual(review["surface_end_to_target_m"], 0)
        self.assertNotIn("passed", review)
        graph["locations"]["whole.exit"]["position"] = [0, 0, 1]
        self.assertIsNone(exit_review(edge, graph))
