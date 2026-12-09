"""研究点二的命令行入口。stage1、stage2 和 both 负责规划，prepare 重建观测，verify 离线核验已归档的双输入实验。"""
import argparse
from pathlib import Path
import sys

# 允许从仓库任意工作目录启动 main.py，并从同一份源码加载两阶段模块。
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from paired_experiment import OUTPUT, SCENES, add_run_options, run_experiment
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
        command.add_argument("--method", choices=experiment.METHODS, default="work-areas")
        command.add_argument("--pilot", action="store_true", help="执行三场四订单、两种方法的配对试点")
        command.add_argument("--retry-transport", action="store_true", help="仅复试没有收到正文的传输失败")
        command.add_argument("--control-from", type=Path, help="复用先前试点完全相同的路线基线首答")
        command.add_argument("--historical", action="store_true", help="按旧协议重建双输入实验")

    prepare = commands.add_parser("prepare", help="从 GLB 重建单个场景的数据集观测")
    prepare.add_argument("--scene", choices=SCENES, default="S01")
    prepare.add_argument("--output", type=Path, help="默认写入该场景的数据集目录")
    verify = commands.add_parser("verify", help="只读核验完整的 18 场景双输入实验归档")
    verify.add_argument("--out", type=Path, default=OUTPUT, help="默认核验已发布的 results-input-comparison")
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        parser.print_help()
        return
    args = parser.parse_args(argv)

    if args.command == "prepare":
        from stage1.prepare_scene import prepare as prepare_scene
        prepare_scene(args.output or DATASET.parent / args.scene, SOURCE.parent / args.scene)
    elif args.command == "verify":
        from paired_report import audit_archive
        _, _, rows = audit_archive(args.out.resolve())
        print(f"已核验 {len(rows)} 组实验：{args.out.resolve()}")
    else:
        args.out = args.out or (run_dir if args.historical else experiment.ROOT)
        if args.historical:
            run_experiment(args, parser)
        else:
            experiment.run(args,parser)


if __name__ == "__main__":
    main()
