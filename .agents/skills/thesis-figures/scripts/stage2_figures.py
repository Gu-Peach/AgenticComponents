"""离线生成第三章的求解代价三线表和首次联合通过率配对点图。"""

import argparse
import math
from pathlib import Path

import matplotlib as mpl
from matplotlib.figure import Figure

from plot_export import WIDTH, export
from stage2_data import METHODS, SCOPES, TIMES, read_archive


def cost_table(rows):
    figure = Figure(figsize=(WIDTH, 44 / 25.4))
    axis = figure.add_axes((0, 0, 1, 1), xlim=(0, 100), ylim=(0, 6))
    axis.set_axis_off()
    ink = mpl.rcParams["text.color"]
    for y, weight in ((5.88, 1), (4, 0.55), (0.12, 1)):
        axis.hlines(y, 0.3, 99.7, color=ink, linewidth=weight)
    centers = (4.5, 14, 24.5, 35.5, 46.5, 57, 67.5, 80, 93.5)

    def label(x, y, text):
        axis.text(x, y, text, ha="center", va="center", linespacing=1.3)

    for i, title in ((0, "方法"), (1, "运行\n次数"), (7, "平均逆解\n初值数"), (8, "平均\n扫掠对数")):
        label(centers[i], 4.93, title)
    label(30, 5.38, "求解时间 (s)")
    label(57, 5.38, "限时内几何可行率 (%)")
    for x, title in zip(centers[2:7], ["中位数", "P95", *[f"{s} s" for s in TIMES]]):
        label(x, 4.48, title)
    for i, method in enumerate(METHODS):
        r = rows[method]
        fields = [method, r["运行次数"], f'{r["总求解中位 (s)"]:.3f}', f'{r["总求解 P95 (s)"]:.3f}',
                  *[f'{100 * r[f"{s} 秒内几何可行率"]:.1f}' for s in TIMES],
                  f'{r["平均逆解初值数"]:,.1f}', f'{r["平均扫掠对"]:,.1f}']
        for x, value in zip(centers, fields):
            label(x, 3.52 - i * 0.965, value)
    return figure


def paired_plot(groups):
    figure = Figure(figsize=(WIDTH, 99 / 25.4))
    axis = figure.add_axes((0.265, 0.145, 0.485, 0.77))
    blue, ink = mpl.rcParams["axes.prop_cycle"].by_key()["color"][:2]
    grey = mpl.rcParams["grid.color"]
    minimum = min(100 * r[k] for g in groups.values() for r in g.values()
                  for k in ("accepted", "scene_accepted"))
    start = max(0, math.floor(minimum / 10) * 10 - 10)
    interval = 10 if start >= 40 else 20
    start -= start % interval
    axis.set_xticks(range(start, 101, interval))
    axis.set_xlim(start, 100)
    axis.set_xlabel("首次联合通过率 (%)")
    axis.set_ylim(13.7, -0.7)
    axis.set_yticks([])
    axis.grid(axis="x")
    axis.spines["left"].set_visible(False)
    transform = axis.get_yaxis_transform()

    def label(x, y, text, **kwargs):
        axis.text(x, y, text, transform=transform, va="center", ha="center", **kwargs)

    # 右侧数字列同时充当图例。同值时实心菱形居于空心圆内。
    markers = (dict(marker="o", markersize=6.4, markerfacecolor="white", markeredgewidth=1.1, color=blue),
               dict(marker="D", markersize=2.9, color=ink))
    for x, title, marker in zip((1.115, 1.365), ("配置等权", "父场景等权"), markers):
        axis.plot(x - 0.105, -1.25, transform=transform, clip_on=False, **marker)
        label(x + 0.019, -1.25, title, color=marker["color"])
    for index, (scope, title) in enumerate(SCOPES.items()):
        top = index * 5
        sample = groups[scope][METHODS[0]]
        label(-0.377, top + 1.5, f"{title}\n{sample['cells']} 个配置\n{sample['scenes']} 个场景",
              linespacing=1.45)
        if index:
            axis.plot([-0.53, 1.49], [top - 1] * 2, transform=transform, color=grey,
                      linewidth=0.6, clip_on=False)
        for j, method in enumerate(METHODS):
            row = groups[scope][method]
            rates = [100 * row[k] for k in ("accepted", "scene_accepted")]
            y = top + j
            label(-0.095, y, method)
            axis.plot(rates, [y, y], color=ink, linewidth=0.75)
            for rate, x, marker in zip(rates, (1.115, 1.365), markers):
                axis.plot(rate, y, clip_on=False, **marker)
                label(x, y, f"{rate:.1f}", color=marker["color"])
    return figure


def generate(folder, out):
    stats = read_archive(folder)
    sources = (Path(__file__), Path(__file__).with_name("stage2_data.py"))

    def plots():
        return {"search-costs": cost_table(stats["search"]), "first-pass": paired_plot(stats["first_pass"])}

    export(out, stats, sources, plots, inputs={key: folder / key for key in stats["sha256"]})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="含 protocol.json 的第二阶段实验归档目录")
    parser.add_argument("--out", type=Path, required=True, help="新输出目录，已有目录不会被覆盖")
    args = parser.parse_args()
    try:
        generate(args.input, args.out)
    except (ValueError, OSError, KeyError, TypeError, UserWarning) as exc:
        parser.error(f"无法生成图表，检查实验归档、字体和输出路径。{exc}")
    print(args.out / "manifest.json")
