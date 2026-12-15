"""Printable six-page summary, typeset directly from the same release JSON as the HTML report."""

from __future__ import annotations

import json
import os
import sys
from collections import Counter
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics as fonts
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from analysis_tables import DISPLAY, GROUPS, LABELS, TITLES, UNITS
from common import FOCUS, IDS

INK = "#122f43"
SUB = "#456072"
ACCENT = "#00736b"
OCHRE = "#855013"
MUTED = "#617985"
BRICK = "#9c392b"
LINE = "#d6e1e6"
BG = "#eff4f6"
WHITE = "#ffffff"
BLUE = "#235885"
W, H = A4
M = 35
WIDTH = W - 2 * M
STYLE = {
    "delivered": ("交付", "#e1f3ed", ACCENT),
    "expected-stop": ("预期停", "#e4f0fc", BLUE),
    "rejected-before-replay": ("执行前", "#e4f0fc", BLUE),
    "guarded": ("拦截", "#cfebe9", ACCENT),
    "device-or-api": ("运行阻塞", "#fbefdb", OCHRE),
    "indirect": ("间接", "#fbefdb", OCHRE),
    "incorrect-effect": ("错交", "#f9e1da", BRICK),
    "false-match": ("错配", "#f9e1da", BRICK),
    "task-only": ("签名错", "#f9e1da", BRICK),
    "filtered": ("过滤", "#e1f3ed", ACCENT),
    "fail-closed": ("阻塞停", "#fbefdb", OCHRE),
    "held-for-attention": ("待处置", "#fbefdb", OCHRE),
    "stop-confirmed": ("已停稳", "#e4f0fc", BLUE),
}


def setup_fonts():
    file = Path(os.environ.get("AC1_CJK_FONT", "C:/Windows/Fonts/msyh.ttc"))
    strong = file.with_name("msyhbd.ttc")
    for name, path in [("Sans", file), ("Strong", strong if strong.exists() else file)]:
        fonts.registerFont(TTFont(name, str(path), subfontIndex=0))


class Paper:
    def __init__(self, path):
        self.canvas = Canvas(str(path), pagesize=A4, invariant=1, pageCompression=1)
        self.canvas.setTitle("研究点一 · 异构设备行为契约与工艺 DSL 实验结果")
        self.canvas.setAuthor("Agentic Components")
        self.number = 0

    def fill(self, color):
        self.canvas.setFillColor(HexColor(color))

    def box(self, x, y, w, h, color=BG, r=0):
        self.fill(color)
        if r:
            self.canvas.roundRect(x, H - y - h, w, h, r, fill=1, stroke=0)
        else:
            self.canvas.rect(x, H - y - h, w, h, fill=1, stroke=0)

    def text(self, x, y, val, size=10, color=INK, bold=False, align="left", limit=None):
        face = "Strong" if bold else "Sans"
        val = str(val)
        if limit and fonts.stringWidth(val, face, size) > limit:
            size = min(size, limit / fonts.stringWidth(val, face, 1))
            if size < 6.65:
                raise ValueError(("text needs reflow", val, size))
        self.canvas.setFont(face, size)
        self.fill(color)
        fn = {
            "left": self.canvas.drawString,
            "right": self.canvas.drawRightString,
            "center": self.canvas.drawCentredString,
        }
        fn[align](x, H - y, val)

    def paragraph(self, y, val, size=10.2, color=SUB, leading=17, x=M, width=WIDTH):
        line = ""
        for char in val:
            if fonts.stringWidth(line + char, "Sans", size) > width - 6 and char not in "、，。，」）%”":
                self.text(x, y, line, size, color)
                line = ""
                y += leading
            line += char
        self.text(x, y, line, size, color)
        return y + leading

    def start(self, title, kicker):
        if self.number:
            self.canvas.showPage()
        self.number += 1
        c = self.canvas
        c.bookmarkPage("part" + str(self.number))
        c.addOutlineEntry(title, "part" + str(self.number))
        self.box(0, 0, W, 6, ACCENT)
        self.text(M, 35, "AGENTIC COMPONENTS    /    TEST 01", 8.6, ACCENT, True)
        self.text(W - M, 35, "实验批次 2026-12-14     ·     " + kicker, 8.6, SUB, False, "right")
        self.box(M, 47, WIDTH, 0.7, LINE)
        self.text(M, 81, title, 20, INK, True)
        self.box(M, H - 47, WIDTH, 0.7, LINE)
        self.text(
            M, H - 26, "设备行为契约与工艺 DSL     /     0.4 工作台仿真     /     60 Hz", 8.1, MUTED
        )
        self.text(W - M, H - 26, f"{self.number:02}   /   06", 9, INK, True, "right")

    def sub(self, y, title):
        self.box(M, y - 11, 3, 13, ACCENT)
        self.text(M + 10, y, title, 12.2, INK, True)

    def table(self, top, heading, rows, widths, line=20, size=9.2, styles=None):
        scaled = [WIDTH * v / sum(widths) for v in widths]
        if top + line * (len(rows) + 1) > H - 49:
            raise ValueError("table overflow")
        for i, values in enumerate([heading, *rows]):
            if len(values) != len(widths):
                raise ValueError("row width")
            x = M
            y = top + i * line
            fill = INK if not i else ("#f0f5f7" if i % 2 else WHITE)
            self.box(M, y, WIDTH, line, fill)
            for j, (value, width) in enumerate(zip(values, scaled)):
                color = WHITE if not i else INK
                if styles and i and j >= 1 and value:
                    label, shade, color = STYLE[value]
                    self.box(x + 1.6, y + 1.5, width - 3.2, line - 3, shade, 2.2)
                    value = label
                self.text(
                    x + width / 2,
                    y + line * 0.5 + size * 0.36,
                    value or ("—" if styles and j else str(value)),
                    size,
                    color,
                    not i or not j,
                    "center",
                    width - 5.5,
                )
                x += width
            if styles and i and i % 10 == 0:
                self.box(M, y + line - 0.45, WIDTH, 0.6, "#a7bdc5")
        bottom = top + line * (len(rows) + 1)
        self.box(M, bottom, WIDTH, 0.65, LINE)
        return bottom

    def done(self):
        if self.number != 6:
            raise ValueError(self.number)
        self.canvas.save()


