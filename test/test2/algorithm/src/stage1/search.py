"""从目标终点沿可供性图入边搜索，实例化批内载荷和隐含前置，模型只能看到筛选出的转移。"""

from collections import defaultdict
from heapq import heappop, heappush
from itertools import count

from artifact_io import fingerprint


def fact(kind, subject, place=""):
    return [kind, subject, place]


def movement(edge, subject, units, *, op=None, requires=(), effects=(), consume=None):
    a, b = edge["from_loc"], edge["to_loc"]
    before = fact("at", subject, a)
    return {
        **edge,
        "op": op or edge["op"],
        "subject": subject,
        "units": units,
        "requires": [before, *requires],
        "effects": [fact("at", subject, b), *effects],
        "consume": ([before] if a != b else []) if consume is None else consume,
    }


def process_kind(value):
    text = (value or "").lower()
    for kind, words in {
        "cut": ("cut", "切"),
        "fasten": ("fasten", "tighten", "紧固", "加固"),
        "weld": ("weld", "焊"),
        "wrap": ("wrap", "缠膜"),
        "press": ("press", "压装"),
        "machine": ("machine", "machin", "车削", "机床", "加工"),
    }.items():
        if any(w in text for w in words):
            return kind
    return text


class Search:
    """一份订单的动态实例化。SAG 的几何边跨订单复用，初态计数与目标保持独立。"""

    def __init__(self, sag, parsed, k=3, *, batch_cost=True):
        self.sag, self.goals, self.k = sag, parsed, k
        self.batch_cost = batch_cost
        self.locs, self.devices = sag["locations"], sag["devices"]
        self.initial = {}
        self.slots = {}
        self.docks = {}
        self.transitions = {}
        self.ids = {}
        self.arrivals = defaultdict(list)
        self.part_sources = defaultdict(list)
        self.paths = {}
        self.implicit = {}
        self.goal_facts = {}
        self.work_docks = defaultdict(set)
        self.edges = sag["edges"]
        self.incoming = defaultdict(list)
        self.rack_stores = {e["to_loc"]: e for e in self.edges if e["op"] == "store"}
        self.rack_releases = defaultdict(list)
        for e in self.edges:
            if e["op"] == "retrieve":
                self.rack_releases[e["to_loc"]].append(e)
            if e["from_loc"] != e["to_loc"]:
                self.incoming[e["to_loc"]].append(e)
        self.quantities = defaultdict(int)
        for g in parsed["goals"]:
            self.quantities[self.subject(g)] = max(
                self.quantities[self.subject(g)], g["subject"]["count_per_batch"]
            )
        for carrier, c in sag["carriers"].items():
            self.slots[carrier] = c["slots"]
            for item in c["instances"]:
                for b in item["bindings"]:
                    key = self.match_subject(b["prototype_ref"], b["category"])
                    self.remember(fact("on_carrier", key, carrier), 1, add=True)
                if item["load_state"] == "empty":
                    self.remember(fact("carrier_empty", carrier), 1)
        for key in [*sag["materials"], *sag["carriers"]]:
            subjects = [s for s in self.quantities if s.split("#")[0] == key] or [key]
            for item in sag["initial"].get(key, []):
                for sub in subjects:
                    units = self.quantities.get(sub) or 1
                    if item["basis"] == "source_product":
                        self.remember(fact("supply", sub, item["location"]), units)
                    else:
                        known = sag["materials"].get(key, {}).get("initial_count")
                        self.remember(fact("at", sub, item["location"]), known or 1)
                        if self.locs[item["location"]]["role"] == "fixed_carrier":
                            self.remember(fact("stopped_at", key, item["location"]), 1)

    def remember(self, f, n, *, add=False):
        key = tuple(f)
        self.initial[key] = (self.initial.get(key, 0) + n) if add else n

    @staticmethod
    def subject(goal):
        s = goal["subject"]
        return s["ref"] + ("#" + s["category"] if s.get("category") else "")

    def match_subject(self, ref, category):
        qualified = ref + "#" + category
        return qualified if qualified in self.quantities else ref

    def edge(self, actor, op, a, b, evidence, **kw):
        return {
            "actor": actor,
            "op": op,
            "behavior_id": self.devices[actor]["ops"][op],
            "from_loc": a,
            "to_loc": b,
            "cost": 0.2,
            "evidence": evidence,
            **kw,
        }

    def roots(self, sub, units):
        ref = sub.split("#")[0]
        roots = []
        for item in self.sag["initial"].get(ref, []):
            p = item["location"]
            if item["basis"] == "source_product":
                who = self.locs[p]["owner"]
                if "source" not in self.devices[who]["ops"]:
                    continue
                e = self.edge(who, "source", p, p, "published_product")
                before = fact("supply", sub, p)
                self.remember(before, self.initial.get(tuple(before), units))
                t = {
                    **e,
                    "subject": sub,
                    "units": units,
                    "requires": [before],
                    "consume": [before],
                    "effects": [fact("at", sub, p)],
                }
                roots.append((p, [t]))
            elif self.initial.get(tuple(fact("at", sub, p)), 0) >= units:
                roots.append((p, []))
        return roots

    def path_cost(self, path):
        """运输一盘只计算一次，逐件搬运按该批需要重复的件数累加。"""
        return sum(t["cost"] * (t["units"] if self.batch_cost else 1) for t in path)

    def rack_release(self, edge, subject, units):
        """按货架实际行为，把在架库存变成可在提货点接走的实物。"""
        cell, pickup = edge["from_loc"], edge["to_loc"]
        stock = fact("stored", subject, cell)
        return {
            **edge,
            "subject": subject,
            "units": units,
            "requires": [stock],
            "consume": [stock],
            "effects": [
                fact("at", subject, pickup),
                fact("released_from_rack", subject, self.locs[cell]["owner"]),
            ],
        }

    def backward(self, sub, units, roots, ends, allowed=None, required=()):
        """反向一致代价搜索，返回 k 条无空间循环的候选；按节点及剩余硬约束保留 k 个前缀。"""
        starts = defaultdict(list)
        for p, path in roots:
            starts[p].append(path)
        if not starts or not ends:
            return []
        heap = []
        serial = count()
        visits = defaultdict(int)
        output = []
        seen = set()

        def covered(path):
            return {
                k
                for e in path
                for k in (
                    e["actor"],
                    e.get("partner"),
                    self.locs[e["from_loc"]]["owner"],
                    self.locs[e["to_loc"]]["owner"],
                )
            }

        for loc, tail in ends:
            heappush(
                heap,
                (
                    self.path_cost(tail),
                    next(serial),
                    loc,
                    [],
                    tail,
                    {loc},
                    frozenset(set(required) - covered(tail)),
                ),
            )
        # 排队完整解，确保不同起点前缀的代价也参与 k 最短排序。
        while heap and len(output) < self.k:
            cost, _, loc, back, tail, visited, needed = heappop(heap)
            if loc is None:
                signature = tuple(
                    (t["op"], t["actor"], t["from_loc"], t["to_loc"], t["subject"]) for t in tail
                )
                if signature not in seen:
                    seen.add(signature)
                    output.append(tail)
                continue
            endkey = (loc, tail[-1]["to_loc"] if tail else "", needed)
            if visits[endkey] >= self.k:
                continue
            visits[endkey] += 1
            for prefix in starts.get(loc, []):
                if needed - covered(prefix):
                    continue
                path = prefix + list(reversed(back)) + tail
                heappush(
                    heap,
                    (cost + self.path_cost(prefix), next(serial), None, [], path, set(), frozenset()),
                )
            for e in self.incoming[loc]:
                if (
                    e["op"] == "place_held"
                    and allowed
                    and "transfer" in allowed
                    and self.sag["materials"].get(sub.split("#")[0], {}).get("grasp_frames", 0) >= 2
                ):
                    for give in self.incoming[e["from_loc"]]:
                        if (
                            give["op"] != "handoff"
                            or give.get("partner") != e["actor"]
                            or give["from_loc"] in visited
                        ):
                            continue
                        held = fact("held", sub, e["actor"])
                        take = movement(give, sub, units)
                        take["effects"] = [held]
                        place = movement(e, sub, units)
                        place["requires"] = [held]
                        place["consume"] = [held]
                        heappush(
                            heap,
                            (
                                cost + self.path_cost([take, place]),
                                next(serial),
                                give["from_loc"],
                                back + [place, take],
                                tail,
                                visited | {e["from_loc"], give["from_loc"]},
                                needed - covered([take, place]),
                            ),
                        )
                if e["op"] in ("place_held", "tool_return") or (
                    allowed is not None and e["op"] not in allowed
                ):
                    continue
                a = e["from_loc"]
                if a in visited:
                    continue
                tr = movement(e, sub, units)
                if e.get("rack_pickup"):
                    release = fact("released_from_rack", sub, self.locs[a]["owner"])
                    tr["requires"].append(release)
                    if self.sag["schema_version"] != "scene-affordances/1":
                        tr["consume"].append(release)
                        # 已有入库目标产生了可用库存时，复用该目标的出库动作。
                        for prefix in starts.get(a, []):
                            if any(release in t["effects"] for t in prefix) and not needed - covered(
                                prefix + [tr]
                            ):
                                path = prefix + [tr] + list(reversed(back)) + tail
                                heappush(
                                    heap,
                                    (
                                        cost + self.path_cost(prefix + [tr]),
                                        next(serial),
                                        None,
                                        [],
                                        path,
                                        set(),
                                        frozenset(),
                                    ),
                                )
                        # 否则从提货点反推至实际存入口，显式补齐入库和放行。
                        for edge in self.rack_releases[a]:
                            cell = edge["from_loc"]
                            if cell in visited or cell not in self.rack_stores:
                                continue
                            put = movement(self.rack_stores[cell], sub, units)
                            put["consume"] = put["requires"].copy()
                            put["effects"] = [fact("stored", sub, cell)]
                            block = [put, self.rack_release(edge, sub, units), tr]
                            heappush(
                                heap,
                                (
                                    cost + self.path_cost(block),
                                    next(serial),
                                    cell,
                                    back + block[::-1],
                                    tail,
                                    visited | {cell, a},
                                    needed - covered(block),
                                ),
                            )
                        continue
                remain = needed - covered([tr])
                heappush(
                    heap,
                    (cost + self.path_cost([tr]), next(serial), a, back + [tr], tail, visited | {a}, remain),
                )
        return output

    def carrier_docks(self, carrier):
        if carrier in self.docks:
            return self.docks[carrier]
        docks = {}
        for p, loc in self.locs.items():
            if tuple(fact("stopped_at", carrier, p)) in self.initial:
                docks[p] = []
                continue
            if loc["role"] != "dock":
                continue
            d = loc["owner"]
            if self.devices[d]["ops"].get("convey") != "transport_to_position":
                continue
            stop = movement(
                self.edge(d, "convey", p, p, "registered_or_surface_dock"),
                carrier,
                1,
                op="dock",
                effects=[fact("stopped_at", carrier, p)],
            )
            paths = self.backward(
                carrier,
                1,
                self.roots(carrier, 1),
                [(p, [stop])],
                {"convey", "seam_transfer", "source_feed", "carry_rail", "lift", "agv_group"},
            )
            if paths:
                docks[p] = paths[0]
        self.docks[carrier] = docks
        return docks

    def unload_roots(self, sub, n):
        roots = []
        for carrier in self.sag["carriers"]:
            on = fact("on_carrier", sub, carrier)
            if self.initial.get(tuple(on), 0) < n:
                continue
            for dock, prefix in self.carrier_docks(carrier).items():
                for e in self.edges:
                    if e["from_loc"] != dock or e["op"] not in ("transfer", "human_transfer"):
                        continue
                    if e["op"] == "transfer" and "unload_slot" not in self.devices[e["actor"]]["ops"]:
                        continue
                    t = {
                        **e,
                        "op": "unload_slot",
                        "subject": sub,
                        "units": n,
                        "requires": [on, fact("stopped_at", carrier, dock)],
                        "consume": [on],
                        "effects": [fact("at", sub, e["to_loc"]), fact("unloaded", sub, carrier)],
                        "carrier": carrier,
                    }
                    roots.append((e["to_loc"], prefix + [t]))
        return roots

    def is_target(self, goal, point):
        target = goal.get("target")
        return target is None or target in (point, self.locs[point]["owner"])

    def make_paths(self, g):
        sub = self.subject(g)
        ref = g["subject"]["ref"]
        n = g["subject"]["count_per_batch"]
        pred = g["predicate"]
        required = set(g["required_actors"] + g["required_devices"])
        mats = self.sag["materials"]
        containers = self.sag["carriers"]
        roots = self.roots(sub, n) + self.unload_roots(sub, n)
        # 之前的加工/装配/储存会改变同批载荷的位置，只有相应状态已产生才可从该处接续。
        if self.arrivals[sub] and pred not in ("tool_returned",):
            roots = list(self.arrivals[sub])
        if self.part_sources[sub] and not self.arrivals[sub]:
            roots = list(self.part_sources[sub])
        ends = []
        completed = []
        if pred in ("delivered", "carrier_exited"):
            if pred == "carrier_exited" and ref not in containers:
                return []
            for p, v in self.locs.items():
                actor = v["owner"]
                if (
                    "deliver_exit" not in self.devices[actor]["ops"]
                    or v["role"] != "exit"
                    or not self.is_target(g, p)
                ):
                    continue
                if not g.get("target") and any(
                    (
                        e["op"] == "seam_transfer"
                        or self.sag["schema_version"] not in ("scene-affordances/1", "scene-affordances/2")
                        and e["op"] in ("carry_rail", "lift", "lift_accept_release", "agv_group")
                    )
                    and e["from_loc"] == p
                    for e in self.edges
                ):
                    continue
                requirement = []
                if pred == "carrier_exited":
                    requirement.append(fact("carrier_empty", ref))
                if ref in containers and pred == "delivered":
                    requirement.extend(
                        fact("loaded", self.subject(other), ref)
                        for other in self.goals["goals"]
                        if other["predicate"] == "loaded" and other.get("target") in (None, ref)
                    )
                    if not requirement:
                        requirement.append(fact("carrier_full", ref))
                final = fact(pred, sub, p)
                e = movement(
                    self.edge(actor, "deliver_exit", p, p, "terminal_exit"),
                    sub,
                    n,
                    requires=requirement,
                    effects=[final],
                    consume=[fact("at", sub, p)],
                )
                e["effects"] = [final]
                ends.append((p, [e]))
            if ref in containers and (
                self.goals["constraints"].get("stops_per_batch")
                or any(k[0] == "on_carrier" and k[2] == ref for k in self.initial)
                or any(o["predicate"] == "loaded" for o in self.goals["goals"])
            ):
                roots = [
                    (p, prefix)
                    for p, prefix in self.carrier_docks(ref).items()
                    if not self.work_docks[ref] or p in self.work_docks[ref]
                ]
        elif pred == "processed":
            kind = process_kind(g.get("process_kind"))
            for e in self.edges:
                if e["op"] not in ("process_machine", "process_tool") or not self.is_target(g, e["to_loc"]):
                    continue
                if kind and kind not in e["process_kinds"]:
                    continue
                if e["op"] == "process_tool" and e["tool_role"] not in self.devices[ref]["interfaces"].get(
                    "process_target", []
                ):
                    continue
                p = e["to_loc"]
                effects = [fact("processed", sub, e["process_kinds"][0])]
                if e["process_kinds"] == ["cut"]:
                    for child, m in mats.items():
                        if m.get("cut_from") == ref:
                            lots = [key for key in self.quantities if key.split("#")[0] == child] or [child]
                            for lot in lots:
                                effects.extend([fact("split_from", lot, sub), fact("at", lot, p)])
                tools = [tool for tool, m in mats.items() if m.get("tool_rack")]
                requested_tools = {
                    x["subject"]["ref"] for x in self.goals["goals"] if x["predicate"] == "tool_returned"
                }
                assembly = [
                    fact("assembled_on", self.subject(x), self.locs[p]["owner"])
                    for x in self.goals["goals"]
                    if x["predicate"] == "assembled" and e["process_kinds"] == ["fasten"]
                ]
                if e["process_kinds"] == ["fasten"] and (tools or requested_tools):
                    for tool in tools:
                        if requested_tools and tool not in requested_tools:
                            continue
                        rack = mats[tool]["tool_rack"]
                        for take in self.edges:
                            if (
                                take["op"] == "tool_take"
                                and take["actor"] == e["actor"]
                                and take["from_loc"] == rack
                            ):
                                held = fact("held", tool, e["actor"])
                                t = movement(take, tool, 1, effects=[held], consume=[fact("at", tool, rack)])
                                t["effects"] = [held]
                                ends.append(
                                    (
                                        p,
                                        [
                                            t,
                                            movement(
                                                e,
                                                sub,
                                                n,
                                                requires=[held, *assembly],
                                                effects=effects + [fact("used", tool, e["actor"])],
                                            ),
                                        ],
                                    )
                                )
                else:
                    ends.append((p, [movement(e, sub, n, requires=assembly, effects=effects)]))
        elif pred == "tool_returned":
            rack = mats.get(ref, {}).get("tool_rack")
            for e in self.edges:
                if e["op"] != "tool_return" or e["to_loc"] != rack or not self.is_target(g, rack):
                    continue
                actor = e["actor"]
                held = fact("held", sub, actor)
                t = {
                    **e,
                    "subject": sub,
                    "units": n,
                    "requires": [held, fact("used", sub, actor)],
                    "consume": [held],
                    "effects": [fact("at", sub, rack), fact(pred, sub, rack)],
                }
                if not required or required <= {actor, self.locs[rack]["owner"]}:
                    completed.append([t])
        elif pred == "stored":
            for e in self.edges:
                if e["op"] == "store" and self.is_target(g, e["to_loc"]):
                    p = e["to_loc"]
                    t = movement(e, sub, n, effects=[fact("stored", sub, p)], consume=[fact("at", sub, p)])
                    t["effects"] = [fact("stored", sub, p)]
                    ends.append((p, [t]))
        elif pred == "assembled":
            for e in self.edges:
                p = e["to_loc"]
                if (
                    e["op"] in ("transfer", "human_transfer")
                    and self.locs[p]["role"] in ("fixture", "station", "dock")
                    and self.is_target(g, p)
                ):
                    if not mats.get(ref, {}).get("mating"):
                        continue
                    t = movement(
                        e,
                        sub,
                        n,
                        op="assemble",
                        effects=[fact(pred, sub, p), fact("assembled_on", sub, self.locs[p]["owner"])],
                    )
                    ends.append((e["from_loc"], [t]))
        elif pred in ("loaded", "returned_to_origin_slot"):
            for carrier, c in containers.items():
                if g.get("target") not in (None, carrier) and g["target"].split(".")[0] != carrier:
                    continue
                slots = [
                    s
                    for s in c["slots"]
                    if s["material_template"] == ref
                    and (not g["subject"].get("category") or s["category"] == g["subject"]["category"])
                ]
                if len(slots) < n:
                    continue
                for dock, prefix in self.carrier_docks(carrier).items():
                    for e in self.edges:
                        if e["to_loc"] != dock or e["op"] not in ("transfer", "human_transfer"):
                            continue
                        lock = fact("stopped_at", carrier, dock)
                        t = movement(
                            e,
                            sub,
                            n,
                            op="load_slot",
                            requires=[lock],
                            consume=[fact("at", sub, e["from_loc"])],
                        )
                        t["carrier"] = carrier
                        t["effects"] = [fact("on_carrier", sub, carrier), fact("loaded", sub, carrier)]
                        if pred == "returned_to_origin_slot":
                            t["requires"].append(fact("unloaded", sub, carrier))
                            t["effects"].append(fact(pred, sub, carrier))
                        # 停盘路径是独立的载具因果前提，可与物料来料并行。
                        ends.append((e["from_loc"], prefix + [t]))
        elif pred == "unloaded":
            for p, path in self.unload_roots(sub, n):
                if self.is_target(g, p) or g.get("target") == path[-1].get("carrier"):
                    if required <= {
                        d
                        for t in path
                        for d in (
                            t["actor"],
                            self.locs[t["from_loc"]]["owner"],
                            self.locs[t["to_loc"]]["owner"],
                        )
                    }:
                        completed.append(path)
        allowed = {
            "convey",
            "seam_transfer",
            "source_feed",
            "transfer",
            "human_transfer",
            "index",
            "carry_rail",
            "lift",
            "lift_accept_release",
            "lift_release",
            "agv_group",
        }
        if ref in containers:
            allowed -= {"transfer", "human_transfer"}
        paths = completed + self.backward(sub, n, roots, ends, allowed, required)
        distinct = any(g["id"] in group for group in self.goals["constraints"].get("distinct_targets", []))
        if distinct and not g.get("target") and ends:
            by_owner = defaultdict(list)
            for p, tail in ends:
                by_owner[self.locs[tail[-1]["to_loc"]]["owner"]].append((p, tail))
            diverse = []
            for group in by_owner.values():
                found = self.backward(sub, n, roots, group, allowed, required)
                if found:
                    diverse.append(found[0])
            diverse.sort(key=self.path_cost)
            return (diverse + [p for p in paths if p not in diverse])[: self.k]
        return sorted(paths, key=self.path_cost)[: self.k]

    def register(self, t):
        key = fingerprint(t)
        if key not in self.ids:
            ident = f"t{len(self.ids)+1}"
            self.ids[key] = ident
            self.transitions[ident] = {**t, "id": ident}
        return self.ids[key]

    def build(self):
        # 同一物料的生产状态优先于交付，回原槽跟在加工后，空盘离场最后。
        order = {
            "unloaded": 0,
            "assembled": 1,
            "processed": 2,
            "stored": 3,
            "loaded": 4,
            "returned_to_origin_slot": 4,
            "tool_returned": 5,
            "delivered": 6,
            "carrier_exited": 7,
        }
        goals = self.goals["goals"]
        pending = sorted(
            goals,
            key=lambda v: (0 if process_kind(v.get("process_kind")) == "cut" else 1, order[v["predicate"]]),
        )
        before = defaultdict(set)
        for e in self.goals["constraints"].get("ordering", []):
            before[e["after"]].add(e["before"])
        while pending:
            g = next((v for v in pending if before[v["id"]] <= self.paths.keys()), None)
            if g is None:
                raise ValueError("订单目标的前序无法解析")
            pending.remove(g)
            gid = g["id"]
            sub = self.subject(g)
            pred = g["predicate"]
            if sub in self.sag["carriers"] and pred in ("loaded", "unloaded"):
                self.paths[gid] = [[]]
                self.goal_facts[gid] = [fact("carrier_empty" if pred == "unloaded" else "carrier_full", sub)]
                continue
            rows = self.make_paths(g)
            # 总成一次性目标也须落实成员的装配。配合成员来自物料契约，先后由订单给定。
            components = self.sag["materials"].get(g["subject"]["ref"], {}).get("components", [])
            explicit = {x["subject"]["ref"] for x in goals if x["predicate"] == "assembled"}
            if pred == "assembled" and set(components) - explicit:
                combined = []
                for path in rows:
                    station = self.locs[path[-1]["to_loc"]]["owner"]
                    alternatives = [[]]
                    for component in sorted(set(components) - explicit):
                        extra = {
                            **g,
                            "subject": {
                                "ref": component,
                                "category": None,
                                "count_per_batch": g["subject"]["count_per_batch"],
                            },
                            "target": station,
                            "required_devices": [],
                            "required_actors": [],
                        }
                        branches = self.make_paths(extra)
                        alternatives = sorted(
                            (a + b for a in alternatives for b in branches),
                            key=self.path_cost,
                        )[: self.k]
                    combined.extend(a + path for a in alternatives)
                rows = sorted(combined, key=self.path_cost)[: self.k]
            self.paths[gid] = []
            witness = []
            for path in rows:
                ids = [self.register(t) for t in path]
                if ids in self.paths[gid]:
                    continue
                self.paths[gid].append(ids)
                last = path[-1]
                facts = [f for f in last["effects"] if f[0] == pred and f[1] == sub]
                witness.extend(f for f in facts if f not in witness)
                if pred in ("assembled", "processed", "unloaded"):
                    p = last["to_loc"]
                    if (p, []) not in self.arrivals[sub]:
                        self.arrivals[sub].append((p, []))
                if pred == "stored":
                    for e in self.edges:
                        if e["op"] == "retrieve" and e["from_loc"] == last["to_loc"]:
                            t = self.rack_release(e, sub, last["units"])
                            self.arrivals[sub].append((e["to_loc"], [t]))
                for f in last["effects"]:
                    if f[0] == "split_from":
                        self.part_sources[f[1]].append((last["to_loc"], []))
                for i, t in zip(ids, path):
                    if t["op"] == "assemble" and (t["to_loc"], []) not in self.arrivals[t["subject"]]:
                        self.arrivals[t["subject"]].append((t["to_loc"], []))
                    for f in t["requires"]:
                        if f[0] == "stopped_at" and t.get("carrier"):
                            self.work_docks[t["carrier"]].add(f[2])
                    if (
                        t["op"] in ("dock", "tool_take", "retrieve", "index")
                        or (t["op"] == "store" and pred != "stored")
                        or (t["op"] == "assemble" and t["subject"] != sub)
                    ):
                        self.implicit.setdefault(i, {"transition_id": i, "op": t["op"], "required_by": []})
                        if gid not in self.implicit[i]["required_by"]:
                            self.implicit[i]["required_by"].append(gid)
            self.goal_facts[gid] = witness
        return {
            "transitions": self.transitions,
            "goal_paths": self.paths,
            "goal_facts": self.goal_facts,
            "implicit_subgoals": list(self.implicit.values()),
            "decision_points": [{"goal": g, "paths": len(p)} for g, p in self.paths.items() if len(p) > 1],
            "initial": [{"fact": list(f), "count": n} for f, n in sorted(self.initial.items())],
        }
