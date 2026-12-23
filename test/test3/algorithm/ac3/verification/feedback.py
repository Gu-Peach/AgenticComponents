"""Bounded resampling and regeneration controls. Never include reference or hidden scores."""

from __future__ import annotations

from collections import Counter
import difflib
import json
from ac3.core import read, write, sha, require
from ac3.generation.model import ask
from ac3.generation.catalog import extract, tree_from_answer
from ac3.generation.prompts import generation_messages
from ac3.generation.submit import body_source, store_plan


def feedback_info(method, diagnostics):
    rows = diagnostics["issues"]
    if method == "R1":
        return [e for e in rows if e["code"] in ("PARSE", "COMPILER", "INVALID", "invalid_output")]
    if method in ("R2", "A3"):
        return [
            e
            for e in rows
            if e["code"] in ("PARSE", "COMPILER", "INVALID", "invalid_output", "EXECUTION")
        ]
    if method == "A5":
        return [e for e in rows if e["layer"] != "L3"]
    return rows


def summary(answer):
    return {
        k: answer[k]
        for k in ("digest", "n", "status", "model", "usage", "seconds", "finish")
        if k in answer
    }


def regenerate(x, method, code, diagnostics, folder, tag, prior=None):
    head, _, catalog, loops = extract(x)
    variant = {"R0": "M", "R1": "B1", "R2": "B3", "A4": "M", "R3": "M", "A3": "M", "A5": "M"}[method]
    messages = generation_messages(x, head, catalog, loops, variant)
    if method != "R0":
        reports = feedback_info(method, diagnostics)
        detail = dict(
            候选工艺体="\n".join(code.splitlines()[1:])[:65000] if code else str(prior or "")[:65000],
            可见诊断=reports[:10],
        )
        messages[1][
            "content"
        ] += (
            "\n修复以下候选程序并按系统规定的格式重新生成整份工艺体。仅可改控制流和调用，保持任务不变。"
        )
        messages[1]["content"] += json.dumps(detail, ensure_ascii=False)
    rec = ask(tag, messages, folder / "model", limit=32768)
    try:
        answer = rec["parsed"]
        if variant == "B1":
            patch = body_source(x, head, answer)
        else:
            patch = store_plan(x, folder, tree_from_answer(x, answer, catalog, loops, variant), head)
        return patch, dict(type="resample" if method == "R0" else "regenerate", request=summary(rec))
    except (
        AttributeError,
        KeyError,
        IndexError,
        ValueError,
        TypeError,
        RecursionError,
        SyntaxError,
    ) as exc:
        return "", dict(type="invalid_output", request=summary(rec), error=str(exc)[:350])


def record_change(path, old, new):
    patch = "".join(
        difflib.unified_diff(
            old.splitlines(True), new.splitlines(True), "before/process.py", "after/process.py", n=2
        )
    )
    write(path / "change.diff", patch)
    return sum(
        1
        for line in patch.splitlines()
        if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))
    )