def ratio(a, b):
    return f"{a}/{b}" if b else "—"


def create(folder):
    setup_fonts()
    d = json.loads((folder / "summary.json").read_text(encoding="utf8"))
    inv = d["inventory"]
    tab = d["totals"]
    orig = {q["scene"]: q for q in d["scenes"] if q["method"] == "M0"}
    full = {q["scene"]: q for q in d["scenes"] if q["method"] == "M"}
    lookup = {(q["scene"], q["case"], q["method"]): q for q in d["primary"]}
    p = Paper(folder / "实验结果册.pdf")
    p.start("异构设备行为契约与工艺 DSL", "主要结论")
    p.paragraph(
        107,
        "对 18 个生产场景做原任务回放，再选 6 个父场景比较不同控制器。独立任务书与物理账本分别核对交付、工序和停止状态。",
        10.6,
    )
    for i, (big, small) in enumerate(
        [
            ("17 / 18", "原订单完整交付"),
            ("18 / 18", "场景内三轮一致"),
            ("16 / 24", "M 直接识别缺陷"),
            ("13 → 0", "未加工出线件数"),
        ]
    ):
        left = M + (WIDTH + 8) / 4 * i
        w = (WIDTH + 8) / 4 - 8
        p.box(left, 150, w, 61, "#eaf5f2" if i == 3 else BG, 5)
        p.text(left + 11, 177, big, 18, ACCENT if i == 3 else INK, True)
        p.text(left + 11, 198, small, 8.6, SUB)
    p.sub(242, "跨工步放行检查阻止了两类实际错交")
    p.paragraph(
        264,
        "S05 删除机加工后，九件毛坯仍能回原槽并随盘出线。S08 删除焊接后，四件都能到达终点。增强方法 M 在发盘或卸料前核查逐件凭证，两例均未错交。移除放行检查后，错交在同一批输入上复现。",
    )
    p.canvas.drawImage(
        str(folder / "diagnostics.png"), M, H - 589, WIDTH, WIDTH * 6.5 / 12.8, preserveAspectRatio=True
    )
    p.sub(624, "稳定重放、正确交付和错误预防是三项不同的证据")
    p.paragraph(
        648,
        "SMACH 和行为树在补写等强放行规则后也能防止这 13 件错交。可确认的增益来自放行前的任务检查。此次对照尚不足以证明 DSL 的控制结构天然更好，也没有测得编程工时差异。",
    )
    p.box(M, 712, WIDTH, 58, "#fff5e8", 4)
    p.paragraph(
        734,
        "S06 的四件订单没有完成。前三件已入库，第四件因带载净空不足留在低位升降台。停止处置符合要求，出库交付仍记为 0/4。",
        9.6,
        OCHRE,
        16,
        M + 12,
        WIDTH - 24,
    )
    p.start("18 场原任务与复用范围", "E1  /  E2")
    p.paragraph(
        105,
        "同一场景的 M0 和 M 取得相同的请求与物理结果，表中共用一列仿真 tick。每个方法三轮的原始记录在场景内一致。交付目标按各任务书的单位计量。",
    )
    rows = []
    for s in IDS:
        o, m = orig[s], full[s]
        rows.append(
            [
                s,
                LABELS[s],
                o["calls"],
                o["requests"],
                f'{o["ticks"]:,}',
                m["guard_calls"],
                f'{o["delivered"]}/{o["required"]} {UNITS[s]}',
                "合格" if o["complete"] else "预期停",
            ]
        )
    p.table(
        146,
        ["场景", "任务", "调用点", "请求", "仿真 tick", "放行检查", "实际交付", "处置"],
        rows,
        [41, 109, 48, 45, 67, 63, 70, 51],
        line=22,
        size=9,
    )
    p.sub(598, "覆盖与可复用性")
    p.paragraph(
        621,
        "双进程编译的 18 份产物均与发布文件逐字节相同。659 个静态调用点在每轮触发 1,759 个请求，涉及 25 个设备行为签名，其中 19 个跨场复用。按场景、实例和行为去重的 172 组条件中，115 组为结构化表达，57 组交给原生提供者。",
    )
    p.paragraph(
        686,
        "M 的跨步放行规则在 7 场实际执行 97 次。其余 11 场仅能说明现有流程兼容。S02 核对 6 盘共 150 件，S16 核对 384 箱、16 张隔板和 8 盘包装膜，S17 还核对了五件骨架的移除。",
    )
    p.paragraph(
        751,
        "环境为工作台 validation 模式和 Jolt 物理仿真，未验证现场总线、硬件控制周期或生产准入。",
        9.3,
        MUTED,
    )
    p.start("缺陷诊断、身份关联与受控停止", "E3  /  配对与消融")
    p.paragraph(
        106,
        "主设计 336 个方法与用例组合，另加 120 个手写增强组。M−A1、M−A2、M−A3 分别削弱领域绑定、请求身份关联、放行检查。横线表示未安排。",
    )
    rows = []
    for m in GROUPS:
        a = tab[m]
        rows.append(
            [
                DISPLAY.get(m, m),
                a["cases"],
                ratio(a["delivered"], a["positive"]),
                ratio(a["early"], a["input_errors"]),
                ratio(a["direct"], a["input_errors"]),
                a["guarded"] if a["input_errors"] else "—",
                a["bad_units"] if a["input_errors"] else "—",
                ratio(a["false_match"], a["f1"]),
            ]
        )
    p.table(
        145,
        ["方法", "组合", "合法交付", "执行前拒绝", "直接识别", "主动拦截", "错交件数", "反馈错配"],
        rows,
        [55, 42, 66, 77, 70, 65, 62, 63],
        line=21.5,
        size=8.7,
    )
    p.paragraph(
        382,
        "直接识别包括明确的静态诊断、运行准备拒绝和放行检查。等待、设备异常与终验超时单列。22 个应交付输入之外，每种方法另有 S06 两个预期停止输入。",
        9,
        SUB,
        14.8,
    )
    p.sub(434, "三个机制各自做了什么")
    for i, (name, body) in enumerate(
        [
            (
                "A1  领域绑定",
                "移除后 12 个参数或接口缺陷仍有 4 个被基础字段检查拒绝。余下 6 个到设备调用才报错，1 个等待超时，S01 的错误载荷签名完成原任务却违反契约。",
            ),
            (
                "A2  身份关联",
                "改为按活动设备匹配后，6 次错配或过期反馈中有 5 次错误关联。未观察到后继动作早于真实完成。应区分关联错误与实际提前动作。",
            ),
            (
                "A3  放行检查",
                "M 主动拦截 3 项。S05 与 S08 确实避免了错误交付。S06 错格位原本也会被设备挡住，增益是明确定位并在放料请求前拒绝。",
            ),
        ]
    ):
        y = 463 + i * 73
        p.text(M, y, name, 10.3, ACCENT, True)
        p.paragraph(y + 17, body, 9.35, SUB, 15)
    p.sub(694, "取消与支路失败")
    p.paragraph(
        715,
        "安排 F2 的六组方法均在三个场景确认停止。另三个场景保留工件或交接载荷并请求人工处置，未确认全部资源可以释放。S14 只在两台带件主轴有实测转动重叠后才注入支路失败。",
        9.8,
        SUB,
        16,
    )
    for page, subset in enumerate((FOCUS[:3], FOCUS[3:])):
        p.start(
            "60 个输入的逐例结果 · " + ("上" if page == 0 else "下"),
            "结果矩阵  " + str(page + 1) + " / 2",
        )
        p.paragraph(
            105,
            "每行是一份共同输入。O 原任务，V1 改名，V2 和 V3 合规变更，D1 参数，D2 接口，D3 次序，D4 工序，F1 错配反馈，F2 运行中止。每个单元格取同一组合三轮核对后的结论。",
            9.55,
        )
        rows = []
        for s in subset:
            for v in TITLES:
                rows.append(
                    [
                        s + "-" + v,
                        *[lookup[s, v, m]["verdict"] if (s, v, m) in lookup else None for m in GROUPS],
                    ]
                )
        p.table(
            146,
            ["编号", *[DISPLAY.get(m, m) for m in GROUPS]],
            rows,
            [58] + [51] * 9,
            line=17.1,
            size=8.1,
            styles=True,
        )
        p.text(M, 698, "读表说明", 10.5, INK, True)
        p.paragraph(
            717,
            "执行前含字段、绑定与准备阶段。拦截指具名放行拒绝且无违规动作。间接指等待、终验等非直接暴露。签名错表示物理交付完成但载荷绑定违反契约。",
            9,
            SUB,
            14,
        )
        p.paragraph(
            755,
            "过滤含识别旧反馈后维持预期结果。阻塞停表示没有错误推进但原任务受阻。待处置表示保留支承而停止确认不完整。横线表示未安排该方法与用例组合。",
            9,
            SUB,
            14,
        )
    p.start("变更、补充对照与复核入口", "E4  /  证据范围")
    p.sub(115, "工程变更")
    p.paragraph(
        138,
        "六个标识改名、六个子订单、四个参数调整、一个新增等待和一个分度工艺改造。四种主方法共 72 次配对验收均符合预期，既有设备代码无需修改。恢复原订单后另有 24 项回归对照。生成的节点数不能换算成编程人时。",
    )
    p.sub(216, "控制器冻结后的四项新输入")
    extra = d.get("transfer", [])
    timings = []
    for scene, name in [
        ("S03", "三瓶交接"),
        ("S05", "加工周期 2.5 秒"),
        ("S06", "两件完整出入库"),
        ("S14", "第二台车床周期 24 秒"),
    ]:
        data = {q["method"]: q for q in extra if q["scene"] == scene}
        timings.append(
            [
                scene,
                name,
                *[f'{data[m]["ticks"]:,}' if m in data else "—" for m in ("M0", "M", "B1", "B2")],
            ]
        )
    p.table(
        234,
        ["场景", "新输入", "M0 tick", "M tick", "B1 tick", "B2 tick"],
        timings,
        [45, 161, 71, 71, 71, 71],
        line=22,
    )
    p.paragraph(367, "各组在同一任务下比较。额外输入属于同场新参数，未由独立人员组织盲测。", 9.5, MUTED)
    p.sub(411, "SkiROS2 核心与独立 ST 功能块")
    p.paragraph(
        432,
        "原始 SkiROS2 核心在离线适配下完成 S03、S08 的八个合规输入。它沿用公共设备条件，未启动 ROS 远程世界模型与规划服务。未配置跨步放行检查时，删除焊接的四件仍发生错交。",
    )
    p.paragraph(
        495,
        "用 Open-Industry 软件解释器扫描独立手写的 ST。S01 单盘分拣用时 14,750 tick，S08 单件焊接用时 2,314 tick。跳过焊接后仍发生一次错误交付。单件、单盘均不与整批 tick 直接排名。",
    )
    p.sub(571, "复核说明")
    p.paragraph(
        593,
        "独立验收覆盖 13 个手写正反例、39 个短语义与协议例、10 组外部框架开环序列。另在 18 场合格账本副本上分别改动一项要求对应的证据，86 次均被识别。这是针对所选反例的评分器检查。",
    )
    p.box(M, 663, WIDTH, 105, BG, 6)
    p.text(M + 12, 686, "同目录的详细材料", 10.5, ACCENT, True)
    p.paragraph(
        707,
        "report.html 可筛选全部输入并打开逐件凭证。README.md 说明分母、消融与局限。matrix.csv 保存方法和用例结果。runs.csv 将批次、轮次映射到 evidence.zip 内的物理记录。checksums.sha256 用于文件校验。",
        9.6,
        SUB,
        16,
        M + 12,
        WIDTH - 24,
    )
    p.done()


if __name__ == "__main__":
    create(Path(sys.argv[1]))
