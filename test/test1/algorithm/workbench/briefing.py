"""Printable six-page summary, typeset directly from the same release JSON as the HTML report."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics as fonts
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from analysis_tables import DISPLAY, TITLES
from collect import METHODS
from paper import ablations, findings, order_table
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
BLACK = "#000000"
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
        for token in re.findall(r"[A-Za-z0-9Δ]+(?:[./,_-][A-Za-z0-9]+)*[+%]?|.", val):
            if fonts.stringWidth(line + token, "Sans", size) > width - 6 and token not in "、，。！？」）%”":
                self.text(x, y, line, size, color)
                line = ""
                y += leading
            if line or token.strip():
                line += token
        self.text(x, y, line, size, color)
        return y + leading

    def start(self, title, kicker, plain=False):
        if self.number:
            self.canvas.showPage()
        self.number += 1
        c = self.canvas
        c.bookmarkPage("part" + str(self.number))
        c.addOutlineEntry(title, "part" + str(self.number))
        if not plain:
            self.box(0, 0, W, 6, ACCENT)
            self.box(M, 47, WIDTH, 0.7, LINE)
            self.box(M, H - 47, WIDTH, 0.7, LINE)
        self.text(M, 35, "AGENTIC COMPONENTS    /    TEST 01", 8.6, BLACK if plain else ACCENT, True)
        self.text(W - M, 35, "工作台仿真     ·     " + kicker, 8.6, BLACK if plain else SUB, False, "right")
        self.text(M, 81, title, 20, BLACK if plain else INK, True)
        self.text(
            M, H - 26, "设备行为契约与工艺 DSL     /     0.4 工作台仿真     /     60 Hz", 8.1, BLACK if plain else MUTED
        )
        self.text(W - M, H - 26, f"{self.number:02}   /   06", 9, BLACK if plain else INK, True, "right")

    def sub(self, y, title):
        self.box(M, y - 11, 3, 13, ACCENT)
        self.text(M + 10, y, title, 12.2, INK, True)

    def table(self, top, heading, rows, widths, line=20, size=9.2, styles=None, three_rules=False):
        scaled = [WIDTH * v / sum(widths) for v in widths]
        if top + line * (len(rows) + 1) > H - 49:
            raise ValueError("table overflow")
        for i, values in enumerate([heading, *rows]):
            if len(values) != len(widths):
                raise ValueError("row width")
            x = M
            y = top + i * line
            if not three_rules:
                fill = INK if not i else ("#f0f5f7" if i % 2 else WHITE)
                self.box(M, y, WIDTH, line, fill)
            for j, (value, width) in enumerate(zip(values, scaled)):
                color = BLACK if three_rules else (WHITE if not i else INK)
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
                    not i or (not j and not three_rules),
                    "center",
                    width - 5.5,
                )
                x += width
            if styles and i and i % 10 == 0:
                self.box(M, y + line - 0.45, WIDTH, 0.6, "#a7bdc5")
        bottom = top + line * (len(rows) + 1)
        if three_rules:
            self.canvas.setStrokeColor(HexColor(BLACK))
            for y, weight in [(top, 1.2), (top + line, 0.6), (bottom, 1.2)]:
                self.canvas.setLineWidth(weight)
                self.canvas.line(M, H - y, W - M, H - y)
        else:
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
    full = {q["scene"]: q for q in d["scenes"] if q["method"] == "M"}
    lookup = {(q["scene"], q["case"], q["method"]): q for q in d["primary"]}
    groups = (*METHODS, "M-A1", "M-A2", "M-A3")
    key = json.loads((folder / "case-evidence.json").read_text(encoding="utf8"))
    p = Paper(folder / "实验结果册.pdf")
    p.start("设备行为契约与工艺 DSL", "2.3.1　实验场景与实验设置")
    p.paragraph(
        107,
        "18 个生产场景各有一份参考工艺、一份订单和独立任务书。先核验每场的原任务，再选取六场构造配对输入，用物理回执核对工序、交付和停止状态。",
        10.6,
    )
    for i, (big, small) in enumerate(
        [
            (str(len(IDS)), "原始订单"),
            (str(len(d["design"])), "配对输入"),
            (str(sum(tab[m]["cases"] for m in METHODS)), "六种方法的组合"),
            (str(sum(tab[m]["cases"] for m in groups[6:])), "三项消融的组合"),
        ]
    ):
        left = M + (WIDTH + 8) / 4 * i
        w = (WIDTH + 8) / 4 - 8
        p.box(left, 150, w, 61, "#eaf5f2" if i == 3 else BG, 5)
        p.text(left + 11, 177, big, 18, ACCENT if i == 3 else INK, True)
        p.text(left + 11, 198, small, 8.6, SUB)
    p.sub(243, "六个配对场景")
    p.table(
        258,
        ["场景", "原任务", "核验重点"],
        [
            ["S01", "3 盘 36 件双臂分拣", "两臂分别完成分拣，清空后才能发盘"],
            ["S03", "4 瓶双臂交接", "交接前后保持同一瓶的身份，瓶头朝下送出"],
            ["S05", "9 件加工后回槽", "逐件加工一次并归还原槽，完成后整盘出线"],
            ["S06", "4 件分层入库、出库", "核对库位和带载受阻后的支承与停止状态"],
            ["S08", "4 件分度焊接", "核对同件工件的加工凭证、焊接工具和工件接口"],
            ["S14", "6 件双机交替加工", "两机有重叠加工区间，共用机械臂优先卸料"],
        ],
        [55, 148, 315], line=23, size=9.6,
    )
    p.sub(456, "每个场景的十个输入")
    p.paragraph(479, "原任务 O 和三项合法变更 Δ1、Δ2、Δ3 构成四个合法输入。D1 至 D4 分别改变参数、接口、工步次序和工序或物料要求。F1 注入错配或过期反馈，F2 在运行中触发故障或取消。")
    p.paragraph(534, "每种方法在相同的 60 个输入上比较。每项消融保留 24 个合法输入，并只对与该机制有关的缺陷或故障做配对。三项消融分别覆盖 36、30 和 30 个输入。")
    p.sub(605, "如何计数")
    p.paragraph(628, "共 456 个方法与输入组合。76 组静态拒绝，2 组在运行准备时被拒绝。其余 378 组各做三轮物理回放，每组的三轮结果一致。重复回放只检验稳定性，每组只计一次。")
    p.box(M, 697, WIDTH, 69, "#eaf5f2", 4)
    p.text(M + 12, 718, "本册的证据范围", 10.5, ACCENT, True)
    p.paragraph(738, "本册收录第 2.3.2 节的整单仿真与第 2.3.4、2.3.5 节的方法比较和消融。第 2.3.3 节的自动 ST 生成和双端执行可在相邻的 OpenPLC 结果目录中复核。", 9.4, SUB, 15, M + 12, WIDTH - 24)
    orders = order_table(folder, d)
    p.start("工艺领域语言的编译与仿真执行验证", "2.3.2　自研平台", plain=True)
    p.paragraph(111, orders["summary"], 10.8, BLACK)
    p.paragraph(134, orders["method"], 10.2, BLACK)
    p.text(W / 2, 184, orders["caption"], 11.5, BLACK, True, "center")
    bottom = p.table(197, orders["columns"], orders["rows"], [60, 137, 87, 146, 95],
                     line=23.5, size=10.5, three_rules=True)
    p.paragraph(bottom + 21, orders["note"], 9.6, BLACK)
    p.paragraph(bottom + 58, "原工作台 M0 与完整方法 M 在同一场景的请求数、仿真步数和物理结果一致。"
                f"每种方法每轮执行共提交 {sum(x['requests'] for x in full.values()):,} 个设备请求。"
                f"{inv['calls']} 个静态调用点使用 {inv['typed']} 个设备行为声明，涉及 {inv['signatures']} 种调用签名，"
                f"其中 {inv['reused']} 种跨场景复用。", 10.2, BLACK)

    p.start("六种方法的缺陷检出与错误交付", "2.3.4　方法比较")
    p.paragraph(108, "B1 使用 SMACH 状态机，B2 使用 py_trees 行为树。B1+ 和 B2+ 分别手写了同等要求的放行检查。M0 为原工作台，M 加强请求身份核对和跨工步放行检查。")
    p.sub(164, "表 2-12　相同 24 个程序缺陷的检出结果")
    p.table(181, ["方法", "直接检出的缺陷", "直接检出率", "错交件数"],
            [[x["method"], ratio(x["direct"],x["defects"]), x["direct_percent"]+"%", x["incorrect"]]
             for x in findings(d)], [84,140,126,105], line=23, size=10.1)
    p.paragraph(366, "静态检查、运行准备或放行时明确指出缺陷，计为直接检出。等待超时、设备阻塞和终验超时不计入。每种方法的 24 个合法输入中，22 个完成交付，S06 原任务与改名版本均按预期停止。")
    p.sub(434, "两次漏加工试验的首个放行时刻")
    times = []
    for sid in ("S05", "S08"):
        event = key[sid + "-D4"]
        old, new = event["M0"], event["M"]
        times.append([sid + "-D4", f'{old["release_requests"][0]:,}', f'{old["delivery_ticks"][0]:,}',
                      len(old["bad_materials"]), f'{new["gate_tick"]:,}', len(new["bad_materials"])])
    p.table(451, ["输入", "M0 首次放行", "M0 首次交付", "M0 错交件数", "M 首次拦截", "M 错交件数"],
            times, [75,94,94,91,89,82], line=24, size=9.6)
    p.paragraph(545, "时刻以仿真步计。S05 去掉机加工后，九件毛坯仍可回到原槽并随盘出线。S08 去掉焊接后，四件物料仍可逐件交付。M 在发盘或卸料前检查同件物料的加工凭证，拒绝了首个违规请求。")
    p.paragraph(611, "S08 中，M0 到第 " + f"{lookup['S08','D4','M0']['first_tick']:,}" +
                " 步才报终验超时，四件已全部送达。M 拦截后，首件留在转台上。")
    p.box(M, 686, WIDTH, 81, "#eaf5f2", 4)
    p.text(M + 12, 708, "手写检查同样避免错交", 10.5, ACCENT, True)
    p.paragraph(730, "B1+、B2+ 与 M 均避免了 13 件错交。该结果支持在放行前核对逐件加工凭证，尚不足以推断控制结构本身具有普遍优势。", 9.8, SUB, 16, M + 12, WIDTH - 24)

    p.start("三项机制的配对消融", "2.3.5　逐项移除")
    p.paragraph(108, "每次只弱化或关闭一项机制，保留其他行为和独立任务书。按场景、输入逐一匹配各自的完整方法 M，分母只包含受测的缺陷或故障。")
    p.sub(164, "表 2-13　三项机制在共同输入上的结果")
    rows = []
    labels = [("A1  领域绑定", "D1、D2", "直接检出"),
              ("A2  请求身份核对", "F1", "错误关联"),
              ("A3  跨工步放行", "D4", "错交件数")]
    for desc, entry in zip(labels, ablations(d)):
        values = [str(entry[k]) + " 件" if entry["metric"] == "bad_units" else ratio(entry[k], entry["cases"])
                  for k in ("M", "ablated")]
        rows.append([*desc, *values])
    p.table(181, ["机制", "受测输入", "判据", "M", "移除机制后"], rows,
            [137,85,95,80,105], line=26, size=10)
    for i, (title, body) in enumerate([
        ("A1　参数和接口绑定",
         "弱化领域绑定后，基础字段检查仍能拒绝 4 个缺陷。其余 8 个中，6 个在设备调用时才报错，1 个等待超时。S01-D2 虽完成了实际交付，载荷仍绑定到错误的实例签名。"),
        ("A2　成功反馈的请求身份",
         "仅按活动设备匹配成功反馈时，6 个输入中有 5 个产生错误关联。本批次没有观察到后继动作提前提交。错误关联与实际提前动作分别核验。"),
        ("A3　跨工步放行",
         "关闭放行检查后，D4 中提交前拦截由 3/6 降至 0/6。S05 和 S08 再次出现共 13 件错交。S06 的错误库位仍由设备交接层阻止，因此没有再增加错交件数。"),
    ]):
        p.sub(327 + i * 105, title)
        p.paragraph(351 + i * 105, body)
    p.sub(654, "如何查到具体回执")
    p.paragraph(677, "在 report.html 的逐例查询中按场景与输入筛选，单击判定查看放行、故障和逐件证据。用 runs.csv 中的 path 在 evidence.zip 内定位原始记录。每个摘要对应的重复轮次各自登记。")
    p.paragraph(746, "以下两页完整列出 60 个输入。横线表示该消融没有安排这一输入。", 9.6, MUTED)
    for page, subset in enumerate((FOCUS[:3], FOCUS[3:])):
        p.start(
            "60 个输入的逐例结果 · " + ("上" if page == 0 else "下"),
            "结果矩阵  " + str(page + 1) + " / 2",
        )
        p.paragraph(
            105,
            "每行是一份共同输入。O 原任务，Δ1 改名，Δ2 和 Δ3 合法变更，D1 参数，D2 接口，D3 次序，D4 工序，F1 错配反馈，F2 运行中止。静态拒绝记录一次，其余各核对三轮。",
            9.55,
        )
        rows = []
        for s in subset:
            for v in TITLES:
                rows.append(
                    [
                        s + "-" + v.replace("V", "Δ"),
                        *[lookup[s, v, m]["verdict"] if (s, v, m) in lookup else None for m in groups],
                    ]
                )
        p.table(
            146,
            ["编号", *[DISPLAY.get(m, m) for m in groups]],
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
    p.done()


if __name__ == "__main__":
    create(Path(sys.argv[1]))
