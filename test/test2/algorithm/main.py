"""研究点二的命令行入口。stage1、stage2 和 both 负责规划，prepare 重建观测，verify 离线核验已归档的双输入实验。"""
import argparse
from pathlib import Path
import sys

# 允许从仓库任意工作目录启动 main.py，并从同一份源码加载两阶段模块。
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from paired_experiment import SCENES, add_run_options, run_experiment
from project_paths import ALGORITHM, DATASET, SOURCE
from stage1 import experiment


def main(argv=None):
    """根据子命令分派任务。单独运行第二阶段时，--out 应指向第一阶段已写入状态和路线的同一个实验目录。"""
    parser = argparse.ArgumentParser(description="设备路线规划与工艺点求解")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND", required=True)
    run_dir = ALGORITHM / "runs" / "paired"
    for stage, description in (
        ("stage1", "按订单与双视图生成设备路线"),
        ("stage2", "读取同一输出目录的阶段一路线，求解工艺点"),
        ("both", "依次运行两个阶段"),
    ):
        command = commands.add_parser(stage, help=description, description=description)
        command.set_defaults(stage=stage)
        add_run_options(command, None)
        command.set_defaults(variants=None)
        command.add_argument("--method", choices=experiment.METHODS, default=experiment.CHAIN_METHOD)
        command.add_argument("--pilot", action="store_true", help="在三个试点场景运行所选方法")
        command.add_argument("--retry-transport", action="store_true", help="仅复试没有收到正文的传输失败")
        command.add_argument("--control-from", type=Path, help="复用先前试点完全相同的路线基线首答")
        command.add_argument("--historical", action="store_true", help="按旧协议重建双输入实验")

    prepare = commands.add_parser("prepare", help="从 GLB 重建单个场景的数据集观测")
    selection = prepare.add_mutually_exclusive_group()
    selection.add_argument("--scene", choices=SCENES, default="S01")
    selection.add_argument("--all", action="store_true", help="重建 S01–S18 的统一编号数据集")
    prepare.add_argument("--output", type=Path, help="默认写入该场景的数据集目录")
    verify = commands.add_parser("verify", help="从冻结快照核验所选实验")
    latest = next((root for root in (experiment.ROOT, experiment.PREVIOUS_TYPED_ROOT)
                   if (root / "protocol.json").is_file()), experiment.PREVIOUS_ROOT)
    verify.add_argument("--out", type=Path, default=latest)
    report = commands.add_parser("report", help="使用归档首答离线复评主支线和挂点，并重建图册")
    report.add_argument("--out", type=Path, default=latest)
    report.add_argument("--expected", type=Path, help="使用工作台源实例名的链路对照表，默认复用该实验的登记")
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        parser.print_help()
        return
    args = parser.parse_args(argv)

    if args.command == "prepare":
        from stage1.prepare_scene import prepare as prepare_scene, prepare_all
        if args.all:
            prepare_all(args.output or DATASET.parent)
        else:
            prepare_scene(args.output or DATASET.parent / args.scene, SOURCE.parent / args.scene)
    elif args.command == "verify":
        root=args.out.resolve()
        protocol=experiment.read_json(root/"protocol.json")
        if protocol.get("schema_version","").startswith("transport-chain-experiment/"):
            from stage1.chain_assessment import verify as verify_chains
            _,rows=verify_chains(root)
        else:
            from paired_report import audit_archive
            _,_,rows=audit_archive(root)
        print(f"已核验 {len(rows)} 组实验：{args.out.resolve()}")
    elif args.command == "report":
        from stage1.chain_assessment import reassess
        root=args.out.resolve()
        with experiment.writer(root):
            reassess(root,args.expected)
        print(f"已生成运输链结果图册 {root/'index.html'}")
    else:
        modern=args.method==experiment.CHAIN_METHOD and not args.historical
        args.variants=args.variants or (("deterministic",) if modern else tuple(experiment.TASK_FILES))
        args.out = args.out or (run_dir if args.historical else experiment.ROOT if modern else
                                experiment.RESULTS / "stage1-work-areas-type-ids-v2")
        if args.historical:
            run_experiment(args, parser)
        else:
            experiment.run(args,parser)


if __name__ == "__main__":
    main()
