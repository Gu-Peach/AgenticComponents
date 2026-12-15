"""按工艺角色检索有向接续；几何边给出候选，取放者与载具仍须在同一工位会合。"""

from collections import defaultdict
from heapq import heappop, heappush
from itertools import count
from math import dist
import re

from .search import fact, movement


class MissingPath(ValueError):
    """场景可供性不足时报告缺失的端点和能力。"""


def require(condition, reason):
    if not condition:
        raise MissingPath(reason)


def path_cost(path):
    return sum(edge["cost"] for edge in path)


def first(paths, reason):
    require(paths, reason)
    return min(paths, key=path_cost)


def role(point):
    return re.sub(r"\d+$", "", point.rsplit(".", 1)[-1]).lower()


def travel(path, lot, n=1):
    return [movement(edge, lot, n) for edge in path]


def terminal(edge, lot, n, predicate, *, requires=()):
    """交付才从当前工位移除实物。停车、回位和在制品仍保留位置与身份。"""
    at = fact("at", lot, edge["from_loc"])
    end = fact(predicate, lot, edge["to_loc"])
    return {
        **edge,
        "subject": lot,
        "units": n,
        "requires": [at, *requires],
        "consume": [at] if predicate in ("delivered", "carrier_exited") else [],
        "effects": [end],
    }


