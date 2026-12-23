"""v2 entry point. Cell protocol fragments are generated from frozen facts.
Never import the B0 tree, any reference DSL, existing model answers or expected outcomes."""

import json
from ac3.core import require
from ac3.generation.prompts import normalized_order
from ac3.generation.tree import emit, walk
from . import cells, assembly, transport


def network(x):
    require(not x.blocked, "No generation for a blocked upstream input")
    if x.env.get("stations") and x.env.get("groups"):
        return assembly.pipeline(x)
    if x.ops("handoff"):
        return cells.handoff(x)
    if x.ops("retrieve") and x.ops("process_machine"):
        return transport.cutting(x)
    if x.ops("store") and x.ops("lift"):
        return cells.warehouse(x)
    if x.ops("tool_take"):
        return assembly.bench(x)
    if x.ops("index") and x.ops("human_transfer"):
        return cells.indexed(x)
    if x.env.get("dispatch_order"):
        return cells.tend(x)
    if x.push:
        return transport.pushing(x)
    if x.env.get("sides"):
        return transport.layered(x)
    if x.env.get("lanes"):
        return transport.paired_lanes(x)
    if x.ops("assemble"):
        return assembly.welding(x)
    if x.pallets:
        return cells.carriers(x)
    raise ValueError("Unsupported execution capabilities")


def messages(x, g):
    system = """你负责编排制造工步。请返回单个JSON对象，包含 waves 和可选策略表给出的每个键，不返回说明。
waves 是包含若干阶段的二维数组。阶段按顺序执行，阶段内同一列表中的工步并发并全部汇合。
只填写实际工步 id，每个恰好出现一次。after 中的前驱必须在更早的阶段。同名非空 join 组必须并发。
不要重写或拆开动作。每个块内部的技能参数、循环及单次交接由工具绑定。独立支路尽量并行，保留先来先出。
策略项必须从各自列表选一个字符串。clearance 表示逐件 item 或整盘汇合后 carrier 退回。
stop 表示每次物理交付后追加显式停带 explicit，或使用设备已确认的停稳状态 observed。
station_priority 表示多个工位同拍申请资源时优先上料 load 或卸料 unload。仅当表中提供该键时才可填写。
若高效完成且满足必要条件，优先选择减少动作数的方式。无策略项时仅给 waves。"""
    return [
        {"role": "system", "content": system},
        {
            "role": "user",
            "content": json.dumps(
                {"订单": normalized_order(x), "工步": g.describe(), "策略": g.choices},
                ensure_ascii=False,
                separators=(",", ":"),
            ),
        },
    ]


def canonical(x, tree):
    """Compare operator and parameter semantics, ignoring source IDs or redundant seq nesting."""
    k = tree["kind"]
    if k == "invoke":
        return [tree[a] for a in ("device", "behavior", "args", "fields")]
    nodes = [canonical(x, t) for t in tree.get("children", [])]
    if k == "seq":
        flat = []
        for n in nodes:
            if n[0] == "seq":
                flat.extend(n[1])
            else:
                flat.append(n)
        return ["seq", flat] if len(flat) > 1 else flat[0]
    if k == "repeat":
        return ["repeat", tree["over"], tree["bind"], tree["limit"], nodes]
    return [k, nodes]


def decode(x, proposal, g=None, *, constrained=True):
    g = g or network(x)
    tree, audit = g.lower(x, proposal, constrained=constrained)
    # Before any compilation, confirm a closed set of instance-specific finite skills.
    for a, _ in walk(tree):
        if a["kind"] == "invoke":
            require(a["behavior"] in x.devices[a["device"]]["skills"], "Unpublished action")
    text = emit(x.scene, g.head, tree)
    require(text == emit(x.scene, g.head, tree), "Unstable lowering")
    return text, tree, audit
