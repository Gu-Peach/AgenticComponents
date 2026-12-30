"""Deterministic semantic regression tests; the real-model suite is a separate command."""

import unittest
from copy import deepcopy

from twin.audit import Audit
from twin.engine import Options, Simulation
from twin.roles import roles
from twin.run import WORLDS, make_world


def exercise(sid, mutate=None):
    world = make_world(sid)
    if mutate:
        mutate(world)
    sim = Simulation(world, world.plan, Options(policy="rules")).run()
    final = world.snapshot() | dict(
        locks=sim.locks,
        active=[a.name for a in sim.agents.values() if a.active],
        pending=sum(len(a.pending) for a in sim.agents.values()),
        pending_messages=len(sim.unconfirmed),
    )
    audit = Audit(world.scene, sim.records, final)
    outcome = audit.evaluate(world.plan, sim.error)
    return sim, audit, outcome


class SceneSemantics(unittest.TestCase):
    def test_independent_goals(self):
        for sid in WORLDS:
            with self.subTest(sid=sid):
                sim, audit, ok = exercise(sid)
                self.assertTrue(ok, (sim.error, [x for x in audit.tests if not x["passed"]]))
                self.assertEqual(set(roles(sim.world.scene, sim.plan)), set(sim.agents))
                if sid != "S06":
                    self.assertIsNone(sim.error)
                    self.assertEqual(len(sim.receipts), len(sim.plan))

    def test_original_four_boxes_must_not_be_relabelled(self):
        sim, audit, ok = exercise("S06")
        self.assertTrue(ok)
        self.assertEqual(sim.error["code"], "TARGET_UNREACHABLE")
        self.assertFalse(sim.world.delivered)
        self.assertEqual(sim.world.held, {"L1": "M04"})
        self.assertEqual(len(sim.world.inventory), 3)
        self.assertEqual(audit.final["clearance"]["top_m"], 3.2)
        self.assertNotIn(
            "release_material",
            [x.op for x in sim.plan.values() if x.key in sim.receipts and x.subject == "M04"],
        )

    def test_shorter_boxes_follow_the_same_order(self):
        sim, _, ok = exercise("S06-low")
        self.assertTrue(ok)
        self.assertFalse(sim.error)
        self.assertEqual(sim.world.delivered, ["M01", "M02", "M03", "M04"])
        self.assertFalse(sim.world.inventory)

    def test_second_blank_can_finish_first(self):
        sim, _, ok = exercise("S14-unequal")
        self.assertTrue(ok, sim.error)
        self.assertEqual(sim.world.delivered[0], "M02")
        self.assertEqual(sim.world.loaded, sim.world.scene.materials)

    def test_handoff_midstop_retains_claim(self):
        w = make_world("S03")
        nominal = Simulation(w, w.plan, Options()).run()
        start = next(
            r for r in nominal.records if r["kind"] == "START" and r["behavior"] == "pick_and_handoff"
        )
        w = make_world("S03")
        sim = Simulation(w, w.plan, Options(until_ms=start["ms"] + 5)).run()
        self.assertEqual(sim.error["code"], "CANCELLED")
        self.assertEqual(w.held, {"R1": "M01"})
        self.assertNotIn(start["step"], sim.receipts)
        self.assertFalse(w.delivered)

    def test_missing_operation_rejected(self):
        def delete_op(w):
            key = next(k for k, s in w.plan.items() if s.op == "machine_material")
            op = w.plan.pop(key)
            for s in w.plan.values():
                if key in s.after:
                    s.after.remove(key)
                    s.after.update(op.after)

        sim, _, ok = exercise("S05", delete_op)
        self.assertFalse(ok)
        self.assertFalse(sim.world.departures)

    def test_message_with_wrong_material_is_not_accepted(self):
        sim, _, ok = exercise("S01")
        self.assertTrue(ok)
        rows = deepcopy(sim.records)
        next(r for r in rows if r["kind"] == "ACK")["subject"] = "wrong"
        audit = Audit(
            sim.world.scene,
            rows,
            sim.world.snapshot() | dict(active=[], locks={}, pending=0, pending_messages=0),
        )
        self.assertFalse(audit.evaluate(sim.plan))

    def test_bin_waits_for_its_own_last_member(self):
        sim, audit, ok = exercise("S17")
        self.assertTrue(ok)
        self.assertEqual(roles(sim.world.scene, sim.plan)["AGV"], "GROUP_MOVE")
        for row in audit.select("transport_group"):
            key = row["subject"]
            picks = [
                r for r in audit.select("pick_and_place") if r["subject"] in sim.world.shipments[key]
            ]
            self.assertEqual(len(picks), 5)
            self.assertLessEqual(max(r["ms"] for r in picks), row["start_ms"])
            self.assertEqual({r["step"] for r in picks}, sim.plan[row["step"]].after)

    def test_wrong_scrap_receipt_rejected(self):
        sim, audit, ok = exercise("S17")
        self.assertTrue(ok)
        rows = deepcopy(sim.records)
        waste = next(
            r
            for r in rows
            if r["kind"] == "DONE" and r["device"] == "C2" and r["behavior"] == "release_material"
        )
        waste["facts"]["delivered"] = "S05"
        self.assertFalse(Audit(sim.world.scene, rows, audit.final).evaluate(sim.plan))

    def test_reject_out_of_order_pallet_layers(self):
        def swap(w):
            first = next(s for s in w.plan.values() if s.op == "pick_and_place")
            first.args["target"] = "P01.upper01"

        sim, _, ok = exercise("S02", swap)
        self.assertFalse(ok)
        self.assertTrue(sim.error)

    def test_receipt_does_not_replace_slot_validation(self):
        sim, audit, ok = exercise("S12")
        self.assertTrue(ok)
        rows = deepcopy(sim.records)
        next(r for r in rows if r["kind"] == "DONE" and r["behavior"] == "release_material")["facts"][
            "members"
        ].pop()
        self.assertFalse(Audit(sim.world.scene, rows, audit.final).evaluate(sim.plan))
