"""第二、四章配对实验的离线读表、核对与三线表排版。"""

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path

from matplotlib.figure import Figure

from plot_export import WIDTH, export


def require(ok, message):
    if not ok:
        raise ValueError(message)


def flag(row, name):
    value = row[name]
    require(value in ("True", "False"), f"{name} 不是有效布尔记录")
    return value == "True"


def read_tables(folder, names):
    tables, hashes = {}, {}
    for name in names:
        data = (folder / name).read_bytes()
        hashes[name] = hashlib.sha256(data).hexdigest()
        if name.endswith(".json"):
            tables[name] = json.loads(data)
            continue
        reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        header = reader.fieldnames
        require(header and len(header) == len(set(header)), f"{name} 表头缺失或重复")
        tables[name] = list(reader)
        require(tables[name] and all(None not in r and None not in r.values() for r in tables[name]),
                f"{name} 缺行或字段错位")
    return tables, hashes


def three_lines(columns, rows):
    """columns 逐列给出横向中心（百分数）与标题，保留表注给正文。"""
    height = len(rows) + 1.45
    figure = Figure(figsize=(WIDTH, height * 7.5 / 25.4))
    axis = figure.add_axes((0, 0, 1, 1), xlim=(0, 100), ylim=(0, height))
    axis.set_axis_off()
    for y, weight in ((height - 0.12, 1), (height - 1.3, 0.55), (0.12, 1)):
        axis.hlines(y, 0.3, 99.7, color="C1", linewidth=weight)
    for (x, title), cells in zip(columns, zip(*rows, strict=True), strict=True):
        axis.text(x, height - 0.71, title, ha="center", va="center")
        for i, value in enumerate(cells):
            axis.text(x, height - 1.8 - i, value, ha="center", va="center")
    return figure


def main(script, description, files, evaluate, plots):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--input", type=Path, required=True, help="本章归档目录")
    parser.add_argument("--out", type=Path, required=True, help="新输出目录")
    args = parser.parse_args()
    try:
        tables, hashes = read_tables(args.input, files)
        stats = {"archive": args.input.name, "sha256": hashes, **evaluate(tables)}
        export(args.out, stats, [Path(script), Path(__file__)], lambda: plots(stats),
               inputs={name: args.input / name for name in files})
    except (csv.Error, ValueError, KeyError, TypeError, OSError, UserWarning) as exc:
        parser.error(f"无法生成图表。{exc}")
    print(args.out / "manifest.json")
