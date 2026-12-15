"""直接从种子聚合后的配置表生成静态对比图，保持单元格分母和证据范围可见。"""

from collections import defaultdict
from PIL import Image, ImageDraw
from .map_views import font, INK, SUB, LIGHT, BLUE, GREEN, RED, AMBER, title_of
from .assessment import NAMES


def pen(image):
    draw = ImageDraw.Draw(image)

    def label(x, y, s, px=21, color=INK, bold=False, align="lm", width=None):
        face = font(px, bold)
        while width and draw.textlength(str(s), font=face) > width and px > 14:
            px -= 1
            face = font(px, bold)
        draw.text((x, y), str(s), fill=color, font=face, anchor=align)

    return draw, label


def ratio(v):
    return f"{v:.0%}" if abs(v * 100 - round(v * 100)) < 1e-5 else f"{v:.1%}"


def matrix_plot(out, cells, original):
    selected = [r for r in cells if (r["layout"] == "original") == original]
    by = defaultdict(dict)
    for r in selected:
        by[r["scene"], r["layout"]][r["method"]] = r
    h = 55 if original else 45
    image = Image.new("RGB", (1760, 300 + len(by) * h), "white")
    d, txt = pen(image)
    d.rectangle((0, 0, 1760, 8), fill=GREEN)
    txt(46, 62, "原始布局的几何与回放结果" if original else "单因素压力测试结果", 38, INK, True)
    txt(
        46,
        117,
        "左列为几何检查通过率，右列为几何通过且执行核验通过的比例。B2 取 10 个种子均值，其余方法各提交一次。",
        22,
        SUB,
    )
    d.rectangle((46, 154, 1714, 212), fill="#E8F0F3")
    txt(60, 183, "场景", 22, INK, True)
    txt(154, 183, "需求" if original else "布局变化", 22, INK, True)
    for i, (k, v) in enumerate(NAMES.items()):
        txt(570 + i * 290 + 137, 183, k + "  " + v, 21, INK, True, "mm")
    for j, ((sid, layout), data) in enumerate(by.items()):
        y = 215 + h * j
        if j % 2 == 1:
            d.rectangle((46, y, 1714, y + h - 1), fill="#F6F8FA")
        if not original and j % 5 == 0:
            d.line([46, y, 1714, y], fill=LIGHT, width=2)
        cy = y + h / 2
        txt(60, cy, sid, 22, BLUE, True)
        line = data["Ours"]
        txt(154, cy, title_of(sid) if original else line["layout_label"], 20, INK, width=400)
        for n, x in enumerate(data.values()):
            start = 570 + n * 290
            for ix, v in enumerate((x["geometry"], x["accepted"])):
                a = start + ix * 133
                fg = RED if v == 0 else AMBER if v < 1 else BLUE if ix == 0 else GREEN
                bg = "#FDECE7" if v == 0 else "#FFF2D7" if v < 1 else "#E6EFFA" if ix == 0 else "#DFF4EE"
                d.rounded_rectangle((a, cy - 17, a + 127, cy + 17), radius=5, fill=bg)
                txt(a + 63, cy - 1, ratio(v), 20, fg, True, "mm")
    txt(
        46,
        image.height - 40,
        (
            "受阻场景保留在 18 场分母中。通过仅表示冻结工艺参数与整单交付通过执行核验。"
            if original
            else "S16、S17 限宽只修改导航图。颜色相同的零值可能来自物理受阻、编译拒绝、未找到路径或回放失败，详见配置表。"
        ),
        19,
        SUB,
    )
    image.save(out / "charts" / ("original.png" if original else "pressure.png"))


