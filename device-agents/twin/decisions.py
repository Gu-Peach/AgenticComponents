"""Deterministic rehearsal only. The production graph lives in reasoning.py."""


def choose(rows, policy):
    if policy != "rules":
        raise ValueError("禁止模型决策静默退回离线规则")
    ready = [v for v in rows if v["ready"]]
    first = min(ready or rows, key=lambda r: (r["rank"], r["index"]))
    return {
        "winner": first["id"] if ready else "",
        "reason": first["reason"] or "离线排错，按优先级与就绪顺序选择",
    }
