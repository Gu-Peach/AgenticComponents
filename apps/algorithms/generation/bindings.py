"""Trace emitted actions to their physical transfers. An index scan can move several groups."""

from algorithms.contracts import require


def bind(node, **selector):
    """Select an exact transfer for a repeated, auxiliary or composite action."""
    node.targets = (selector,)
    return node


def advance_table(node, before, after):
    # A single turn advances all fixtures in the previous beat except those unloaded.
    node.targets = tuple(
        {"from_loc": source, "to_loc": target}
        for source, part in before.items()
        for target, current in after.items()
        if current == part and source != target
    )
    require(node.targets, "MAPPING", "分度没有对应的工件转移")
    return node


class Bindings:
    def __init__(self, network):
        self.rows = [(s["id"], t) for s in network.steps for t in s["transitions"]]
        self.previous = {}
        self.covered = set()

    def select(self, node, who):
        if node.support or (
            not node.targets and node.behavior in {"stop_conveying", "release_material", "grip", "release"}
        ):
            hits = self.previous.get(who)
            require(hits, "MAPPING", f"{who} 的辅助动作缺少主工步")
            return hits
        hits = []
        for selector in node.targets or ({},):
            keys = {"actor": who, "behavior_id": node.behavior, **selector}
            matching = [(sid, t) for sid, t in self.rows if all(t.get(k) == v for k, v in keys.items())]
            if len(matching) > 1 and node.ref:
                by_target = [p for p in matching if p[1]["to_loc"] == node.ref]
                if by_target:
                    matching = by_target
            if len(matching) > 1 and node.origin:
                by_source = [
                    p
                    for p in matching
                    if p[1]["from_loc"] == node.origin or node.origin in p[1].get("variants", [])
                ]
                if by_source:
                    matching = by_source
            require(
                len(matching) == 1,
                "MAPPING",
                f"{who}.{node.behavior} 无法唯一匹配工步 · {node.origin} → {node.ref} · {selector}",
            )
            hits.append(matching[0])
        self.previous[who] = hits
        self.covered.update(t["id"] for _, t in hits)
        return hits

    def verify(self):
        missing = [t["id"] for _, t in self.rows if t["id"] not in self.covered]
        require(not missing, "MAPPING", "控制树缺少工艺转移 · " + "、".join(missing))
