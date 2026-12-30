"""Offline regression probes. Only local records, no real credentials or external models."""

from __future__ import annotations

import tempfile
import unittest
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from unittest.mock import patch

import httpx

from twin.a0 import fixture, scenario_pick
from twin.audit import Audit
from twin.engine import Options, Simulation
from twin.metrics import call_summary
from twin.model import Client, Config, ModelError
from twin.packaging import Packaging
from twin.roles import roles, validate_roles
from twin.run import cancel_audit, stress_audit
from twin.scene import Refused, Scene
from twin.skills import catalog, validate_choice


def trial(**kw):
    w = Packaging(Scene("S16"))
    sim = Simulation(w, w.plan, Options(**kw)).run()
    end = w.snapshot() | dict(
        locks=sim.locks, active_keys=[a.active for a in sim.agents.values() if a.active]
    )
    audit = Audit(w.scene, sim.records, end)
    return sim, audit


class PackagingRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sim, cls.audit = trial()

    def test_reference_only_for_audit(self):
        scene = Scene("S16")
        with patch.object(scene, "reference", side_effect=AssertionError("unexpected access")):
            plan = Packaging(scene).plan
        self.assertEqual(
            Counter(s.signature() for s in plan.values() if not s.service),
            Counter(s.signature() for s in scene.reference().values()),
        )

    def test_complete(self):
        sim, a = self.sim, self.audit
        self.assertIsNone(sim.error)
        self.assertTrue(a.evaluate(sim.plan), a.tests)
        self.assertEqual(a.stats["actions"], 322)
        self.assertEqual(a.stats["devices"], 38)
        self.assertEqual(len(sim.agents), 38)
        self.assertEqual(a.stats["boxes"], 384)
        self.assertEqual(a.stats["sheets"], 16)
        self.assertEqual(a.stats["groups"], 112)
        self.assertEqual(a.stats["forklift_trips"], 9)
        self.assertEqual(a.stats["messages"], a.stats["acks"])
        self.assertEqual(a.final["exit"], "P08")
        self.assertTrue(all(a.memory["choices"] for a in sim.agents.values()))
        self.assertIsNot(sim.agents["ArmN"].memory, sim.agents["ArmS"].memory)

    def test_registered_roles(self):
        expected = roles(self.sim.world.scene, self.sim.plan)
        wrong = expected | {"Dispenser": "WRAP"}
        self.assertEqual(expected["Dispenser"], "SPLIT")
        self.assertIn("Dispenser", validate_roles(dict(roles=wrong), expected, self.sim.world.scene))

    def test_stress(self):
        sim, a = trial(fault="stress")
        self.assertTrue(a.evaluate(sim.plan, sim.error), sim.error)
        self.assertTrue(stress_audit(a))
        self.assertEqual(sim.metrics["DUPLICATE"], 1)
        self.assertEqual(sim.metrics["STALE"], 1)
        self.assertEqual(sim.metrics["RETRY"], 1)

    def test_stop_during_fork(self):
        sim, a = trial(until_ms=2500)
        self.assertEqual(sim.env.now, 2500)
        self.assertTrue(cancel_audit(a, sim.error))
        self.assertFalse(sim.world.delivered)

    def test_bad_evidence_is_rejected(self):
        sim = self.sim
        for kind in ("ACK", "PROPOSE", "DONE", "missing", "tamper-member"):
            with self.subTest(kind=kind):
                rows = deepcopy(sim.records)
                if kind == "tamper-member":
                    next(r for r in rows if r["kind"] == "DONE" and r["device"] == "ArmN")["facts"][
                        "members"
                    ][0] = "M01_02"
                elif kind == "missing":
                    rows.pop()
                    rows.pop(next(i for i, r in enumerate(rows) if r["kind"] == "DONE"))
                else:
                    row = next(r for r in rows if r["kind"] == kind)
                    if kind == "PROPOSE":
                        row["candidates"] = []
                    else:
                        row["request"] = -10
                a = Audit(sim.world.scene, rows, self.audit.final)
                self.assertFalse(a.evaluate(sim.plan))

    def test_invalid_pose_and_repeated_segment(self):
        world = Packaging(Scene("S16"))
        wrong = next(r for r in world.plan.values() if r.device == "Turn" and r.args["angleTag"] == 90)
        with self.assertRaises(Refused):
            world.scene.check_binding(replace(wrong, args={"angleTag": 91}))
        first = world.plan["Wrap/P01/180"]
        world.wrapper = "P01"
        world.commit(first, 10)
        with self.assertRaises(Refused):
            world.commit(first, 100)
        self.assertEqual(world.wrapped["P01"], 180)

    def test_workpiece_not_a_writer(self):
        skills = catalog()
        self.assertEqual(len(skills), 12)
        self.assertFalse(skills["workpiece"].policy["operations"])
        for topic in ("examples", "../.env", "future"):
            with self.assertRaises(Refused):
                skills["robot-arm"].reference(topic)

    def test_pick_version_before_commit(self):
        data = fixture(True, "r")
        reply = {
            "action": "PROPOSE",
            "candidateId": "pick-P01-L1-G1",
            "reason": "齐套",
            "evidenceRefs": ["buffer-v8"],
        }
        with self.assertRaises(Refused):
            scenario_pick(data, reply, version=2)
        reply["wakeOn"] = ["unexpected"]
        self.assertTrue(validate_choice(reply, set(), [], ["PROPOSE"]))

    def test_no_cross_scope(self):
        data = fixture(True, "r")
        data["memory"]["instanceId"] = "ArmS"
        with self.assertRaises(Refused):
            scenario_pick(data, {})

    def test_ledger_attempts_and_model_identity(self):
        # httpx.MockTransport is isolated in a temporary folder and never counted as formal data.
        with tempfile.TemporaryDirectory() as root:
            count = Counter()

            def server(req):
                count["tries"] += 1
                if count["tries"] == 1:
                    return httpx.Response(429, headers={"Retry-After": "0"})
                return httpx.Response(
                    200,
                    json={
                        "model": "local" if count["tries"] == 2 else "other",
                        "id": "example",
                        "usage": {"prompt_tokens": 3, "completion_tokens": 2},
                        "choices": [{"message": {"content": '{"ok":true}'}}],
                    },
                )

            c = Client(root, config=Config("local", "https://example.invalid", "not-a-real-token"))
            c.http.close()
            c.http = httpx.Client(transport=httpx.MockTransport(server))
            ctx = {"run": "run", "scene": "S16", "agent": "ArmN", "stage": "select", "decision": "d"}
            with patch("twin.model.sleep"):
                row, answer = c.call(ctx, [])
            c.mark(row, answer["ok"])
            s = call_summary(c.rows())
            self.assertEqual((s["requests"], s["transport_retries"], s["decisions"]), (2, 1, 1))
            self.assertEqual(s["first_http"]["correct"], 0)
            self.assertEqual(s["first"]["correct"], 1)
            with self.assertRaises(ModelError):
                c.call(ctx | {"decision": "e"}, [])
            self.assertEqual(c.rows()[-1]["status"], "MODEL_MISMATCH")
            c.close()


if __name__ == "__main__":
    unittest.main()
