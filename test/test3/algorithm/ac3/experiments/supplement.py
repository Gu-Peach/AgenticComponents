"""Additional tests, kept separate from the initial protocol.

B1e supplies independent syntax demonstrations on fictional objects. H retries
only a structurally invalid choice, without consulting any simulation scores.
"""

from __future__ import annotations
import json
from ac3.core import read, sha, write, require
from ac3.datasets.inputs import source
from ac3.generation.model import ask
from ac3.generation.catalog import extract
from ac3.generation.submit import body_source, store_plan
from ac3.generation.prompts import generation_messages
from .constrained import choices, schedule, messages
from .assess import evaluate
from .repair import process

EXAMPLES = """下面仅演示语法。示例中的对象和数据均是虚构的，禁止在当前任务中复用示例的名称和数值。
示例一，在站完成计量并移动探头：
with repeat('test_lot', over=task.jobs, bind='job', limit=task.job_count):
    with seq('each'):
        invoke('inspect', Gauge, 'measure', subject_id=subject_id(job.material))
        invoke('retract', Probe, 'translate', travel=quantity(0.2, 'm'))
示例二，并发检查及有数量上限的处理：
with par('checks', join='all'):
    invoke('lighting', Lamp, 'light_on')
    with repeat('packs', over=task.pallets, bind='pallet', limit=task.pallet_count):
        with seq('scan_pack'):
            invoke('deliver', Cart, 'go', subject_id=subject_id(pallet.id), target=Cart.scan)
            with repeat('pieces', over=select(pallet.items, category='Z'), bind='item', limit=task.max_items_per_pallet):
                invoke('mark', Marker, 'engrave', payload=payload('Marker.engrave', material=item.material, at=item.source))
每条repeat只包含一条invoke或一个控制块。参数必须严格匹配接口表，空参数的动作无payload。"""


def examples(root, case, index):
    f = source(case)
    x = f.inputs
    head, _, cat, loops = extract(x)
    path = root / "examples" / case / f"{index:02d}"
    dest = path / "result.json"
    if dest.is_file():
        return read(dest)["status"]
    msg = generation_messages(x, head, cat, loops, "B1")
    msg[0]["content"] += "\n" + EXAMPLES
    rec = ask(f"examples/{case}/{index}", msg, path / "model", limit=32768)
    result = dict(case=case, trial=index, model=rec["model"], request=rec["n"], input=sha(x.raw()))
    try:
        code = body_source(x, head, rec["parsed"])
    except (ValueError, TypeError, KeyError) as e:
        result.update(passed=False, status="invalid_output", error=str(e)[:150])
    else:
        write(path / "process.py", code)
        r, _ = evaluate(f, path, code)
        result.update(
            source=sha(code), status=r["status"], stage=r["stage"], key=r["key"], passed=r["complete"]
        )
    write(dest, result)
    return result["status"]


def retry(root, case, index):
    path = root / "constrained" / case / f"{index:02d}"
    before = read(path / "decision.json")
    require(before["status"] == "invalid_output", "Only invalid choices may be retried")
    f = source(case)
    x = f.inputs
    dest = path / "retry"
    if (dest / "result.json").exists():
        return read(dest / "result.json")["status"]
    opt = before["options"]
    msg = messages(x, opt)
    msg[1]["content"] += json.dumps(
        dict(
            上次输出=before["proposal"],
            错误=before["error"],
            合法字段=list(opt),
            修复="必须恰好提供合法字段中的键，不要添加无关设备。priority必须且仅包含可选项里列出的设备，逐字保留，顺序可调。",
        ),
        ensure_ascii=False,
    )
    resp = ask(f"repair-policy/{case}/{index}", msg, dest / "model", limit=768)
    prop = resp.get("parsed")
    result = dict(case=case, trial=index, proposal=prop, request=resp["n"])
    try:
        head, tree = schedule(x, prop, opt)
    except (TypeError, KeyError, ValueError) as e:
        result.update(passed=False, status="invalid_output", error=str(e))
    else:
        code = store_plan(x, dest, tree, head)
        write(dest / "process.py", code)
        score, _ = evaluate(f, dest, code)
        result.update(
            source=sha(code),
            unchanged=sha(code) == before["baseline"],
            passed=score["complete"],
            status=score["status"],
            key=score["key"],
        )
    write(dest / "result.json", result)
    return result["status"]


def run_extra(root, cases, *, online=False, workers=3, repeats=3):
    require(online, "Explicit --online required")
    queue = [
        (r["case"], r["trial"], "retry")
        for f in sorted(root.glob("constrained/*/*/decision.json"))
        if (r := read(f))["status"] == "invalid_output" and r["case"] in cases
    ]
    queue.extend((s, i, "B1e") for s in cases for i in range(1, repeats + 1))
    process(
        queue,
        lambda item: (retry if item[2] == "retry" else examples)(root, *item[:2]),
        workers,
        root / "extra-errors.json",
    )
