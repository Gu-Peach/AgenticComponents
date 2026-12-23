"""A discrete outcome matrix: no interpolation between simulated offsets."""

from collections import defaultdict
from html import escape

from ac3.core import require, write


def plot(out, records):
    by_program = defaultdict(dict)
    names = ("offset-25mm", "nominal", "offset+25mm")
    for r in records:
        if r["case"] == "S01" and r["condition"] in names:
            by_program[r["program"]][r["condition"]] = r

    def identify(data):
        orig = data["nominal"]["origin"]
        if orig == "reference":
            return "0 参考程序"
        if orig.startswith("constrained/"):
            return "3 H · 约束调度"
        if "/B0/" in orig:
            return "1 B0 · 规则"
        if "/M/" in orig:
            return "2 M · 采样 " + orig.split("/")[3]
        return "4 " + orig

    rows = sorted(by_program.items(), key=lambda p: identify(p[1]))
    h = 246 + len(rows) * 68
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1010 {h}" width="1010" height="{h}">',
        "<title>S01 固定程序的三个工位目标设定及实际交付数</title>",
        '<style>text{font-family:"Microsoft YaHei","Noto Sans CJK SC",sans-serif;fill:#19364a}</style>',
        '<rect width="100%" height="100%" rx="12" fill="#f1f5f8"/>',
    ]

    def txt(x, y, text, size=15, weight=400, color="#19364a", align="start"):
        svg.append(
            f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
            f'style="fill:{color}" text-anchor="{align}">{escape(str(text))}</text>'
        )

    txt(30, 42, "S01   /   固定程序的停位目标敏感性", 25, 700)
    txt(30, 73, "每格为实际交付件数与终态时刻。不同提交使用同一组工位目标，方向沿主线。", 16)
    txt(34, 118, "方法与程序摘要", 16, 600)
    for j, label in enumerate(("−25 mm", "名义位置", "+25 mm")):
        x = 366 + j * 244
        txt(x, 110, label, 19, 700, align="middle")
        site = next(v[names[j]]["sites"][0] for _, v in rows if v[names[j]]["sites"])
        txt(x, 133, f'世界 X = {site["target"][0]:.6f} m', 13, 400, "#4d6277", "middle")
    for i, (digest, group) in enumerate(rows):
        require(set(group) == set(names), "Missing offset result")
        y = 150 + 68 * i
        txt(34, y + 23, identify(group)[2:], 17, 600)
        txt(34, y + 45, digest[:12], 14, 400, "#4d6277")
        for j, key in enumerate(names):
            x = 366 + j * 244
            r = group[key]
            bg, fg = ("#d6eee7", "#0c6853") if r["delivered"] else ("#f9dfd7", "#992f1d")
            svg.append(f'<rect x="{x-116}" y="{y}" width="232" height="60" rx="7" fill="{bg}"/>')
            txt(x, y + 25, f'{r["observed"] or 0} / 36 件', 18, 700, fg, "middle")
            txt(
                x,
                y + 46,
                ("完成" if r["delivered"] else "未完成") + f' · {r["ticks"]:,} tick',
                13,
                400,
                fg,
                "middle",
            )
    txt(
        34,
        h - 47,
        "离散工位目标试验 · 未完成时的 tick 为终止时刻，不能用于评价节拍优势。",
        15,
        400,
        "#42596b",
    )
    txt(
        34,
        h - 21,
        "偏移改变的是场景目标值。误差容限、控制器实际到位误差与目标偏移分别记录。",
        14,
        400,
        "#42596b",
    )
    write(out / "S01-offsets.svg", "\n".join(svg + ["</svg>"]))
