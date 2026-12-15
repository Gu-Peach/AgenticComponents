"""按物料和工位建立可组合的工步候选。选择与验证之间只传递已登记的编号。"""

from collections import Counter

from .routing import Network, require, path_cost
from .search import fact


def assignments(columns, compatible, *, limit=3):
    """先联合约束选起点、执行者和端点，再取成本最小的 k 组，避免按单列截断。"""
    valid = []

    def visit(index, partial, cost):
        if index == len(columns):
            valid.append((cost, partial))
            valid.sort(key=lambda item: item[0])
            del valid[limit:]
            return
        for path in sorted(columns[index], key=path_cost):
            total = cost + path_cost(path)
            if len(valid) == limit and total >= valid[-1][0]:
                break
            if compatible(partial, path):
                visit(index + 1, partial + [path], total)

    visit(0, [], 0)
    return [p for _, p in valid]


def route_owners(net, path):
    seq = []
    for e in path:
        if e.get("positioning_only"):
            continue
        owners = e.get("device_path") or [
            net.owner(e["from_loc"]),
            e["actor"],
            e.get("partner"),
            net.owner(e["to_loc"]),
        ]
        for key in dict.fromkeys(owners):
            if not key or net.kind(key) in ("workpiece", "workpiece_carrier"):
                continue
            if not seq or seq[-1] != key:
                seq.append(key)
    return seq


