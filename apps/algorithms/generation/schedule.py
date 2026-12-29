"""Compare proposed waves with the parallel branches actually compiled into the DSL."""

from itertools import combinations
from algorithms.contracts import require


def explain(body, index, control):
    forks, shared = [], []
    branches, invoked = set(), set()

    def visit(node):
        kind = node["kind"]
        if kind == "invoke":
            key = node["id"]
            require(key in index and key not in invoked, "MAPPING", "控制树中的调用标识缺失或重复")
            invoked.add(key)
            ids = set(index[key]["stepIds"])
            if len(ids) > 1:
                shared.append({"scan": key, "steps": sorted(ids)})
            return ids
        if kind == "repeat":
            return visit(node["body"])
        require(kind in ("seq", "par"), "CONTROL", "未登记的控制流节点")
        groups = [visit(child) for child in node["children"]]
        if kind == "par":
            require(node["join"] == "all", "CONTROL", "并行段必须等待全部分支完成")
            forks.append({"id": node["id"], "join": node["join"], "lanes": [sorted(row) for row in groups]})
            for a, b in combinations(groups, 2):
                branches.update(tuple(sorted((i, j))) for i in a for j in b if i != j)
        return set().union(*groups)

    seen = visit(body)
    require(
        invoked == set(index) and seen == {i for wave in control["waves"] for i in wave},
        "MAPPING",
        "编译调度未覆盖所有工步和动作",
    )
    requested = {tuple(sorted(pair)) for row in control["waves"] for pair in combinations(row, 2)}
    return {
        "schema": "dispatch-review/1",
        "parallelRegions": forks,
        "sharedActions": shared,
        "proposedTogether": sorted(requested),
        "separateLanes": sorted(branches),
        "sameWaveWithoutSeparateLanes": sorted(requested - branches),
        "otherLanePairs": sorted(branches - requested),
        "interpretation": "静态并行分支只表示允许重叠。有限循环、互锁和资源仲裁决定实际执行时刻，重叠时间按物理回执核对。",
    }