def navigation_plot(out, ablations):
    items = [x for x in ablations if "agv" in x and x["change"]]
    data = defaultdict(list)
    for x in items:
        data[x["scene"]].append(x)
    img = Image.new("RGB", (1710, 858), "white")
    d, txt = pen(img)
    txt(50, 55, "通道限宽与导航可行性", 36, INK, True)
    txt(
        50,
        111,
        "每列为一个独立的通道净宽。前三行采用工作台圆形外廓，第 4 行用连续可行域复核带载连通性。",
        22,
        SUB,
    )
    for n, (sid, rows) in enumerate(data.items()):
        x = 48 + 824 * n
        rows = sorted(rows, key=lambda t: t["change"]["value"])
        txt(x, 187, sid + "   " + title_of(sid), 25, BLUE, True, width=780)
        field = rows[0]["agv"]["runs"][0]
        txt(
            x,
            238,
            f"半径   空载 {field['empty_radius_m']:.3f} m     带载 {field['loaded_radius_m']:.3f} m     原网格 {field['grid_m']:g} m",
            20,
            SUB,
        )
        for j, label in enumerate(
            ["净宽 (m)", "空载到达", "带载驶出", "加密网格全程", "带载连续域", "按空车半径规划"]
        ):
            txt(x, 316 + j * 71, label, 20, INK, j == 0)
        for i, r in enumerate(rows):
            tests = r["agv"]["runs"]
            continuous = r["agv"]["continuous"]["loaded"]
            base = tests[0]
            extra = [v for v in tests if v["grid_m"] < base["grid_m"]]
            entries = [
                base["empty_ok"],
                base["loaded_ok"],
                any(v["ok"] for v in extra) if extra else None,
                None if continuous == "unknown" else continuous == "connected",
                tests[1]["ok"],
            ]
            x0 = x + 178 + i * 122
            txt(x0 + 55, 316, f"{r['change']['value']:.2f}", 21, INK, True, "mm")
            for j, v in enumerate(entries, 1):
                y = 316 + j * 71
                extra_label = "未另测" if j == 3 else "未知"
                text = (
                    extra_label
                    if v is None
                    else (("连通" if v else "阻断") if j == 4 else ("通过" if v else "未过"))
                )
                bg = "#EDF1F4" if v is None else "#DFF4EE" if v else "#FDECE7"
                fg = SUB if v is None else GREEN if v else RED
                d.rounded_rectangle((x0, y - 23, x0 + 110, y + 23), radius=7, fill=bg)
                txt(x0 + 55, y - 1, text, 20, fg, True, "mm")
    d.line([45, 733, 1660, 733], fill=LIGHT, width=2)
    txt(
        49,
        776,
        "空车半径消融仍按实际带载外廓验收。加密结果只用于区分网格误拒和几何阻断，不替换主实验结果。",
        21,
        SUB,
    )
    txt(49, 815, "限宽障碍只进入导航图，未作为三维刚体进入物理世界。", 20, SUB)
    img.save(out / "charts/navigation.png")


def comparison_plot(out, results):
    img = Image.new("RGB", (1680, 900), "white")
    d, txt = pen(img)
    txt(50, 61, "四种方法的首次通过率", 38, INK, True)
    txt(50, 115, "先在配置内平均种子，再分别按配置和父场景等权汇总。受阻配置不会从全矩阵中删除。", 22, SUB)
    for i, (key, title) in enumerate(
        [("original", "原始布局"), ("known", "独立见证可行集合"), ("all", "全矩阵，含导航压力配置")]
    ):
        x = 50 + i * 545
        info = results[key]
        if "Ours" not in info:
            txt(x, 205, title, 24, INK, True)
            txt(x, 247, "本次未提供独立的可行性标签", 20, SUB)
            continue
        sample = info["Ours"]
        txt(x, 205, title, 24, INK, True)
        txt(x, 247, f"{sample['scenes']} 个场景   {sample['cells']} 个配置", 20, SUB)
        for j, (method, tag) in enumerate(NAMES.items()):
            y = 312 + j * 121
            txt(x, y, method + "  " + tag, 20, INK, True)
            for r, k in enumerate(["accepted", "scene_accepted"]):
                value = info[method][k]
                left = x
                yy = y + 26 + r * 29
                color = BLUE if r == 0 else GREEN
                d.rectangle((left, yy, left + 369, yy + 16), fill="#EAF0F2")
                if value > 0:
                    d.rectangle((left, yy, left + 369 * value, yy + 16), fill=color)
                txt(left + 460, yy + 8, ratio(value), 18, color, True, "rm")
    for i, (c, tag) in enumerate([(BLUE, "配置等权"), (GREEN, "场景等权")]):
        x = 50 + 230 * i
        d.rectangle((x, 827, x + 27, 845), fill=c)
        txt(x + 40, 836, tag, 21)
    txt(1620, 836, "工作台执行已绑定的工艺参数，机械臂轨迹由控制器重算。", 20, SUB, False, "rm")
    img.save(out / "charts/comparison.png")


