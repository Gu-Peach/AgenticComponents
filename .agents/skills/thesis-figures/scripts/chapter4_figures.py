"""从第四章第二轮归档复核名义首稿验收和程序修复，不引入旧程序的跨工况记录。"""

from collections import Counter

from matplotlib.figure import Figure

from paired_tables import flag, main, require, three_lines
from plot_export import WIDTH

FILES = ("tables/generation.csv", "tables/repairs.csv", "summary.json")
CASES = tuple("S06-low" if i == 6 else f"S{i:02}" for i in range(1, 19))
GROUPS = {"controlled": ("单缺陷", 24), "natural": ("自然失败", 18),
          "double": ("双缺陷", 24), "extension": ("扩展样本", 145)}


def verify_counts(counts, archived, label):
    for k, v in counts.items():
        require(type(archived[k]) is int and archived[k] == v, f"{label} 的 {k} 与 summary.json 不一致")


def generation(rows, summary):
    expected = {(s, str(t)) for s in CASES for t in (1, 2, 3)}
    require(len(rows) == len(expected) and {(r["case"], r["trial"]) for r in rows} == expected,
            "可行配置或生成轮次缺失、重复。原 S06 阻断样本须与 S06-low 区分")
    require(len({r["call"] for r in rows}) == len(rows) and all(r["call"] for r in rows),
            "模型调用编号重复或缺失")
    rules = {}
    for r in rows:
        require(r["input"] and r["source"], "缺少输入或源码标识")
        key = r["case"]
        rule = (r["input"], flag(r, "rule_pass"))
        require(rules.setdefault(key, rule) == rule, f"{key} 的输入或规则组结果不一致")
        require(not flag(r, "passed") or (flag(r, "compiled") and flag(r, "assembled")),
                f"{key} 的交付与编译或装配状态矛盾")
    counts = {k: sum(flag(r, k) for r in rows) for k in ("old_first", "raw_pass", "passed")}
    counts.update(n=len(rows), rules=sum(passed for _, passed in rules.values()),
                  unique=len({r["source"] for r in rows}),
                  projected_gain=sum(flag(r, "passed") and not flag(r, "raw_pass") for r in rows),
                  projected_loss=sum(flag(r, "raw_pass") and not flag(r, "passed") for r in rows))
    verify_counts(counts, summary, "首稿")
    return dict(counts, configurations=len(rules))


def repairs(rows, summary):
    require(len({r["uid"] for r in rows}) == len(rows) and all(r["uid"] for r in rows),
            "修复稿编号重复或缺失")
    archived = {r["group"]: r for r in summary}
    require(len(archived) == len(summary) and set(archived) == {r["kind"] for r in rows} == GROUPS.keys(),
            "修复分组异常")
    result = {}
    for kind, (_, n) in GROUPS.items():
        group = [r for r in rows if r["kind"] == kind]
        require(len({r["initial"] for r in group}) == len(group) == n and all(r["initial"] for r in group),
                f"{kind} 初稿重复或缺失")
        require(all(r["baseline"] == archived[kind]["before"] for r in group), f"{kind} 对照版本不符")
        for r in group:
            typ = r["repair_type"]
            require(typ in ("local", "reflow", "large_change", "unresolved")
                    and (typ != "unresolved") == flag(r, "passed"), f"{r['uid']} 修改范围与验收不符")
        types = Counter(r["repair_type"] for r in group)
        counts = {k: sum(flag(r, k) for r in group) for k in ("old_final", "first", "passed")}
        counts.update(n=n, local=types["local"], reflow=types["reflow"], large=types["large_change"])
        verify_counts(counts, archived[kind], kind)
        result[kind] = dict(counts, baseline=archived[kind]["before"])
    return result


def evaluate(tables):
    summary = tables["summary.json"]
    return {"generation": generation(tables["tables/generation.csv"], summary["generation"]),
            "repair": repairs(tables["tables/repairs.csv"], summary["repair"])}


def plots(stats):
    g = stats["generation"]
    figure = Figure(figsize=(WIDTH, 55 / 25.4))
    axis = figure.add_axes((0.26, 0.26, 0.61, 0.73))
    terms = ["旧方法首稿", "模型分组直接展开", "分组加依赖检查", "无模型规则组"]
    passed = [g["old_first"], g["raw_pass"], g["passed"], g["rules"]]
    totals = [g["n"]] * 3 + [g["configurations"]]
    y = [0, 1, 2, 3.4]
    rates = [100 * p / n for p, n in zip(passed, totals)]
    axis.barh(y, rates, height=0.5, color=["C0", "C0", "C0", "C1"])
    axis.set_yticks(y, terms)
    axis.set_xlim(0, 100)
    axis.set_ylim(3.95, -0.55)
    axis.grid(axis="x")
    axis.axhline(2.7, color="C2", linewidth=0.6)
    axis.set_xlabel("名义工况首稿整单通过率 (%)")
    for pos, value, n in zip(y, passed, totals):
        axis.text(1.05, pos, f"{value}/{n}", transform=axis.get_yaxis_transform(), va="center")

    columns = [(8, "样本组"), (22, "初稿数"), (35, "对照最终"), (50, "主方法首轮"),
               (66, "主方法最终"), (79, "局部"), (88, "重排"), (96, "大改")]
    table = three_lines(columns, [[GROUPS[k][0], r["n"], r["old_final"], r["first"], r["passed"],
                                  r["local"], r["reflow"], r["large"]] for k, r in stats["repair"].items()])
    return {"generation": figure, "repairs": table}


if __name__ == "__main__":
    main(__file__, __doc__, FILES, evaluate, plots)
