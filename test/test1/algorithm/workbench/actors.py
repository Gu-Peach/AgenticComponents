"""Run actual SMACH or py_trees in a child process with deterministic, event-driven I/O.

A leaf has exactly one pending command. Only a status from the previous simulation
frame may complete it. The Python frameworks choose and join the active leaves;
the bridge applies the same 60 Hz hardware protocol as the native controller.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import traceback
from pathlib import Path

BASE=Path(__file__).resolve().parent
DEPS=Path(os.environ.get("AC1_DEPS",BASE/".work"/"deps"))
sys.path[:0]=[str(DEPS/"python"),str(DEPS/"executive_smach/smach")]


class Tree:
    def __init__(self, phases):
        import py_trees as bt
        self.status=bt.common.Status
        self.awaiting={}
        self.done=set()
        owner=self

        class Skill(bt.behaviour.Behaviour):
            def __init__(self,step):
                super().__init__(name=step["name"])
                self.step=step

            def update(self):
                ident=self.step["uid"]
                if ident in owner.done:
                    owner.awaiting.pop(ident,None)
                    return owner.status.SUCCESS
                owner.awaiting[ident]=self.step
                return owner.status.RUNNING

            def terminate(self,new_status):
                if new_status==owner.status.INVALID:owner.awaiting.pop(self.step["uid"],None)

        steps=[]
        for i,phase in enumerate(phases):
            lanes=[bt.composites.Sequence(f"phase{i}-lane{j}",memory=True,children=[Skill(act) for act in lane])
                   for j,lane in enumerate(phase)]
            if len(lanes)==1:steps.append(lanes[0])
            else:steps.append(bt.composites.Parallel(f"join-{i}",bt.common.ParallelPolicy.SuccessOnAll(synchronise=True),lanes))
        self.root=bt.composites.Sequence("production",memory=True,children=steps)
        self.tree=bt.trees.BehaviourTree(self.root)

    def advance(self,completed):
        if not set(completed)<=set(self.awaiting):raise ValueError("Unknown completion token")
        self.done.update(completed)
        self.tree.tick()
        return list(self.awaiting.values()),self.root.status==self.status.SUCCESS

    def close(self):
        if self.root.status==self.status.RUNNING:self.root.stop(self.status.INVALID)


class Machine:
    """Synchronous SMACH with real Concurrence containers. A barrier prevents thread order leaking into ticks."""
    def __init__(self,phases):
        import smach
        quiet=lambda *args,**kw:None
        smach.set_loggers(quiet,quiet,quiet,lambda x:print(x,file=sys.stderr))
        smach.set_shutdown_check(lambda:False)
        self.condition=threading.Condition()
        self.pending={}
        self.done=set()
        self.drained=set()
        self.width=[len(phase) for phase in phases]
        self.ended=False
        self.closing=False
        self.problem=None
        owner=self

        class Skill(smach.State):
            def __init__(self,step,last):
                super().__init__(outcomes=["success","failure"])
                self.step=step
                self.last=last

            def execute(self,userdata):
                with owner.condition:
                    token=self.step["uid"]
                    owner.pending[token]=self.step
                    owner.condition.notify_all()
                    owner.condition.wait_for(lambda:token in owner.done or owner.closing)
                    owner.pending.pop(token,None)
                    if self.last:owner.drained.add((self.step["phase"],self.step["lane"]))
                    owner.condition.notify_all()
                    if owner.closing or self.preempt_requested():
                        self.service_preempt()
                        return "failure"
                    return "success"

        def sequence(steps):
            root=smach.StateMachine(outcomes=["success","failure"])
            with root:
                for k,step in enumerate(steps):
                    last=k+1==len(steps)
                    smach.StateMachine.add("STATE"+str(k),Skill(step,last),transitions={
                        "success":"success" if last else "STATE"+str(k+1),"failure":"failure"})
            return root

        self.root=smach.StateMachine(outcomes=["success","failure"])
        with self.root:
            for i,group in enumerate(phases):
                if len(group)==1:
                    node=sequence(group[0])
                else:
                    names=["LANE"+str(j) for j in range(len(group))]
                    node=smach.Concurrence(outcomes=["success","failure"],default_outcome="failure",
                                           outcome_map={"success":{k:"success" for k in names}})
                    with node:
                        for label,lane in zip(names,group):
                            smach.Concurrence.add(label,sequence(lane))
                smach.StateMachine.add(f"PHASE{i}",node,transitions={
                    "success":"success" if i+1==len(phases) else f"PHASE{i+1}","failure":"failure"})
        self.worker=threading.Thread(target=self.execute,name="native-smach",daemon=True)
        self.worker.start()

    def execute(self):
        try:
            outcome=self.root.execute()
            if outcome!="success" and not self.closing:self.problem="Unexpected termination "+str(outcome)
        except BaseException:
            self.problem=traceback.format_exc()
        finally:
            with self.condition:
                self.ended=True
                self.condition.notify_all()

    def ready(self):
        if self.ended:return True
        if not self.pending or self.done.intersection(self.pending):return False
        phase=next(iter(self.pending.values()))["phase"]
        waiting={s["lane"] for s in self.pending.values() if s["phase"]==phase}
        drained={lane for idx,lane in self.drained if idx==phase}
        return len(waiting|drained)==self.width[phase]

    def advance(self,completed):
        with self.condition:
            if not set(completed)<=set(self.pending):raise ValueError("Unknown completion token")
            self.done.update(completed)
            self.condition.notify_all()
            if not self.condition.wait_for(self.ready,timeout=20):raise RuntimeError("SMACH barrier timeout")
            if self.problem:raise RuntimeError(self.problem)
            return list(self.pending.values()),self.ended

    def close(self):
        with self.condition:
            self.closing=True
            self.condition.notify_all()
        self.worker.join(5)
        if self.worker.is_alive():raise RuntimeError("SMACH did not release worker")


def main():
    source=sys.stdin
    output=sys.stdout
    sys.stdout=sys.stderr
    phases=json.loads(Path(sys.argv[2]).read_text(encoding="utf8"))["phases"]
    actor=(Machine if sys.argv[1].startswith("B1") else Tree)(phases)
    try:
        for line in source:
            msg=json.loads(line)
            if msg.get("close"):break
            active,finished=actor.advance(msg["complete"])
            ordered=sorted(active,key=lambda x:(x["phase"],x["lane"]))
            print(json.dumps({"active":ordered,"finished":finished},ensure_ascii=True),file=output,flush=True)
    finally:
        actor.close()


if __name__=="__main__":
    main()