class Network:
    """用起点、目标位置和允许的动作类型作反向一致代价搜索，避免机器人掠过中间设备。"""

    line_ops = ("convey", "seam_transfer", "source_feed")
    shuttle_ops = (*line_ops, "carry_rail")
    gantry_ops = (*shuttle_ops, "lift_accept_release", "lift_release")

    def __init__(self, sag):
        self.sag = sag
        self.devices = sag["devices"]
        self.locs = sag["locations"]
        self.ports = defaultdict(list)
        self.incoming = defaultdict(list)
        self.outgoing = defaultdict(list)
        self.by_op = defaultdict(list)
        for k, v in self.locs.items():
            self.ports[v["owner"]].append(k)
        self.cache = {}
        for edge in sag["edges"]:
            a, b = edge["from_loc"], edge["to_loc"]
            op = edge["op"]
            if op == "carry_rail" and not self.compatible_dock(edge):
                continue
            self.by_op[op].append(edge)
            self.outgoing[a].append(edge)
            self.incoming[b].append(edge)

    def compatible_dock(self, edge):
        actor = edge["actor"]
        a, b = edge["from_loc"], edge["to_loc"]
        if edge["evidence"] != "axis_dock_contact" or self.kind(actor) != "linear_rail":
            return True
        on_axis, other = (a, b) if self.owner(a) == actor else (b, a)
        positions = self.ports[actor]
        point = self.locs[other]["position"]
        gaps = {p: dist(self.locs[p]["position"], point) for p in positions}
        if gaps[on_axis] > min(gaps.values()) + 0.015:
            return False
        if self.owner(a) == actor:
            return self.locs[b]["role"] == "entry" or role(b) in ("receive", "drop")
        if self.locs[a]["role"] == "exit" and any(
            e["op"] == "seam_transfer" and e["from_loc"] == a for e in self.sag["edges"]
        ):
            return False
        return self.locs[a]["role"] == "exit" or role(a) in ("receive", "merge")

    def kind(self, key):
        return self.devices[key]["device_type"]

    def owner(self, loc):
        return self.locs[loc]["owner"]

    def of_type(self, kind):
        return [k for k in self.devices if self.kind(k) == kind]

    def points(self, kind, roles=()):
        return [
            p
            for p, info in self.locs.items()
            if self.kind(info["owner"]) == kind and (not roles or role(p) in roles)
        ]

    def local(self, actor, op, p, *, behavior=None, evidence="published_behavior", **attributes):
        behavior = behavior or self.devices[actor]["ops"].get(op)
        require(behavior in self.devices[actor]["behaviors"], f"{actor} 无可调度的 {op} 行为")
        require(p in self.locs, f"{actor} 缺少工位 {p}")
        return {
            "op": op,
            "actor": actor,
            "behavior_id": behavior,
            "from_loc": p,
            "to_loc": p,
            "cost": 0.2,
            "evidence": evidence,
            **attributes,
        }

    def service(self, actor, op, lot, p, n=1, *, effects=(), requires=(), behavior=None, **extra):
        return movement(
            self.local(actor, op, p, behavior=behavior, **extra), lot, n, requires=requires, effects=effects
        )

    def paths(self, start, end, ops=None, *, k=1):
        ops = tuple(ops or self.line_ops)
        key = start, end, ops, k
        if key in self.cache:
            return self.cache[key]
        result = []
        seq = count()
        heap = [(0, next(seq), end, [], {end})]
        expanded = defaultdict(int)
        while heap and len(result) < k:
            cost, _, v, back, seen = heappop(heap)
            if v == start:
                result.append(back[::-1])
                continue
            if expanded[v] >= k:
                continue
            expanded[v] += 1
            for edge in self.incoming[v]:
                u = edge["from_loc"]
                if u in seen or edge["op"] not in ops:
                    continue
                heappush(heap, (cost + edge["cost"], next(seq), u, back + [edge], seen | {u}))
        self.cache[key] = result
        return result

    def route(self, a, b, ops=None):
        return first(self.paths(a, b, ops), f"无法沿 {ops or self.line_ops} 从 {a} 接续到 {b}")

    def edge(self, a, b, op, owner=None):
        pairs = [
            e
            for e in self.outgoing[a]
            if e["to_loc"] == b and e["op"] == op and (not owner or e["actor"] == owner)
        ]
        require(pairs, f"缺少 {owner or ''} {op} {a} → {b}")
        return min(pairs, key=lambda e: e["cost"])

    def handling(self, a, b, actor=None, kind=None):
        if self.locs[b]["role"] == "exit":
            return []
        choices = [
            e
            for e in self.outgoing[a]
            if e["to_loc"] == b
            and e["op"] in ("transfer", "human_transfer")
            and (not actor or e["actor"] == actor)
            and (not kind or self.kind(e["actor"]) == kind)
        ]
        return sorted(choices, key=lambda e: e["cost"])

    def is_outlet(self, p):
        """自由交付仅选无有效续运的出口。指定出口和有停放要求的订单另行绑定。"""
        if self.locs[p]["role"] != "exit":
            return False
        onward = {"seam_transfer", "carry_rail", "lift_accept_release", "lift", "agv_group"}
        return not any(e["op"] in onward for e in self.outgoing[p])

    def outlets(self, target=None):
        if target:
            target = target + ".exit" if target in self.devices else target
            require(target in self.locs, f"未发布出口 {target}")
            return [target]
        return [p for p in self.locs if self.is_outlet(p)]

    def pickup_paths(self, origin):
        """有专用取料工位时先到取料位。仅无指定工位时使用该输送段的可达端部。"""
        if self.kind(self.owner(origin)) != "conveyor" and not any(
            e["op"] == "source_feed" for e in self.outgoing[origin]
        ):
            return [(origin, [])]
        options = []
        for p in self.points("conveyor", ("pick", "near", "far", "exit")):
            if role(p) == "exit" and not self.is_outlet(p):
                continue
            for path in self.paths(origin, p):
                options.append((p, path))
        named = [x for x in options if role(x[0]) != "exit"]
        return named or options

    def receiving(self, explicit=None):
        """只向接料段入口或具名放料点放料。不要将交付终点当作接料口。"""
        options = []
        for p in self.points("conveyor", ("place", "entry", "drop")):
            belt = self.owner(p)
            if role(p) == "entry" and any(role(x) in ("place", "drop") for x in self.ports[belt]):
                continue
            if self.locs[p]["role"] == "entry" and any(
                e["op"] in ("seam_transfer", "source_feed") for e in self.incoming[p]
            ):
                continue
            for dest in self.outlets(explicit):
                for path in self.paths(p, dest):
                    options.append((p, dest, path))
        return options

    def delivered(self, lot, point, n=1, *, empty=False, requires=()):
        owner = self.owner(point)
        predicate = "carrier_exited" if empty else "delivered"
        return terminal(
            self.local(owner, "deliver_exit", point, evidence="terminal_exit"),
            lot,
            n,
            predicate,
            requires=requires,
        )

    def carriers(self, ref):
        return [a["location"] for a in self.sag["initial"][ref]]

    def origin(self, lot):
        starts = self.carriers(lot.split("#")[0])
        require(len(starts) == 1, f"{lot} 的来料位置需唯一绑定，当前为 {starts}")
        return starts[0]
