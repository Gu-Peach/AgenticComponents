"""研究点二的命令行入口。stage1、stage2 和 both 负责规划，prepare 重建观测，verify 离线核验已归档的双输入实验。"""

import argparse
from pathlib import Path
import sys

# 允许从仓库任意工作目录启动 main.py，并从同一份源码加载两阶段模块。
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from paired_experiment import SCENES, add_run_options, run_experiment
from project_paths import ALGORITHM, DATASET, SOURCE
from stage1 import experiment
from stage1 import process_experiment as steps
from stage1.process_steps import GROUPS


def main(argv=None):
    """默认读取 v10 工步归档。单独求点、全量对照与历史路线复算分别保留自己的协议。"""
    parser = argparse.ArgumentParser(description="设备路线规划与工艺点求解")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND", required=True)
    run_dir = ALGORITHM / "runs" / "paired"
    for stage, description in (
        ("stage1", "从订单与场景观测推理有先后依赖的工步和物流路线"),
        ("stage2", "从冻结的工步归档求解工艺落点，可单独指定结果目录"),
        ("both", "依次运行两个阶段"),
    ):
        command = commands.add_parser(stage, help=description, description=description)
        command.set_defaults(stage=stage)
        add_run_options(command, None)
        if stage == "stage2":
            command.add_argument("--run", type=Path, help="输入工步归档，默认使用 v10")
            command.add_argument("--geometry-only", action="store_true", help="只求解和冻结候选")
        command.set_defaults(variants=None)
        command.add_argument("--method", choices=(steps.METHOD, *experiment.METHODS), help="默认使用工步 DAG")
        command.add_argument(
            "--ablation", choices=("A", *GROUPS), help="工步消融组，默认 E；A 使用运输链基线"
        )
        command.add_argument(
            "--skill", choices=experiment.CHAIN_SKILLS, help="运输链实验的提示词版本，默认 guided"
        )
        command.add_argument("--pilot", action="store_true", help="在本方法的试点场景运行")
        command.add_argument(
            "--goals-only", action="store_true", help="单测工步方法的第一轮订单解析并留存原答"
        )
        command.add_argument("--retry-transport", action="store_true", help="仅复试没有收到正文的传输失败")
        command.add_argument("--control-from", type=Path, help="只复用先前实验中请求完全相同的模型原答")
        command.add_argument("--historical", action="store_true", help="按旧协议重建双输入实验")

    compare = commands.add_parser("stage2-benchmark", help="冻结工步后运行四种方法的几何求解、独立回放及报告")
    compare.add_argument("--run", type=Path, default=steps.ROOT)
    compare.add_argument("--out", type=Path, default=steps.ROOT.with_name("stage2-geometry-v3"))
    compare.add_argument("--workers", type=int, default=4)
    compare.add_argument("--phase", choices=("all", "plan", "replay", "report", "check"), default="all")
    prepare = commands.add_parser("prepare", help="从 GLB 重建单个场景的数据集观测")
    selection = prepare.add_mutually_exclusive_group()
    selection.add_argument("--scene", choices=SCENES, default="S01")
    selection.add_argument("--all", action="store_true", help="重建 S01–S18 的统一编号数据集")
    prepare.add_argument("--output", type=Path, help="默认写入该场景的数据集目录")
    needs = commands.add_parser("stage2-needs", help="从已归档的工步和批次记录提取第二阶段几何校验需求")
    needs.add_argument("--run", type=Path, default=steps.ROOT, help="含 protocol.json 的阶段一工步实验目录")
    needs.add_argument(
        "--out", type=Path, help="需求清单输出目录，默认在阶段一目录旁新建同名的 -stage2-needs 目录"
    )
    verify = commands.add_parser("verify", help="从冻结快照核验所选实验")
    latest = next(
        (
            root
            for root in (
                steps.ROOT,
                steps.ROOT.with_name(steps.ROOT.name + "-pilot"),
                experiment.ROOT,
                experiment.PREVIOUS_NAMED_ROOT,
                experiment.PREVIOUS_TYPED_ROOT,
            )
            if (root / "protocol.json").is_file()
        ),
        experiment.PREVIOUS_ROOT,
    )
    verify.add_argument("--out", type=Path, default=latest)
    report = commands.add_parser("report", help="按实验协议从归档模型回答复核工步或运输链并重建图册")
    report.add_argument("--out", type=Path, default=latest)
    report.add_argument("--expected", type=Path, help="使用工作台源实例名的链路对照表，默认复用该实验的登记")
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        parser.print_help()
        return
    args = parser.parse_args(argv)
    if getattr(args, "goals_only", False) and (
        args.command != "stage1"
        or args.method not in (None, steps.METHOD)
        or args.skill
        or args.historical
        or args.ablation in ("A", "B", "C")
    ):
        parser.error("--goals-only 可用于 stage1 的 D、E、E-no-images 组")

    if args.command == "stage2-benchmark":
        from stage2.benchmark import run

        run(args.run, args.out, args.phase, args.workers)
    elif (
        args.command == "stage2"
        and args.method in (None, steps.METHOD)
        and not (args.historical or args.skill or args.ablation == "A")
        and (
            args.run
            or not args.out
            or not (args.out / "protocol.json").exists()
            or experiment.read_json(args.out / "protocol.json").get("schema_version") == steps.VERSION
        )
    ):
        from stage2.planner import plan_steps

        # 兼容旧命令只用 --out 指到上游归档，默认另建同级输出，避免污染已冻结工步。
        prior = args.out if not args.run and args.out and (args.out / "protocol.json").is_file() else None
        root = (args.run or prior or steps.ROOT).resolve()
        steps.check_freeze(root, experiment.read_json(root / "protocol.json"))
        output = ((None if prior else args.out) or root.with_name(root.name + "-geometry")).resolve()
        if output == root or root in output.parents or (output / "protocol.json").exists():
            parser.error("请给独立求点指定单独的输出目录。全矩阵使用 stage2-benchmark")
        variants = args.variants or ("deterministic",)
        for sid in steps.PILOT_SCENES if args.pilot else args.scenes:
            for variant in variants:
                status = plan_steps(
                    root, sid, variant, output / sid / variant / "stage2", replay=not args.geometry_only
                )
                if status.get("candidate_sha256"):
                    from stage2.map_views import single_submission

                    single_submission(output / sid / variant / "stage2", sid, status, not args.geometry_only)
                print(sid, variant, status, flush=True)
    elif args.command == "stage2-needs":
        from stage2.requirements import write_inventory

        root = args.run.resolve()
        output = args.out or root.with_name(root.name + "-stage2-needs")
        path = write_inventory(root, output.resolve())
        print(f"第二阶段校验需求已写入 {path}")
    elif args.command == "prepare":
        from stage1.prepare_scene import prepare as prepare_scene, prepare_all

        if args.all:
            prepare_all(args.output or DATASET.parent)
        else:
            prepare_scene(args.output or DATASET.parent / args.scene, SOURCE.parent / args.scene)
    elif args.command == "verify":
        root = args.out.resolve()
        protocol = experiment.read_json(root / "protocol.json")
        if protocol.get("schema_version") == steps.VERSION:
            steps.check_freeze(root, protocol)
            rows = steps.assess(root, protocol, verify=True)
        elif protocol.get("schema_version", "").startswith("transport-chain-experiment/"):
            from stage1.chain_assessment import verify as verify_chains

            _, rows = verify_chains(root)
        else:
            from paired_report import audit_archive

            _, _, rows = audit_archive(root)
        print(f"已核验 {len(rows)} 组实验：{args.out.resolve()}")
    elif args.command == "report":
        from stage1.chain_assessment import reassess

        root = args.out.resolve()
        with experiment.writer(root):
            protocol = experiment.read_json(root / "protocol.json")
            if protocol.get("schema_version") == steps.VERSION:
                if args.expected:
                    parser.error("工步评测使用本次冻结的工艺 IR")
                steps.check_freeze(root, protocol)
                rows = steps.assess(root, protocol, verify=True)
                from stage1.step_report import render

                render(root, rows)
            else:
                reassess(root, args.expected)
        print(f"已生成结果图册 {root/'index.html'}")
    else:
        existing = {}
        if args.out and (args.out / "protocol.json").is_file():
            existing = experiment.read_json(args.out / "protocol.json")
        if not args.method:
            legacy = (
                args.skill
                or args.historical
                or args.ablation == "A"
                or existing.get("schema_version", "").startswith("transport-chain-experiment/")
            )
            if existing.get("schema_version", "").startswith("work-area-experiment/") and not legacy:
                args.method = "work-areas"
            else:
                args.method = experiment.CHAIN_METHOD if legacy else steps.METHOD
        if args.method == steps.METHOD:
            if args.historical or args.skill or args.ablation == "A":
                parser.error("工步方法使用目标解析与编排两份技能；运输链基线请使用 --method transport-chains")
            args.ablation = args.ablation or existing.get("group", "E")
            args.variants = args.variants or ("deterministic",)
            suffix = ("-" + args.ablation if args.ablation != "E" else "") + ("-pilot" if args.pilot else "")
            args.out = args.out or steps.ROOT.with_name(steps.ROOT.name + suffix)
            steps.run(args, parser)
            return
        if args.ablation and (args.ablation != "A" or args.method != experiment.CHAIN_METHOD):
            parser.error("此消融组选用工步方法")
        modern = args.method == experiment.CHAIN_METHOD and not args.historical
        if args.skill and not modern:
            parser.error("--skill 仅适用于使用当前数据集的运输链方法")
        args.variants = args.variants or (("deterministic",) if modern else tuple(experiment.TASK_FILES))
        chain_root = experiment.ORIGINAL_ROOT if args.skill == "original" else experiment.ROOT
        args.out = args.out or (
            run_dir
            if args.historical
            else chain_root if modern else experiment.RESULTS / "stage1-work-areas-type-ids-v2"
        )
        if args.historical:
            run_experiment(args, parser)
        else:
            experiment.run(args, parser)


if __name__ == "__main__":
    main()