def charts(out, results, cells, ablations):
    (out / "charts").mkdir(exist_ok=True)
    matrix_plot(out, cells, True)
    matrix_plot(out, cells, False)
    navigation_plot(out, ablations)
    comparison_plot(out, results)
    limits_plot(out, ablations)


def limits_plot(out, ablations):
    """柱状余量采用毫米，与物理碰撞侵入和行程短缺保持相同的正负方向。"""
    subsets = []
    for field, title, label in (
        ("loaded_gap_m", "升降装置与门架", "箱体高度"),
        ("min_stroke_margin_m", "推板剩余行程", "行程上限"),
    ):
        samples = [r for r in ablations if r.get("axes", {}).get(field) is not None]
        if not samples:
            continue
        model = samples[0]["scene"]
        base = next(x for x in samples if not x["change"])
        group = [("原始布局", base["axes"][field] * 1000)]
        for item in samples:
            if item["change"]:
                group.append((f'{item["change"]["value"]:.2f} m', item["axes"][field] * 1000))
        subsets.append((model, title, label, group))
    if not subsets:
        return
    img = Image.new("RGB", (1680, 870), "white")
    d, txt = pen(img)
    txt(50, 54, "载荷净空与推板行程", 36, INK, True)
    txt(50, 110, "横轴为最小余量，单位为毫米。负值表示几何干涉或行程不足，正值表示留有间隙。", 22, SUB)
    for i, (sid, title, label, series) in enumerate(subsets):
        left = 47 + i * 820
        txt(left, 192, sid + "   " + title, 27, BLUE, True)
        txt(left, 252, label, 20, SUB)
        txt(left + 520, 252, "有符号余量 (mm)", 20, SUB, False, "mm")
        v = [k[1] for k in series]
        scale = 467 / max(max(v + [0.0]) - min(v + [0.0]), 0.01)
        zero = left + 205 - min(v + [0.0]) * scale
        d.line([zero, 276, zero, 695], fill=INK, width=2)
        for j, (name, value) in enumerate(series):
            y = 308 + 68 * j
            end = zero + value * scale
            color = RED if value < 0 else GREEN
            x1, x2 = sorted([zero, end])
            d.rectangle((x1, y - 12, x2, y + 12), fill=color)
            txt(left, y, name, 21, INK, j == 0)
            txt(
                end + (12 if value >= 0 else -12),
                y,
                f"{value:+.1f}",
                20,
                color,
                True,
                "lm" if value >= 0 else "rm",
            )
    d.line([45, 738, 1635, 738], fill=LIGHT, width=2)
    txt(
        50,
        781,
        "门架列显示未扣除 3 mm 接触带的实际几何间隙。固定仓位的带载升降发生干涉后，后续出库目标仍列入图册但没有执行。",
        19,
        SUB,
    )
    txt(50, 820, "推板余量取各排中的最小值。行程不足时，工作台可能先在编译阶段拒绝执行。", 19, SUB)
    img.save(out / "charts/axis-margins.png")
