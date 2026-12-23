"""Causal scheduling on named finite work blocks. No previous program is an input."""

from __future__ import annotations
from collections import Counter
from dataclasses import dataclass, field
from copy import deepcopy
from ac3.core import require, sha
from ac3.generation.tree import par, seq, loop, assign_ids, emit, walk


@dataclass
class Work:
    key: str
    label: str
    block: dict
    after: tuple[str, ...]
    group: str = ""
    scope: str = "once"

    @property
    def owners(self):
        return sorted({v["device"] for v, _ in walk(self.block) if v["kind"] == "invoke"})


@dataclass
class Network:
    head: dict
    nodes: dict[str, Work] = field(default_factory=dict)
    outer: tuple = ()
    choices: dict = field(default_factory=dict)
    clearance: dict = field(default_factory=dict)
    optional_stops: set = field(default_factory=set)
    transport_ids: list = field(default_factory=list)

    def add(self, key, label, actions, after=(), group="", scope="once"):
        require(key not in self.nodes, "Block collision " + key)
        body = seq(*actions) if isinstance(actions, list) else actions
        self.nodes[key] = Work(key, label, body, tuple(dict.fromkeys(after)), group, scope)
        return key

    def describe(self):
        return [
            {
                "id": k,
                "purpose": v.label,
                "scope": v.scope,
                "after": sorted(v.after),
                "join": v.group or None,
                "owners": v.owners,
            }
            for k, v in self.nodes.items()
        ]

    def legal_batches(self):
        sets = {}
        for k, v in self.nodes.items():
            sets.setdefault(v.group or "@" + k, []).append(k)
        names = {k: g for g, keys in sets.items() for k in keys}
        deps = {}
        for g, keys in sets.items():
            deps[g] = {names[p] for k in keys for p in self.nodes[k].after}
            require(g not in deps[g], "Dependent lanes forced to run in parallel")
        return sets, deps

    def default(self):
        return {"waves": [[k] for k in self.nodes], **{k: v[0] for k, v in self.choices.items()}}

    def schedule(self, proposal, constrained=True):
        """Respect proposed wave order whenever legal. Never invent a missing block."""
        require(isinstance(proposal, dict) and isinstance(proposal.get("waves"), list), "Missing waves")
        waves = [w if isinstance(w, list) else [w] for w in proposal["waves"]]
        require(all(w and all(isinstance(j, str) for j in w) for w in waves), "Invalid block type")
        flat = [j for w in waves for j in w]
        missing = sorted(set(self.nodes) - set(flat))
        extra = sorted(set(flat) - set(self.nodes))
        repeated = sorted(k for k, v in Counter(flat).items() if v > 1)
        require(
            not any((missing, extra, repeated)),
            f"Cover missing={missing}, extra={extra}, duplicate={repeated}",
        )
        for k, domain in self.choices.items():
            require(
                k in proposal and proposal[k] in domain and type(proposal[k]) is type(domain[0]),
                "Bad policy " + k,
            )
        require(not set(proposal) - set(self.choices) - {"waves"}, "Undeclared scheduling option")
        rank = {k: i for i, k in enumerate(flat)}
        level = {k: i for i, w in enumerate(waves) for k in w}
        if not constrained:
            return waves, []
        sets, deps = self.legal_batches()
        remaining = list(sets)
        done = set()
        result = []
        while remaining:
            enabled = [g for g in remaining if deps[g] <= done]
            require(enabled, "Cycle in work graph")
            enabled.sort(key=lambda g: min(rank[k] for k in sets[g]))
            pivot = min(level[k] for k in sets[enabled[0]])
            selected = []
            used = set()
            for g in enabled:
                if min(level[k] for k in sets[g]) != pivot:
                    continue
                owners = {o for k in sets[g] for o in self.nodes[k].owners}
                if not owners & used:
                    selected.append(g)
                    used.update(owners)
            result.append(sorted([k for g in selected for k in sets[g]], key=rank.get))
            for g in selected:
                done.add(g)
                remaining.remove(g)
        changes = []
        for k, v in self.nodes.items():
            for p in v.after:
                if level[p] >= level[k]:
                    changes.append(["precedence", p, k])
        for g, keys in sets.items():
            if len({level[k] for k in keys}) > 1:
                changes.append(["overlap", g])
        if result != waves and not changes:
            changes.append(["resource_order"])
        return result, changes

    def lower(self, x, proposal, *, constrained=True):
        waves, changes = self.schedule(proposal, constrained)
        parts = []
        delayed = []
        for wave in waves:
            current = []
            for key in wave:
                n = deepcopy(self.nodes[key].block)
                if proposal.get("station_priority") == "unload":
                    for branch, _ in walk(n):
                        if branch.get("station_wave"):
                            branch["children"].reverse()
                if key in self.clearance:
                    body = n["children"][0]["children"]
                    deferred = proposal.get("clearance") == "carrier"
                    if deferred:
                        moved = [v for v in body if v["reason"] == "arm_clear"]
                        require(len(moved) == 1, "Expected one release obligation")
                        delayed.extend(moved)
                    body[:] = [
                        v
                        for v in body
                        if not (deferred and v["reason"] == "arm_clear")
                        and not (
                            key in self.optional_stops
                            and proposal.get("stop") == "observed"
                            and v["behavior"] == "stop_conveying"
                        )
                    ]
                if key in self.transport_ids and delayed:
                    parts.append(par(*delayed))
                    delayed = []
                current.append(n)
            parts.append(par(*current))
        if delayed:
            parts.append(par(*delayed))
        # Inline a straight-line block at the same level; preserve all fork and loop boundaries.
        tree = seq(*(n for p in parts for n in (p["children"] if p["kind"] == "seq" else [p])))
        if self.outer:
            tree = loop(*self.outer, tree)
        tree = assign_ids(tree)
        return tree, dict(
            proposal=proposal,
            execution=waves,
            projected=bool(changes),
            constraints=changes,
            graph=self.describe(),
            outer=self.outer,
            decisions=self.choices,
            source=sha(emit(x.scene, self.head, tree)),
        )