class WorkOrder:
    """一个可复用的有向工步模板。拥有同一资源绑定的多列方案用 variant 共同选择。"""

    def __init__(self, sag, intent, *, lane=0, period=1, aggregate=False):
        self.net = Network(sag)
        self.sag = sag
        self.intent = intent
        self.product = intent["product"]
        self.ops = set(intent["operations"])
        self.rules = intent["rules"]
        self.lots = intent["lots"]
        self.total = intent["batches"]["count"]
        self.lane, self.period = lane, period
        self.aggregate = aggregate
        self.repeats = len(range(lane, self.total, period)) if self.total else None
        self.initial = Counter()
        self.goals = []
        self.transitions = {}
        self.paths = {}
        self.facts = {}
        self.tasks = {}
        self.parallel = []
        self.conditions = {}
        self.sources = []
        self.inventory_sets = {}
        self.constraints = {
            "ordering": [],
            "concurrency": [],
            "distinct_targets": [],
            "same_origin_slot": "return_slot" in self.ops,
            "stops_per_batch": self.rules.get("stops"),
        }
        self.choice_count = 0
        self.trace = {}
        for ref, c in sag["carriers"].items():
            for item in c["instances"]:
                for b in item["bindings"]:
                    self.initial["on_carrier", b["prototype_ref"] + "#" + b["category"], ref] += 1
                if item["load_state"] == "empty":
                    self.initial["carrier_empty", ref, ""] = 1

    def target(self, lot):
        return self.intent["destinations"].get(lot)

    def quantity(self, lot):
        return self.intent["lot_catalog"].get(lot, {}).get("quantity", 1)

    def intake(self, lot, n=1, point=None):
        """库存绑定到来源或样件上料位置。任务要求的来料量和观测到的在场件分别记账。"""
        ref = lot.split("#")[0]
        origin = point or self.net.origin(lot)
        matches = [i for i in self.sag["initial"][ref] if i["location"] == origin]
        require(matches, f"{lot} 缺少初态来源 {origin}")
        basis = matches[0]["basis"]
        material = self.sag["materials"].get(ref, {})
        limit = material.get("finite_supply")
        if limit is not None:
            require(
                n * (1 if self.aggregate else self.repeats or 1) <= limit, f"{lot} 需求超过有限供料 {limit}"
            )
        if basis == "source_product":
            actor = self.net.owner(origin)
            edge = self.net.local(actor, "source", origin, evidence="published_product")
            before = fact("supply", lot, origin)
            self.initial[tuple(before)] += n
            return origin, [
                {
                    **edge,
                    "subject": lot,
                    "units": n,
                    "requires": [before],
                    "consume": [before],
                    "effects": [fact("at", lot, origin)],
                }
            ]
        if material.get("initial_count") is not None and not material.get("prefab"):
            require(n <= material["initial_count"], f"{lot} 现场实物数量不足")
        if basis == "sample_support_candidate":
            require(material.get("prefab") and self.total is not None, f"缺少 {lot} 的进料数量")
            self.sources.append(
                {
                    "lot": lot,
                    "point": origin,
                    "units": n if self.aggregate else n * self.repeats,
                    "basis": "order_intake",
                    "note": "订单指定来料量，模型样件仅提供初始支承位置",
                }
            )
        self.initial["at", lot, origin] += n
        if self.net.locs[origin]["role"] == "fixed_carrier":
            self.initial["stopped_at", lot, origin] = 1
        return origin, []

    def step(
        self,
        meaning,
        paths,
        *,
        after=(),
        group=None,
        repeat="per_batch",
        predicate=None,
        claims=(),
        target=None,
    ):
        """把同一业务要求的不同路径保留在菜单中，登记每条路径真正产生的目标事实。"""
        require(paths and all(paths), f"缺少 {meaning} 的可执行候选")
        sid = f"s{len(self.tasks)+1}"
        gid = f"g{len(self.goals)+1}"
        goal_facts = []
        options = []
        paths_ids = []
        subject = paths[0][-1]["subject"]
        units = paths[0][-1]["units"]
        for index, path in enumerate(paths, 1):
            ids = []
            require(all(t["subject"] == subject for t in path), f"{meaning} 混用了多个载荷")
            final = path[-1]
            require(final["units"] == units, f"{meaning} 的候选批量不一致")
            effect = next(
                (
                    f
                    for f in reversed(final["effects"])
                    if (not predicate or f[0] == predicate) and f[1] == subject
                ),
                None,
            )
            require(effect, f"{meaning} 缺少目标效果 {predicate}")
            if effect not in goal_facts:
                goal_facts.append(effect)
            for t in path:
                tid = f"t{len(self.transitions)+1}"
                self.transitions[tid] = {**t, "id": tid}
                ids.append(tid)
            paths_ids.append(ids)
            self.choice_count += 1
            options.append(
                {
                    "id": f"p{self.choice_count}",
                    "transition_ids": ids,
                    "variant": index,
                    "devices": route_owners(self.net, path),
                    "from": path[0]["from_loc"],
                    "to": final["to_loc"],
                    "actions": list(dict.fromkeys(t["op"] for t in path)),
                    "cost": round(path_cost(path), 3),
                }
            )
        ref, _, category = subject.partition("#")
        self.goals.append(
            {
                "id": gid,
                "predicate": predicate or goal_facts[0][0],
                "subject": {"ref": ref, "category": category or None, "count_per_batch": units},
                "target": target,
                "required_devices": [],
                "required_actors": [],
                "notes": meaning,
                "scope": repeat,
            }
        )
        self.facts[gid] = goal_facts
        self.paths[gid] = paths_ids
        self.tasks[sid] = {
            "id": sid,
            "goal": gid,
            "subject": subject,
            "name": meaning,
            "quantity": units,
            "after": list(dict.fromkeys(s for s in after if s)),
            "choices": options,
            "claims": list(claims),
            "choice_group": group,
            "repeat": repeat,
        }
        return sid

    def one(self, meaning, path, **kwargs):
        return self.step(meaning, [path], **kwargs)

    def concurrent(self, steps):
        require(len(steps) >= 2 and len(set(steps)) == len(steps), "并行作业需要不同工步")
        self.parallel.append({"steps": steps, "reason": "订单并行要求"})

    def finish(self):
        require(self.goals, "缺少已实例化目标")
        self.trace.update(
            lane=self.lane, period=self.period, repeat_count=self.repeats, aggregate=self.aggregate
        )
        parsed = {
            "batches": {**self.intent["batches"], "count": 1 if self.aggregate else self.repeats},
            "goals": self.goals,
            "constraints": self.constraints,
            "unresolved": self.intent["unresolved"],
        }
        candidates = {
            "transitions": self.transitions,
            "goal_paths": self.paths,
            "goal_facts": self.facts,
            "obligations": self.tasks,
            "parallel_groups": self.parallel,
            "initial": [{"fact": list(f), "count": n} for f, n in sorted(self.initial.items())],
            "inventory_sets": self.inventory_sets,
            "intake": self.sources,
            "execution": self.trace,
        }
        return {"goals": parsed, "candidates": candidates}
