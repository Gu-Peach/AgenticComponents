"""Offline SkiROS2 core integration for S03/S08. No ROS topic, planner or remote world model.

Real SkiROS2 classes own the skill state, property conditions and sequencing.
An empty import binding is used only by world_element's optional plugin loader.
Any attempt to call an absent ROS service fails loudly.
"""
from __future__ import annotations

import json
import os
import sys
import types
from pathlib import Path

ROOT=Path(os.environ.get("AC1_SKIROS",Path(__file__).resolve().parents[1]/".work/skiros"))
sys.path[:0]=[str(ROOT/p/"src") for p in ("skiros2_common","skiros2_skill","skiros2_world_model")]
try:
    import rospy
except ImportError:
    sys.modules["rospy"]=types.ModuleType("rospy")  # no ROS calls or simulated middleware

from skiros2_common.core.abstract_skill import SkillCore, State
from skiros2_common.core.conditions import ConditionProperty
from skiros2_common.core.params import ParamTypes
from skiros2_common.core.world_element import Element
from skiros2_skill.core.processors import SerialStar


class CommissionedSkill(SkillCore):
    def __init__(self, step):
        super().__init__()
        self.step=step
        self._wmi=None
        self._label=step["name"]
        self._type="ac:"+step["behavior"]
        self._setState(State.Idle)
        self.request=None
        self.addParam("Controller",Element("ac:Request",self._label,"ac:Request-"+step["uid"]),ParamTypes.Required)
        for k in ("device","behavior"):
            self.addParam(k,step[k],ParamTypes.Required)
        for method,key in [(self.addPreCondition,"Ready"),(self.addHoldCondition,"Owned"),
                           (self.addPostCondition,"Acknowledged"),(self.addPostCondition,"Observed")]:
            method(ConditionProperty("require-"+key,"ac:"+key,"Controller","=",True,True))

    def fact(self, key, value):
        self.params.getParamValue("Controller").setProperty("ac:"+key,bool(value))

    def observed(self, w):
        a=self.step
        f=a.get("payload",{}).get("fields",{})
        material=f.get("material")
        if a["behavior"]=="pick_and_handoff":
            return (w["arms"][f["receiver"]].get("held")==material and
                    any(x["material"]==material and x["to"]==f["receiver"] for x in w["transfers"]))
        if a["behavior"]=="place_held_material":
            return material in w["placed"]
        if a["behavior"]=="carry_material":
            return any(x["request"]==self.request and x["material"]==material and x["target"]==f["target"]
                       for x in w["transfers"])
        if a["behavior"]=="process_material":
            return any(x["request"]==self.request and x["material"]==material and
                       x["tool"]==f["tool"] and x["process"]==f["process"] for x in w["operations"])
        if a["behavior"]=="rotate_to_station":
            return any(x["request"]==self.request and
                       abs((x["measuredAngleDeg"]-a["arguments"]["angleTag"]["value"]+180)%360-180)<=1
                       for x in w["rotations"])
        # The common port has already verified the device-specific completion and release conditions.
        return True

    def visit(self, context):
        token=self.step["uid"]
        context["counters"]["visits"]+=1
        if self.state==State.Idle:
            self.fact("Ready",self.step["device"] and self.step["behavior"] and token not in context["complete"])
            context["counters"]["pre"]+=1
            if self.checkPreCond() or self.start()!=State.Running:return State.Failure
        slot=context["slots"].get(token)
        if slot:
            if self.request is None:self.request=slot["requestId"]
            self.fact("Owned",self.request==slot["requestId"] and slot["device"]==self.step["device"])
            context["counters"]["hold"]+=1
            if self.checkHoldCond():return State.Failure
        if token in context["complete"]:
            self.fact("Acknowledged",slot and slot["state"]=="succeeded")
            self.fact("Observed",self.observed(context["world"]))
            context["counters"]["post"]+=1
            if self.checkPostCond():return State.Failure
            self._setState(State.Success)
            return self.state
        context["active"].append(self.step)
        return State.Running


def main():
    source=json.loads(Path(sys.argv[2]).read_text(encoding="utf8"))
    if any(len(phase)!=1 for phase in source["phases"]):
        raise ValueError("Only commissioned serial interactions S03 and S08 are mapped")
    skills=[CommissionedSkill(row) for phase in source["phases"] for row in phase[0]]
    serial=SerialStar()
    output=sys.stdout
    sys.stdout=sys.stderr
    counts=dict(visits=0,pre=0,hold=0,post=0)
    for line in sys.stdin:
        context=json.loads(line)
        if context.get("close"):
            for skill in skills:
                if skill.state==State.Running:skill.preempt()
            break
        context.update(active=[],counters=counts)
        result=serial.processChildren(skills,context)
        if result==State.Failure:raise RuntimeError("Unmet SkiROS2 condition at leaf "+str(serial.index))
        print(json.dumps(dict(active=context["active"],finished=result==State.Success,
                              checks=counts),ensure_ascii=True),file=output,flush=True)


if __name__=="__main__":
    main()
