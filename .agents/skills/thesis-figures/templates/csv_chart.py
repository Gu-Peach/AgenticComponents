"""按 CSV 文件顺序绘制单个序列。输入一行对应一个图元，不筛选或汇总。"""

import argparse
import csv
import hashlib
import io
import math
import sys
from pathlib import Path

from matplotlib.figure import Figure

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from plot_export import WIDTH, export, source_path


def series(data, kind, x, y):
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    header = next(reader, [])
    if x == y or any(not c.strip() or header.count(c) != 1 for c in (x, y)):
        raise ValueError(f"请指定两个不同且唯一的列名，可选列为 {header}")
    ix, iy = header.index(x), header.index(y)
    xs, ys = [], []
    for row in reader:
        line = reader.line_num
        if len(row) != len(header):
            raise ValueError(f"第 {line} 行与表头列数不符")
        if not row[ix].strip() or not row[iy].strip():
            raise ValueError(f"第 {line} 行 {x} 或 {y} 缺值")
        try:
            a = row[ix].strip() if kind == "bar" else float(row[ix])
            b = float(row[iy])
            if not math.isfinite(b) or (kind != "bar" and not math.isfinite(a)):
                raise ValueError
        except ValueError:
            raise ValueError(f"第 {line} 行存在非数值或非有限数，请核实 {x} 和 {y}") from None
        xs.append(a)
        ys.append(b)
    if not xs:
        raise ValueError("缺少数据行")
    if kind == "bar" and len(set(xs)) != len(xs):
        raise ValueError("柱图类别重复，请明确样本或分组，不自动汇总")
    if kind == "line" and (len(xs) < 2 or any(a >= b for a, b in zip(xs, xs[1:]))):
        raise ValueError("折线图需要至少两个按横轴严格递增的观测")
    return xs, ys


def draw(kind, xs, ys, xlabel, ylabel):
    figure = Figure(figsize=(WIDTH, 84 / 25.4), layout="constrained")
    axis = figure.subplots()
    axis.set(xlabel=xlabel, ylabel=ylabel)
    axis.grid(axis="y")
    if kind == "bar":
        axis.bar(xs, ys, width=0.58)
        if min(ys) >= 0:
            axis.set_ylim(bottom=0)
        elif max(ys) <= 0:
            axis.set_ylim(top=0)
        if len(xs) > 12 or max(map(len, xs)) > 7:
            axis.tick_params(axis="x", labelrotation=45)
    elif kind == "scatter":
        axis.scatter(xs, ys, s=17, facecolors="none", edgecolors="C0", linewidths=0.9)
    else:
        axis.plot(xs, ys, marker="o", markersize=4, linewidth=1.1)
    return figure


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="UTF-8 CSV")
    parser.add_argument("--out", type=Path, required=True, help="全新目录")
    parser.add_argument("--kind", choices=("bar", "scatter", "line"), required=True)
    for axis in ("x", "y"):
        parser.add_argument("--" + axis, required=True, help="原始列名")
        parser.add_argument("--" + axis + "label", help="轴标签，建议标注单位")
    args = parser.parse_args()
    try:
        data = args.input.read_bytes()
        xs, ys = series(data, args.kind, args.x, args.y)
        xlabel, ylabel = args.xlabel or args.x, args.ylabel or args.y
        stats = {
            "input": source_path(args.input), "sha256": {"input": hashlib.sha256(data).hexdigest()},
            "chart": args.kind, "rows": len(xs), "x": args.x, "y": args.y, "xlabel": xlabel, "ylabel": ylabel,
        }
        export(args.out, stats, [Path(__file__)], lambda: {args.kind: draw(args.kind, xs, ys, xlabel, ylabel)},
               inputs={"input": args.input})
    except (csv.Error, OSError, ValueError, UserWarning) as exc:
        parser.error(str(exc))
    print(args.out / "manifest.json")
