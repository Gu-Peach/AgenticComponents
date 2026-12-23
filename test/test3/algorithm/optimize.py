"""Offline reproduction of the second generation and repair study. Never requests model tokens."""

from __future__ import annotations

import argparse
import json
import re
from zipfile import ZipFile

from ac3.core import WORK, read, write, sha, require
from ac3.datasets.inputs import source, POSITIVES
from ac3.optimize import (
    alignment,
    binding_repair,
    challenge,
    cohort,
    experiments,
    extension,
    repeat,
    validation,
)
from ac3.optimize.common import DELIVERY, check_sources
from ac3.optimize.evidence import verify
from ac3.optimize.planning import decode, network
from ac3.optimize.publish import publish
from ac3.optimize.single import emit_case, repair_one

ARCHIVE_NAMES = re.compile(
    r"study/(?:design/S\d{2}|generation/S\d{2}(?:-low)?/agent/0[123])/(?:prompt|answer|attempt-\d+)\.json"
)


def restore_replies(root, release):
    """Only copy original model records. No historical scores or repaired programs enter the run."""
    require(
        sha(release / "evidence.zip") == read(release / "summary.json")["archive"]["zip_sha256"],
        "Release archive changed",
    )
    count = 0
    with ZipFile(release / "evidence.zip") as z:
        manifest = json.loads(z.read("manifest.json"))
        for key, digest in manifest.items():
            if key != "study/baseline.json" and not ARCHIVE_NAMES.fullmatch(key):
                continue
            p = root / key.removeprefix("study/")
            require(p.resolve().is_relative_to(root.resolve()), "Invalid model path")
            raw = z.read(key)
            require(sha(raw) == digest, "Model archive mismatch")
            if p.exists():
                require(sha(p) == digest, "Different prior response in batch")
            else:
                write(p, raw)
            count += key.endswith("/answer.json")
    require(count == 58, "Incomplete pilot and formal responses")
    return count


def example(sid, trial, release):
    """Compile the selected decision from its archived prompt; use no scores or reference programs."""
    x = source(sid).inputs
    if x.blocked:
        return dict(case=sid, blocked=x.blocked)
    g = network(x)
    with ZipFile(release / "evidence.zip") as z:
        prefix = f"study/generation/{sid}/agent/{trial:02d}/"
        record = json.loads(z.read(prefix + "answer.json"))
        p = json.loads(z.read(prefix + "prompt.json"))
        require(
            sha(p) == record["digest"] and p["messages"] == experiments.request(x, g, trial),
            "Changed public facts or prompt",
        )
    code, tree, report = decode(x, record["parsed"], g)
    dest = WORK / "opt2-example" / sid / f"{trial:02d}"
    write(dest / "tree.json", tree)
    write(dest / "scheduling.json", report)
    write(dest / "process.py", code)
    return dict(
        case=sid, trial=trial, call=record["n"], source=sha(code), output=str(dest), scheduling=report
    )


def main():
    p = argparse.ArgumentParser(description="研究点三第二轮实验复核与离线重算")
    actions = p.add_subparsers(dest="command", required=True)
    check = actions.add_parser("verify", help="核验归档、配对、计分和时序证据")
    check.add_argument("--quick", action="store_true", help="跳过逐帧重新评分")
    demo = actions.add_parser("example", help="从已存回复重新合成一份程序")
    demo.add_argument("case", choices=tuple(POSITIVES) + ("S06",))
    demo.add_argument("--trial", type=int, default=1, choices=(1, 2, 3))
    create = actions.add_parser("emit", help="打印公开提示，传入分组 JSON 时生成控制树与程序")
    create.add_argument("case", choices=tuple(POSITIVES) + ("S06",))
    create.add_argument("--trial", type=int, default=1, choices=(1, 2, 3))
    create.add_argument("--proposal", help="模型的原始分组 JSON 或含 parsed 的应答文件")
    fix = actions.add_parser("repair-one", help="对一份 DSL 做名义验证，失败时最多提交两次修复")
    fix.add_argument("case", choices=tuple(POSITIVES) + ("S06",))
    fix.add_argument("draft")
    fix.add_argument("--policy", choices=("main", "extended"), default="main")
    for cmd, help_text in (
        ("generate", "重算规则、原分组及受约束分组并作批量迁移和独立复验"),
        ("repair", "重算单缺陷、双缺陷、原始自然错误和扩展集"),
        ("all", "顺序运行生成、修复和复核"),
        ("publish", "汇总本地已完成的重算，不覆盖正式结果"),
    ):
        step = actions.add_parser(cmd, help=help_text)
        step.add_argument("--workers", default=4, type=int, choices=range(1, 13))
    args = p.parse_args()
    if args.command == "emit":
        print(json.dumps(emit_case(args.case, args.trial, args.proposal), ensure_ascii=False, indent=2))
        return
    if args.command == "repair-one":
        result = repair_one(args.case, args.draft, args.policy)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if not result.get("passed"):
            raise SystemExit(2)
        return
    if args.command == "verify":
        print(json.dumps(verify(DELIVERY, quick=args.quick), ensure_ascii=False, indent=2))
        return
    if args.command == "example":
        print(json.dumps(example(args.case, args.trial, DELIVERY), ensure_ascii=False, indent=2))
        return
    root = WORK / "opt2-offline"
    target = WORK / "opt2-reproduction"
    restore_replies(root, DELIVERY)
    print("Baseline", check_sources(root), flush=True)
    if args.command in ("generate", "all"):
        experiments.draw(root, online=False, workers=args.workers)
        experiments.evaluate_generation(root, args.workers)
        validation.transfers(root, args.workers)
        repeat.repeat(root, args.workers)
        challenge.study(root, args.workers)
    if args.command in ("repair", "all"):
        cohort.launch_local(root, args.workers)
        extension.execute(root, "v1", args.workers)
        extension.execute(root, "all", args.workers)
        validation.two_faults(root, args.workers)
        binding_repair.study(root, args.workers)
        alignment.study(root, args.workers)
        validation.immutability_checks(root)
    if args.command in ("publish", "all"):
        publish(root, target)
        recorded = read(DELIVERY / "summary.json")
        rebuilt = read(target / "summary.json")
        for key in (
            "generation",
            "repair",
            "scenes",
            "calls",
            "transfer",
            "repeat",
            "recovery",
            "sensitivity",
            "remaining",
            "baseline_hash",
        ):
            require(rebuilt[key] == recorded[key], "Non-reproducing results in " + key)
        print("Reproduced", target, flush=True)


if __name__ == "__main__":
    main()
