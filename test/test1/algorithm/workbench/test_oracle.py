"""Artificial trajectories. Do not use scheduler final status, output of guard.ts or a reference DSL."""
from __future__ import annotations

import copy
import unittest

from oracle import verify_weld, timeline


class WitnessTests(unittest.TestCase):
    def setUp(self):
        self.task={"all":[dict(kind="required_operations",recipes={"join":{
                        "station":"A","point":"T1.slot1","interface":"weld","tool":"tip"}}),
                        dict(kind="all_delivered_once",items=[dict(material="part",target="F1.work")])]}
        self.op=dict(material="part",recipe="join",station="T1.slot1",robot="A",tool="tip",process="weld",
                     request="p",startTick=4,endTick=5,dwellTicks=2,tick=6)
        weld=dict(runId="unit",requestId="p",device="A",activationId="alpha",behavior="process_material",
                  subjectId="part",payload=dict(fields={k:self.op[k] for k in ("station","tool","material","process")}))
        take=dict(runId="unit",requestId="u",activationId="beta",device="H1",behavior="carry_material",
                  subjectId="part",payload=dict(fields={"source":"T1.slot1"}))
        self.e=[[3,"submit",weld],[4,"physical",[dict(**weld,status="accepted")]],
                [6,"physical",[dict(**weld,status="succeeded")]],[8,"submit",take]]
        self.world=dict(delivered=[dict(material="part",target="F1.work",tick=10)],
                        transfers=[dict(material="part",source="F1.work",target="T1.slot1",tick=1),
                                   dict(material="part",source="T1.slot1",target="F1.work",tick=10,request="u")],
                        rotations=[dict(material="part",tick=2,toDeg=180,measuredAngleDeg=180),
                                   dict(material="part",tick=7,toDeg=0,measuredAngleDeg=0)],
                        operations=[self.op])

    def inspect(self):
        return verify_weld(self.task,self.world,*timeline(self.e),[180,0])["part"]

    def test_positive(self):
        self.assertTrue(self.inspect()["ok"])

    def test_missing_operation(self):
        self.world["operations"]=[]
        self.assertFalse(self.inspect()["ok"])

    def test_duplicate_operation(self):
        self.world["operations"].append(copy.deepcopy(self.op))
        self.assertFalse(self.inspect()["ok"])

    def test_wrong_material(self):
        self.op["material"]="other"
        self.assertFalse(self.inspect()["ok"])

    def test_wrong_fixture(self):
        self.op["station"]="T1.slot2"
        self.assertFalse(self.inspect()["ok"])

    def test_wrong_tool(self):
        self.op["tool"]="tip-B"
        self.assertFalse(self.inspect()["ok"])

    def test_bad_timing(self):
        self.op["tick"]=11
        self.assertFalse(self.inspect()["ok"])

    def test_same_tick_frame_order(self):
        self.world["rotations"][1]["tick"]=6
        self.e[-1][0]=6
        self.assertTrue(self.inspect()["ok"])
        self.e[2],self.e[3]=self.e[3],self.e[2]
        self.assertFalse(self.inspect()["ok"])

    def test_foreign_activation(self):
        self.e[2][2][0]["activationId"]="other"
        self.assertFalse(self.inspect()["ok"])

    def test_renamed_steps(self):
        for _,kind,record in self.e:
            for entry in record if kind=="physical" else [record]:
                entry["activationId"]="renamed/"+entry["activationId"]
        self.assertTrue(self.inspect()["ok"])

    def test_wrong_delivery(self):
        self.world["delivered"][0]["target"]="X"
        self.assertFalse(self.inspect()["ok"])

    def test_angle_boundary(self):
        self.world["rotations"][0]["measuredAngleDeg"]=179
        self.assertTrue(self.inspect()["ok"])
        self.world["rotations"][0]["measuredAngleDeg"]=178.999
        self.assertFalse(self.inspect()["ok"])

    def test_legitimate_exemption(self):
        self.task["all"][1]["items"][0]["recipes"]=[]
        self.world["operations"]=[]
        self.e=self.e[-1:]
        self.assertTrue(self.inspect()["ok"])


if __name__=="__main__":unittest.main()
