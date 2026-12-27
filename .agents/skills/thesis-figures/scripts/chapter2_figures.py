"""用第二章工作台配对矩阵复算六方法对照与三项消融。"""

from collections import Counter

from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator

from paired_tables import flag, main, require, three_lines
from plot_export import WIDTH

FILES = ("matrix.csv", "defect-detection.csv", "ablations.csv")
SCENES = ("S01", "S03", "S05", "S06", "S08", "S14")
METHODS = ("B1", "B2", "B1+", "B2+", "M0", "M")
DEFECTS = ("D1", "D2", "D3", "D4")
ABLATIONS = {"M-A1": (("D1", "D2"), "explicit"),
             "M-A2": (("F1",), "false_match"),
             "M-A3": (("D4",), "bad_units")}


def compare(actual, expected, source):
    expected_rows = [{k: str(v) for k, v in r.items()} for r in expected]
    require(sorted(actual, key=lambda row: row["method"]) ==
            sorted(expected_rows, key=lambda row: row["method"]), f"复算结果与 {source} 不符")


def evaluate(tables):
    rows = tables["matrix.csv"]
    by_key = {(r["method"], r["scene"], r["case"]): r for r in rows}
    scope = {m: (*DEFECTS, "F1", "F2") for m in METHODS}
    scope.update({m: cases for m, (cases, _) in ABLATIONS.items()})
    expected = {(m, s, c) for m, cases in scope.items() for s in SCENES
                for c in ("O", "V1", "V2", "V3", *cases)}
    require(len(rows) == len(by_key) and set(by_key) == expected, "配对矩阵不完整或重复")
    for r in rows:
        require(int(r["bad_units"]) >= 0, "错交件数不能为负")
        if r["stage"] == "finished":
            require(r["replays"] == "3" and flag(r, "identical"), "重复回放一致性检查未通过")

    # 与 workbench/paper.py 的 findings 一致，独立验收发现的错误不计入直接检出。
    findings = []
    for method in METHODS:
        defects = [by_key[method, s, c] for s in SCENES for c in DEFECTS]
        direct = Counter(r["case"] for r in defects
                         if r["diagnosis"] in {"shape", "binding", "prepare", "release-guard"})
        findings.append(dict(method=method, **{c: direct[c] for c in DEFECTS},
                             direct=direct.total(), defects=len(defects),
                             direct_percent=f"{100 * direct.total() / len(defects):.1f}",
                             incorrect=sum(int(r["bad_units"]) for r in defects)))
    compare(tables["defect-detection.csv"], findings, "defect-detection.csv")

    ablations = []
    for method, (cases, field) in ABLATIONS.items():
        def count(group):
            selected = [by_key[group, s, c] for s in SCENES for c in cases]
            return sum(int(r[field]) if field == "bad_units" else flag(r, field) for r in selected)

        ablations.append(dict(method=method, inputs="+".join(cases), metric=field,
                              cases=len(SCENES) * len(cases), M=count("M"), ablated=count(method)))
    compare(tables["ablations.csv"], ablations, "ablations.csv")
    return {"matrix_rows": len(rows), "findings": findings, "ablations": ablations}


def plots(stats):
    figure = Figure(figsize=(WIDTH, 67 / 25.4), layout="constrained")
    for index, (axis, (metric, label)) in enumerate(zip(figure.subplots(1, 2), (
            ("direct", "直接检出的缺陷输入数 (项)"), ("incorrect", "错交工件数 (件)")))):
        data = stats["findings"]
        bars = axis.barh(METHODS, [r[metric] for r in data], height=0.56, color=f"C{index}")
        axis.bar_label(bars, padding=4)
        axis.invert_yaxis()
        axis.set_xlim(0, 24 if metric == "direct" else max(2, max(r[metric] for r in data) * 1.25))
        if metric == "direct":
            axis.set_xticks(range(0, 25, 6))
        else:
            axis.xaxis.set_major_locator(MaxNLocator(nbins=6, integer=True))
        axis.set_xlabel(label)
        axis.grid(axis="x")

    columns = [(9, "消融方法"), (26, "输入类别"), (42, "输入数 (项)"),
               (63, "评价指标"), (81, "完整方法"), (94, "消融后")]
    metrics = {"explicit": "直接检出 (项)", "false_match": "错误关联 (项)", "bad_units": "错交工件 (件)"}
    table = three_lines(columns, [[r["method"], r["inputs"], r["cases"], metrics[r["metric"]],
                                  r["M"], r["ablated"]] for r in stats["ablations"]])
    return {"diagnosis": figure, "ablations": table}


if __name__ == "__main__":
    main(__file__, __doc__, FILES, evaluate, plots)
