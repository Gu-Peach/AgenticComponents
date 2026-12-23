"""Supplemental protocol H: constrain scheduling before decoding, do not overwrite M.

The same typed cell adapters as B0 supply precedence, loop scopes and mandatory
service actions. A language model may rank independent lanes and choose among
declared alternative discharge/withdrawal policies. If there is no freedom the
compiler emits the one schedule without consuming a model call. We report
model participation and equality with B0 for every candidate.
"""

from __future__ import annotations
from copy import deepcopy
import json
import time
from ac3.core import read, write, sha, require
from ac3.datasets.inputs import source
from ac3.generation.model import ask
from ac3.generation.prompts import normalized_order
from ac3.generation.planner import synthesize, rule
from ac3.generation.tree import assign_ids, walk
from ac3.generation.submit import store_plan
from .assess import evaluate
from .repair import process


def choices(x, body):
    # A shared, simultaneously accessible unloading station can be cleared once
    # after the fork joins. Multiple stations cannot share that clearance.
    shared = (
        len(x.locations) == 1
        and len(x.ops("unload_slot")) > 1
        and len({t["device"] for t in x.ops("unload_slot")}) > 1
        and not x.ops("process_machine")
    )
    options = {}
    if shared:
        options["withdraw"] = ["item", "pallet"]
        options["stop"] = [True, False]
        options["parallel"] = [True, False]
    # Different assemblies may proceed in parallel while ordered admission on a
    # shared transport/robot remains a fixed part of the station contract.
    if x.profile not in ("parallel-machine-tending@1", "parallel-pallet-loading@1"):
        forks = []
        for node, _ in walk(body):
            if node["kind"] == "par":
                lanes = []
                for child in node["children"]:
                    lanes.append(sorted({n["device"] for n, _ in walk(child) if n["kind"] == "invoke"}))
                if len({dev for group in lanes for dev in group}) == sum(map(len, lanes)):
                    forks.append(lanes)
        if forks:
            options["priority"] = sorted({dev for fork in forks for group in fork for dev in group})
    return options


def schedule(x, proposal, options):
    require(isinstance(proposal, dict) and set(proposal) == set(options), "Unknown decision set")
    for name, domain in options.items():
        if name == "priority":
            require(
                isinstance(proposal[name], list) and sorted(proposal[name]) == domain,
                "Invalid station priority",
            )
        else:
            require(
                proposal[name] in domain and type(proposal[name]) is type(domain[0]), "Invalid decision"
            )
    head, root = synthesize(x, proposal)
    priority = proposal.get("priority", [])
    if priority:
        for node, _ in walk(root):
            if node["kind"] != "par":
                continue
            owners = [
                {a["device"] for a, _ in walk(c) if a["kind"] == "invoke"} for c in node["children"]
            ]
            if sum(map(len, owners)) != len(set.union(*owners)):
                continue

            def rank(c):
                return min(
                    (
                        priority.index(a["device"])
                        for a, _ in walk(c)
                        if a["kind"] == "invoke" and a["device"] in priority
                    ),
                    default=len(priority),
                )

            node["children"].sort(key=rank)
    return head, assign_ids(root)


def messages(x, options):
    description = """你是生产工艺控制程序的受约束调度器。设备分工、强制动作、数据依赖、技能参数及循环已由工具约束。
仅针对可选项生成JSON决策对象，每个键恰选一项。不得增删字段或解释。
priority要求返回所列全部设备名的无重复排列，靠前设备所在无冲突分支优先提出请求，不影响工步的全成功汇合。
可选withdraw若存在，item表示逐件退臂，pallet表示同盘各分支清空后每臂退一次。
stop若存在，表示每次已验证到位并实际交付后是否追加显式停带。parallel若存在，表示同盘独立分拣是否采用并发。
以满足任务和减少无效动作及节拍为目标，优先保留并发。"""
    return [
        dict(role="system", content=description),
        dict(
            role="user",
            content=json.dumps(
                dict(
                    订单=normalized_order(x),
                    工步=[[s["id"], s["name"], s["after"]] for s in x.steps],
                    职责=[
                        [o["step"], o["device"], o["behavior"], o["units"]]
                        for o in x.operations
                        if o["op"] not in ("source", "convey", "seam_transfer", "source_feed")
                    ],
                    可选项=options,
                ),
                ensure_ascii=False,
            ),
        ),
    ]


def candidate(root, case, i, online):
    f = source(case)
    x = f.inputs
    dest = root / "constrained" / case / f"{i:02d}"
    if (dest / "decision.json").exists():
        r = read(dest / "decision.json")
        require(r["input"] == sha(x.raw()), "Changed H case")
        return r["status"]
    started = time.monotonic()
    head, base = synthesize(x)
    options = choices(x, base)
    r = dict(
        case=case,
        input=sha(x.raw()),
        options=options,
        trial=i,
        used_model=bool(options),
        baseline=sha(rule(x)),
        protocol="supplement-H1",
    )
    proposal = {}
    if options:
        require(online, "Use --online for H scheduling")
        resp = ask(f"constrained/{case}/{i}", messages(x, options), dest / "model", limit=768)
        proposal = resp.get("parsed")
        r.update(request=resp["n"], usage=resp["usage"])
    r["proposal"] = proposal
    try:
        head, tree = schedule(x, proposal, options)
    except (ValueError, KeyError, TypeError) as e:
        r.update(status="invalid_output", error=str(e), passed=False)
    else:
        code = store_plan(x, dest, tree, head)
        write(dest / "process.py", code)
        r.update(source=sha(code), unchanged=sha(code) == r["baseline"])
        score, _ = evaluate(f, dest, code)
        r.update(key=score["key"], passed=score["complete"], status=score["status"])
    r.update(seconds=time.monotonic() - started)
    write(dest / "decision.json", r)
    return r["status"]


def launch_h(root, cases, *, repeats=3, online=False, workers=3):
    tasks = []
    for case in cases:
        x = source(case).inputs
        if x.blocked:
            continue
        active = choices(x, synthesize(x)[1])
        for i in range(1, (repeats if active else 1) + 1):
            tasks.append((case, i, "H"))
    process(
        tasks, lambda t: candidate(root, t[0], t[1], online), workers, root / "constrained-errors.json"
    )
