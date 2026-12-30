"""A SimPy mailbox per instance. Only a verified message satisfies a dependency."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass

import simpy

from .decisions import choose
from .model import ModelError
from .scene import BASE, Refused, read, require
from .skills import propose_action


@dataclass
class Options:
    run_id: str = "local"
    policy: str = "rules"
    client: object = None
    workers: int = 5
    latency_ms: int = 1
    until_ms: int | None = None
    fault: str | None = None
    callback: object = None


@dataclass(frozen=True)
class Message:
    event: int
    run: str
    sender: str
    receiver: str
    proposal: str
    successor: str
    request: int
    subject: str | None


class Agent:
    def __init__(self, sim, name, skills):
        self.sim, self.name = sim, name
        self.skill = skills
        self.inbox = simpy.Store(sim.env)
        self.pending = {}
        self.ready = {}
        self.received = set()
        self.active = None
        self.last_wait = None
        self.duty = {}
        self.state, self.reason = "INITIALIZING", ""
        self.memory = {
            "device": name,
            "skill": skills["type"],
            "finished": [],
            "received": 0,
            "ignored": 0,
            "choices": 0,
        }
        sim.env.process(self.listen())

    def transition(self, state, reason="", step=None):
        if (state, reason) == (self.state, self.reason):
            return
        self.state, self.reason = state, reason
        self.sim.emit(
            "STATE",
            self.name,
            step=step,
            state=state,
            reason=reason,
            held=self.sim.world.held.get(self.name),
        )

    def accept(self, msg):
        sim = self.sim
        record = sim.receipts.get(msg.proposal)
        valid = (
            msg.run == sim.opt.run_id
            and msg.receiver == self.name
            and record
            and record["request"] == msg.request
            and record["device"] == msg.sender
            and record["subject"] == msg.subject
            and msg.successor in sim.links[msg.proposal]
            and sim.plan[msg.successor].device == self.name
        )
        if (
            not valid
            or msg.event in self.received
            or msg.proposal not in self.pending.get(msg.successor, set())
            or msg != sim.unconfirmed.get(msg.event)
        ):
            self.memory["ignored"] += 1
            sim.emit(
                "DUPLICATE" if valid else "STALE",
                self.name,
                step=msg.successor,
                message=msg.event,
                sender=msg.sender,
            )
            return
        self.received.add(msg.event)
        self.memory["received"] += 1
        missing = self.pending[msg.successor]
        missing.remove(msg.proposal)
        if not missing:
            self.ready[msg.successor] = sim.plan[msg.successor]
        sim.unconfirmed.pop(msg.event)
        sim.emit(
            "ACK",
            self.name,
            sender=msg.sender,
            message=msg.event,
            step=msg.successor,
            predecessor=msg.proposal,
            subject=msg.subject,
            request=msg.request,
        )

    def listen(self):
        while True:
            event = yield self.inbox.get()
            if isinstance(event, Message):
                self.accept(event)
            elif event == "TASK_ASSIGN":
                self.ready.update({k: self.sim.plan[k] for k, v in self.pending.items() if not v})
                self.sim.emit("TASK_ACCEPT", self.name, count=len(self.pending))
            if not self.active:
                # Settle other messages at the same SimPy instant before comparing bids.
                yield self.sim.env.timeout(0)
                while self.inbox.items:
                    nxt = yield self.inbox.get()
                    if isinstance(nxt, Message):
                        self.accept(nxt)
                yield from self.dispatch()

    def dispatch(self):
        sim = self.sim
        if not self.pending:
            self.transition("IDLE")
            return
        if not self.ready:
            if self.state != "WAIT_HANDOFF":
                self.transition("WAIT_INPUT", "等待前序回执")
            return
        rows = []
        for key, step in self.ready.items():
            sim.inject_resource_wait(step)
            reason = sim.world.ready(step)
            hazard = sim.world.hazard(step)
            if hazard:
                reason = hazard["reason"]
            busy = sorted(sim.world.resources(step) & sim.locks.keys())
            if busy and not reason:
                reason = "等待资源 " + ",".join(busy)
            rows.append(
                dict(
                    id=key,
                    ready=not reason,
                    reason=reason,
                    hazard=hazard,
                    rank=sim.world.rank(step),
                    index=sim.index[key],
                )
            )
        policy = sim.opt.policy
        call = None
        if sim.crew:
            signature = [(r["id"], r["reason"]) for r in rows]
            if self.last_wait == signature:
                sim.waiting.add(self.name)
                return
            future, scope = sim.crew.choice(self, rows)
            yield sim.env.timeout(0)
            out = future.result()
            reply = out["answer"]
            call = out["callIds"][-1]
            key = (
                propose_action(reply, scope, len(self.memory["finished"]))
                if reply["action"] == "PROPOSE"
                else ""
            )
            sim.crew.record(
                self.name,
                "choose",
                out,
                step=key,
                eligible=scope["eligible"],
                hazard=scope["hazard"],
                options=scope["candidates"],
                evidence=scope["evidenceRefs"],
            )
            self.last_wait = signature if not key else None
        else:
            reply = choose(rows, policy)
            key = reply["winner"]
        if not key and any(r["hazard"] for r in rows):
            problem = next(r for r in rows if r["hazard"])
            sim.world.limit = problem["hazard"]
            sim.emit(
                "DENIED",
                self.name,
                step=problem["id"],
                subject=self.ready[problem["id"]].subject,
                reason=problem["reason"],
                code=sim.world.limit["code"],
            )
            raise Refused(sim.world.limit["code"], problem["reason"])
        if not key:
            sim.waiting.add(self.name)
            reason = reply["reason"]
            self.transition(
                "WAIT_RESOURCE" if reason.startswith("等待资源") else "WAIT_CONDITION", reason
            )
            return
        sim.waiting.discard(self.name)
        step = self.ready[key]
        resources = sim.world.resources(step)
        if resources & sim.locks.keys() or sim.world.ready(step):
            sim.emit("CONFLICT", self.name, step=key, callId=call)
            self.transition("WAIT_RESOURCE", "同一时刻占用已变")
            sim.waiting.add(self.name)
            return
        self.ready.pop(key)
        self.memory["choices"] += 1
        self.active = key
        self.transition("READY", reply["reason"], key)
        sim.emit(
            "PROPOSE",
            self.name,
            step=key,
            policy=policy,
            callId=call,
            reason=reply["reason"],
            candidates=[row["id"] for row in rows if row["ready"]],
        )
        require(not (resources & sim.locks.keys()) and not sim.world.ready(step), f"{key} 提案已失效")
        for resource in resources:
            sim.locks[resource] = key
        sim.env.process(self.execute(step, resources))

    def execute(self, step, resources):
        sim = self.sim
        key = step.key
        sim.next_request += 1
        request = sim.next_request
        self.transition("WAIT_ACCEPT", "已申请", key)
        action = self.skill["operations"][step.op]
        duration = sim.world.duration(step, action["duration_ms"])
        require(math.isfinite(duration) and duration >= 0, f"{key} 运行时间无效")
        duration = max(round(duration), 1)
        try:
            sim.world.begin(step, sim.env.now)
        except Refused as exc:
            sim.emit(
                "DENIED",
                self.name,
                step=key,
                request=request,
                subject=step.subject,
                code=exc.code,
                reason=str(exc),
            )
            for resource in resources:
                del sim.locks[resource]
            self.active = None
            raise
        start = sim.env.now
        self.transition("EXECUTING", action["phase"], key)
        sim.emit(
            "START",
            self.name,
            step=key,
            request=request,
            behavior=step.op,
            subject=step.subject,
            args=step.args,
            duration_ms=duration,
            service=step.service,
            resources=sorted(resources),
            held=sim.world.held.get(self.name),
        )
        yield sim.env.timeout(duration)
        self.transition("VERIFYING", "核对交接与动作结果", key)
        facts = sim.world.commit(step, sim.env.now) or {}
        del self.pending[key]
        for resource in resources:
            del sim.locks[resource]
        self.memory["finished"].append(key)
        self.memory["last"] = {
            "key": key,
            "ms": sim.env.now,
            "request": request,
            "subject": step.subject,
            "result": facts,
        }
        sim.receipts[key] = sim.emit(
            "DONE",
            self.name,
            step=key,
            request=request,
            start_ms=start,
            subject=step.subject,
            behavior=step.op,
            service=step.service,
            args=step.args,
            phase=action["phase"],
            facts=facts,
        )
        self.transition("COMPLETED", "本工步已核实", key)
        if facts.get("waiting_for"):
            self.transition("WAIT_HANDOFF", str(facts["waiting_for"]), key)
        targets = list(
            dict.fromkeys(sim.plan[t].device for t in sim.links[key] if sim.plan[t].device != self.name)
        )
        if sim.crew and targets:
            future = sim.crew.handoff(self, step, sim.receipts[key], targets)
            yield sim.env.timeout(0)
            notice = future.result()
            sim.crew.record(self.name, "notify", notice, step=key, targets=targets)
        for target in sim.links[key]:
            sim.send(step, sim.plan[target], request)
        self.active = None
        for name in sorted(sim.waiting | {self.name}):
            sim.agents[name].inbox.put("RECHECK")
        sim.waiting.clear()


class Simulation:
    def __init__(self, world, plan, options):
        self.world, self.plan, self.opt = world, plan, options
        self.env = simpy.Environment()
        self.records, self.receipts, self.links = [], {}, defaultdict(list)
        self.index = {k: i for i, k in enumerate(plan)}
        self.locks, self.waiting, self.unconfirmed = {}, set(), {}
        self.next_request = self.next_message = 0
        self.fault_sent = False
        self.busy_injected = False
        self.error = None
        self.agents = {}
        self.metrics = Counter()
        skills = {}
        plan.check(world.scene)
        require(options.latency_ms >= 0 and options.policy in ("model", "rules"), "调度参数无效")
        require(options.policy != "model" or options.client is not None, "真实模型未提供")
        for name, kind in world.scene.types.items():
            if kind not in skills:
                folder = BASE / "skills" / kind.replace("_", "-")
                cfg = read(folder / "policy.json")
                require(cfg["type"] == kind and (folder / "SKILL.md").is_file(), f"{kind} 技能未绑定")
                skills[kind] = cfg
            if kind != "workpiece":
                self.agents[name] = Agent(self, name, skills[kind])
        for key, step in plan.items():
            agent = self.agents.get(step.device)
            require(
                agent
                and step.op in agent.skill["operations"]
                and step.service == step.op.startswith("@"),
                f"技能不支持 {step.device}.{step.op}",
            )
            agent.pending[key] = set(step.after)
            for prev in sorted(step.after):
                self.links[prev].append(key)
        self.crew = None
        if options.policy == "model":
            from .crew import Crew

            self.crew = Crew(options.client, self, workers=options.workers)

    def emit(self, kind, device, **detail):
        row = dict(
            seq=len(self.records) + 1,
            run=self.opt.run_id,
            ms=self.env.now,
            kind=kind,
            device=device,
            **detail,
        )
        self.metrics[kind] += 1
        self.records.append(row)
        if self.opt.callback:
            self.opt.callback(row)
        return row

    def send(self, source, target, request):
        self.next_message += 1
        msg = Message(
            self.next_message,
            self.opt.run_id,
            source.device,
            target.device,
            source.key,
            target.key,
            request,
            source.subject,
        )
        self.unconfirmed[msg.event] = msg
        self.emit(
            "ACTION_COMPLETED",
            msg.sender,
            message=msg.event,
            recipient=msg.receiver,
            step=msg.proposal,
            successor=msg.successor,
            subject=msg.subject,
            request=request,
        )
        self.env.process(self.deliver(msg))

    def deliver(self, msg):
        from dataclasses import replace

        yield self.env.timeout(0 if msg.receiver == msg.sender else self.opt.latency_ms)
        inbox = self.agents[msg.receiver].inbox
        if self.opt.fault == "stress" and msg.subject == "M01_04" and msg.receiver == "BufferN1":
            self.emit(
                "DELAY", msg.sender, message=msg.event, subject=msg.subject, until=self.env.now + 22000
            )
            yield self.env.timeout(22000)
        if self.opt.fault and not self.fault_sent and msg.sender != msg.receiver:
            self.fault_sent = True
            if self.opt.fault in ("stale", "stress"):
                inbox.put(replace(msg, run=msg.run + "-previous"))
            if self.opt.fault in ("lost", "stress"):
                self.emit("LOST", msg.sender, message=msg.event)
                yield self.env.timeout(250)
                if msg.event in self.unconfirmed:
                    self.emit("RETRY", msg.sender, message=msg.event)
            if self.opt.fault in ("duplicate", "stress"):
                inbox.put(msg)
        inbox.put(msg)

    def inject_resource_wait(self, step):
        if self.opt.fault == "stress" and step.device == "WrapDeck" and not self.busy_injected:
            self.busy_injected = True
            self.locks[step.device] = "external"
            self.emit("BUSY", step.device, step=step.key, until=self.env.now + 3000)
            self.env.process(self.release_external(step.device))

    def release_external(self, dev):
        yield self.env.timeout(3000)
        require(self.locks.get(dev) == "external", "临时外部占用被覆盖")
        del self.locks[dev]
        self.emit("AVAILABLE", dev)
        self.agents[dev].inbox.put("RECHECK")

    def run(self):
        try:
            if self.crew:
                self.crew.onboard()
            self._simulate()
            if self.crew:
                self.crew.summarize()
        except (ModelError, Refused) as exc:
            self.error = {"code": getattr(exc, "code", "MODEL"), "reason": str(exc)}
            self.emit("STOP", "Supervisor", **self.error)
        finally:
            if self.crew:
                self.crew.close()
        return self

    def _simulate(self):
        for agent in self.agents.values():
            if not self.crew:
                self.emit("TASK_ASSIGN", "Supervisor", recipient=agent.name, count=len(agent.pending))
            agent.inbox.put("TASK_ASSIGN")
        try:
            if self.opt.until_ms is None:
                self.env.run()
            else:
                while self.env.peek() <= self.opt.until_ms:
                    self.env.step()
                if self.env.peek() < math.inf:
                    if self.env.now < self.opt.until_ms:
                        self.env.run(until=self.opt.until_ms)
                    raise Refused("CANCELLED", "达到用户指定仿真时限")
            pending = {a.name: list(a.pending)[:3] for a in self.agents.values() if a.pending}
            if pending or self.unconfirmed or self.locks:
                blocked = {k: self.agents[k].reason for k in pending}
                raise Refused("DEADLOCK", f"事件耗尽，尚有阻塞 {blocked}，未完成 {pending}")
        except Refused as exc:
            self.error = {"code": exc.code, "reason": str(exc)}
            self.emit("STOP", "Supervisor", **self.error)
            for agent in self.agents.values():
                if agent.active or agent.pending:
                    agent.transition(
                        "STOPPED" if exc.code == "CANCELLED" else "BLOCKED", str(exc), agent.active
                    )
        return self

    def memories(self):
        return {
            k: agent.memory
            | dict(
                state=agent.state,
                reason=agent.reason,
                active=agent.active,
                waiting={n: sorted(p) for n, p in agent.pending.items()},
            )
            for k, agent in self.agents.items()
        }
