"""Publication figures generated from measured paired outcomes. The audit itself needs no plotting dependency."""

from __future__ import annotations

import os
from pathlib import Path
from common import WORK, load

os.environ.setdefault("MPLCONFIGDIR", str(WORK / "mpl-cache"))
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Patch

DARK = "#17354a"
TEAL = "#08796f"
BLUE = "#396c9a"
ORANGE = "#ad552d"
GREY = "#dce5ec"
MUTED = "#506778"


def figure(out, study):
    font = Path(os.environ.get("AC1_CJK_FONT", "C:/Windows/Fonts/msyh.ttc"))
    bold = font.with_name("msyhbd.ttc")
    if not bold.exists():
        bold = font
    normal = FontProperties(fname=font)
    heavy = FontProperties(fname=bold)
    plt.rcParams.update(
        {
            "svg.fonttype": "path",
            "svg.hashsalt": "ac1-closed-loop",
            "axes.unicode_minus": False,
            "text.color": DARK,
            "font.size": 11,
        }
    )
    order = ["M0", "M", "B1", "B1+", "B2", "B2+"]
    totals = study["totals"]
    lookup = {(x["scene"], x["case"], x["method"]): x for x in study["primary"]}
    fig = plt.figure(figsize=(12.8, 6.5), facecolor="white")
    fig.text(0.038, 0.937, "程序缺陷的直接识别与错误交付", fontproperties=heavy, fontsize=20)
    fig.text(
        0.038,
        0.877,
        "同一组 24 个程序缺陷，按用例计数。右图只显示实际发生错交的两个输入，每项只取一次结果。",
        fontproperties=normal,
        fontsize=11,
        color=MUTED,
    )
    left, right = [
        fig.add_axes(bounds) for bounds in ((0.103, 0.222, 0.435, 0.477), (0.642, 0.222, 0.312, 0.477))
    ]
    for axis, xmax, ticks in [(left, 24, [0, 6, 12, 18, 24]), (right, 13, [0, 3, 6, 9, 13])]:
        axis.set_xlim(0, xmax + 0.04)
        axis.set_ylim(5.55, -0.55)
        axis.set_xticks(ticks)
        axis.set_yticks(range(6), order)
        axis.grid(axis="x", color="#e1e9ee", zorder=-1, lw=0.75)
        axis.set_axisbelow(True)
        axis.spines[:].set_visible(False)
        axis.tick_params(length=0, pad=8, colors=MUTED, labelsize=10)
        for label in axis.get_yticklabels():
            label.set_color(DARK)
            label.set_fontweight("semibold")
    fig.text(0.055, 0.796, "A   直接识别的缺陷数", fontproperties=heavy, fontsize=14)
    fig.text(0.595, 0.796, "B   未加工即出线的件数", fontproperties=heavy, fontsize=14)
    for i, k in enumerate(order):
        stat = totals[k]
        values = [stat["static"], stat["early"] - stat["static"], stat["guarded"], 24 - stat["direct"]]
        start = 0
        for j, (v, col) in enumerate(zip(values, [BLUE, "#7fb8cf", TEAL, GREY])):
            if v:
                left.barh(i, v, left=start, color=col, height=0.57)
                left.text(
                    start + v / 2,
                    i,
                    str(v),
                    va="center",
                    ha="center",
                    color="white" if j in (0, 2) else DARK,
                    fontsize=10,
                    fontweight="bold",
                )
            start += v
        a, b = (lookup[s, "D4", k]["bad_units"] for s in ("S05", "S08"))
        if a + b:
            right.barh(i, a, color=ORANGE, height=0.57)
            right.barh(i, b, left=a, color="#e1a64a", height=0.57)
            for x, val, color in [(a / 2, a, "white"), (a + b / 2, b, DARK)]:
                right.text(x, i, str(val), va="center", ha="center", color=color, fontweight="bold")
        else:
            right.scatter([0.15], [i], s=23, color=TEAL)
            right.text(0.52, i, "0", va="center", color=TEAL, fontweight="bold")
    for x, n, items in [
        (
            0.049,
            4,
            [(BLUE, "静态检查"), ("#7fb8cf", "运行准备"), (TEAL, "放行检查"), (GREY, "未直接识别")],
        ),
        (0.587, 2, [(ORANGE, "S05 机加工"), ("#e1a64a", "S08 焊接")]),
    ]:
        fig.legend(
            handles=[Patch(color=c, label=k) for c, k in items],
            ncol=n,
            bbox_to_anchor=(x, 0.764),
            loc="upper left",
            prop=normal,
            frameon=False,
            columnspacing=1.27,
            handlelength=1.13,
        )
    fig.text(
        0.038,
        0.096,
        "M0 为原工作台，M 增加身份核验和放行规则。B1 为 SMACH，B2 为 py_trees，+ 表示独立手写的等强放行规则。",
        fontproperties=normal,
        fontsize=10,
        color=MUTED,
    )
    fig.text(
        0.038,
        0.045,
        "S06 的错格位在未增强组也被设备挡下，因此多一次提前拒绝没有计入右侧的错交件数。",
        fontproperties=normal,
        fontsize=10,
        color=MUTED,
    )
    for ext in ("png", "svg"):
        fig.savefig(
            out / ("diagnostics." + ext),
            dpi=172,
            metadata={"Creator": "Agentic Components"} if ext == "svg" else {},
        )
    plt.close(fig)


if __name__ == "__main__":
    folder = Path(__file__).resolve().parents[2] / "results/workbench"
    figure(folder, load(folder / "summary.json"))
