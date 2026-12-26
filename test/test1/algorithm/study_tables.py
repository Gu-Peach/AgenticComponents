"""Generate the data tables for §2.3.1 and §2.3.3 from checked experiment records."""
from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from html import escape
from pathlib import Path
from statistics import mean
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from chapter_table import RESULTS, table_rows
from step_coverage import CONTROLS, GROUPS

COVER = "表 2-8　18 个场景的工步类型与单轮设备请求数"
CROSS = "表 2-11　工作台与 OpenPLC 的动作匹配和执行时间"
OUT = RESULTS / "工步覆盖与跨平台验证三线表.docx"


@dataclass
class Exhibit:
    title: str
    headers: list[str]
    data: list[list[str]]
    widths: list[int]
    note: str
    # A repeated platform label is represented by a single vertically merged cell.
    block: int = 1


def read_rows(name):
    with (RESULTS / name).open(encoding="utf-8-sig", newline="") as fp:
        return list(csv.DictReader(fp))


def coverage():
    names = {r[0]: r[1] for r in table_rows()[1:]}
    flags = (*CONTROLS, *GROUPS)
    records = read_rows("step_coverage.csv")
    if [r["scene"] for r in records] != list(names):
        raise ValueError("Scene inventory and step coverage differ")
    data = []
    for r in records:
        sid = r["scene"]
        marks = ["✓" if int(r[c]) else "" for c in flags]
        data.append([sid + " " + names[sid], *marks, r["requests"]])
    data.append(["合计", *[str(sum(int(r[c]) for r in records)) for c in (*flags, "requests")]])
    return Exhibit(COVER, ["场景及任务", "顺序", "重复", "并行", "输送", "抓放", "定位",
                          "分度", "加工", "人工", "请求数"], data, [44] + [12]*9 + [18],
        "注　✓ 表示参考程序含该类工步。前三列工步为控制结构，后六列为行为调用类别。"
        "合计行给出各类工步覆盖的场景数和单轮请求总数。S06 的 30 次请求统计至受控停止。")


def cross():
    groups = defaultdict(list)
    for record in read_rows("platform_metrics.csv"):
        groups[record["case_id"]].append(record)
    cases = [s+"-"+c for s in ("S01", "S08") for c in ("O", "C1", "C2", "C3")]
    data = []
    for backend, name in (("N", "自研引擎"), ("P", "OpenPLC")):
        for case in cases:
            rows = groups[case]
            if sorted(r["rep"] for r in rows) != ["1", "2", "3"]:
                raise ValueError("Missing repetitions for "+case)

            def stable(col):
                v, = {r[backend+"_"+col] for r in rows}
                return v

            if stable("complete") != "True" or stable("bad_units") != "0":
                raise ValueError("Review nominal trial verdicts before reporting")
            n = sum(int(r["positions"]) for r in rows)
            scores = [sum(int(r[k]) for r in rows) for k in ("sequence_matches","argument_matches")]
            seq, args = [("100%" if num == n else f"{100*num/n:.2f}%") for num in scores]
            delta = "—"
            if scores[0] == n:
                diff = sum(Decimal(r["mean_abs_delta_ms"]) * int(r["positions"]) for r in rows) / n
                delta = "0" if diff == 0 else f"{diff:.3f}"
            if backend == "N":
                seq = args = delta = "—"
            wall = mean(Decimal(r[backend+"_wall_s"]) for r in rows)
            data.append([name, case.replace("-C", "-Δ"), stable("actions"),
                         stable("out")+"/"+stable("required"), seq, args,
                         f'{Decimal(stable("sim_s")):.3f}', f'{wall:.3f}', delta])
    return Exhibit(CROSS, ["平台", "输入", "请求数", "交付量\n/要求量", "序列\n匹配率",
                           "参数\n匹配率", "仿真时长\n(s)", "整轮耗时\n(s)", "平均时差\n(ms)"],
                   data, [21, 18, 16, 20, 17, 17, 20, 20, 21],
        "注　自研引擎为参照，横线表示不作自身比较。O 为原任务，Δ1 至 Δ3 依次为工步改名、"
        "批量变更和设备参数或工艺变更。请求数和交付量按单轮计，交付单位为件。整轮耗时取三次冷启动运行的均值，"
        "含启动、通信和记录开销。平均时差按两端对应动作在仿真时钟上的提交时刻计算。", len(cases))


def html(ex):
    """Only this table overrides the vault theme. No CSS snippet is needed."""
    table = ("width:100%;border-collapse:collapse;border-spacing:0;background:none;"
             "border:0;border-top:1.5pt solid #000;border-bottom:1.5pt solid #000;"
             "--table-border-width:0px;--table-header-border-width:0px;"
             "--table-header-background:transparent;--table-row-alt-background:transparent;"
             "--table-column-alt-background:transparent;font-size:0.90em;")
    out = [f'<table style="{table}">', '<thead>']
    for row, values in enumerate([ex.headers, *ex.data]):
        header = row == 0
        last = row == len(ex.data) and ex.block == 1
        rule = "background:none"
        if header:
            rule += ";border-bottom:0.75pt solid #000"
        if last or (row > 1 and ex.block > 1 and (row-1) % ex.block == 0):
            rule += ";border-top:0.75pt solid #000"
        tr = [f'<tr style="{rule}">']
        for col, val in enumerate(values):
            tag, span = ("th" if header else "td"), ""
            if ex.block > 1 and not header and col == 0:
                if (row-1) % ex.block:
                    continue
                span = f' rowspan="{ex.block}"'
            align = "left" if not col and ex.block == 1 else "center"
            sty = f"border:0;text-align:{align};background:none;padding:0.24em 0.20em;vertical-align:middle"
            if last or span:
                sty += ";font-weight:600"
            text = escape(val).replace("\n","<br>")
            tr.append(f'<{tag}{span} style="{sty}">{text}</{tag}>')
        out.append("".join(tr)+"</tr>")
        if header:
            out += ["</thead>", "<tbody>"]
    return "\n".join(out+["</tbody>", "</table>"])


def word(exhibits):
    from docx import Document
    from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH as Align
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor

    doc = Document()
    doc.core_properties.title = "工步覆盖与跨平台验证"
    doc.core_properties.author = "Agentic Components"
    pg = doc.sections[0]
    pg.page_width, pg.page_height = Mm(210), Mm(297)
    pg.left_margin = pg.right_margin = pg.top_margin = pg.bottom_margin = Mm(20)

    def write(p, val, size, bold=False, left=False):
        p.alignment = Align.LEFT if left else Align.CENTER
        pf = p.paragraph_format
        pf.space_before = pf.space_after = Pt(0)
        pf.line_spacing = 1.1
        r = p.add_run(val)
        r.font.name = "Segoe UI Symbol" if val == "✓" else "Times New Roman"
        r._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"),"Segoe UI Symbol" if val == "✓" else "宋体")
        r.font.color.rgb = RGBColor(0, 0, 0)
        r.font.size, r.bold = Pt(size), bold

    def edge(parent, side, size):
        rule = OxmlElement("w:"+side)
        rule.set(qn("w:val"), "single" if size else "nil")
        if size:
            rule.set(qn("w:sz"),str(size))
            rule.set(qn("w:color"),"000000")
        parent.append(rule)

    for index, ex in enumerate(exhibits):
        p = doc.add_paragraph()
        write(p, ex.title, 12, True)
        p.paragraph_format.page_break_before = index > 0
        p.paragraph_format.space_after = Pt(10)
        p.paragraph_format.keep_with_next = True
        tab = doc.add_table(rows=len(ex.data)+1,cols=len(ex.headers))
        tab.alignment, tab.autofit = WD_TABLE_ALIGNMENT.CENTER, False
        borders = OxmlElement("w:tblBorders")
        for side in ("top","bottom","insideH","insideV","left","right"):
            edge(borders,side,12 if side in ("top","bottom") else 0)
        tab._tbl.tblPr.insert_element_before(borders, "w:tblLayout","w:tblLook")
        margins = OxmlElement("w:tblCellMar")
        for side in ("left", "right"):
            margin = OxmlElement("w:"+side)
            margin.set(qn("w:w"),"20")
            margin.set(qn("w:type"),"dxa")
            margins.append(margin)
        tab._tbl.tblPr.insert_element_before(margins, "w:tblLook")
        for col, w in zip(tab.columns, ex.widths, strict=True):
            col.width = Mm(w)

        for i, (row, values) in enumerate(zip(tab.rows,[ex.headers,*ex.data],strict=True)):
            row.height = Mm((11 if i else 14) if index else (10 if i else 12))
            pr = row._tr.get_or_add_trPr()
            pr.append(OxmlElement("w:cantSplit"))
            if not i:
                pr.append(OxmlElement("w:tblHeader"))
            total = i==len(ex.data) and ex.block==1
            split = total or (i>1 and ex.block>1 and (i-1)%ex.block==0)
            for j,(cell,v,w) in enumerate(zip(row.cells,values,ex.widths,strict=True)):
                cell.width = Mm(w)
                cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
                if not i or split:
                    rule = OxmlElement("w:tcBorders")
                    edge(rule, "bottom" if not i else "top", 6)
                    cell._tc.get_or_add_tcPr().insert_element_before(rule,"w:vAlign")
                if ex.block>1 and not j and i:
                    prop = OxmlElement("w:vMerge")
                    prop.set(qn("w:val"),"restart" if (i-1)%ex.block==0 else "continue")
                    cell._tc.get_or_add_tcPr().insert_element_before(prop,"w:tcBorders","w:vAlign")
                    if (i-1)%ex.block:
                        continue
                write(cell.paragraphs[0],v,10 if not index else 10.5,
                      not i or total or (index and not j),not j and not index)
        note=doc.add_paragraph()
        write(note,ex.note,9.5,left=True)
        note.paragraph_format.space_before = Pt(9)
    doc.save(OUT)


def check(exhibits):
    with ZipFile(OUT) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    for tab, ex in zip(root.findall(".//"+w+"tbl"), exhibits, strict=True):
        for i,(tr,expected) in enumerate(zip(tab.findall(w+"tr"),[ex.headers,*ex.data],strict=True)):
            row = ["".join(n.text or "" for n in tc.iter(w+"t")) for tc in tr.findall(w+"tc")]
            if i and ex.block>1 and (i-1)%ex.block and not row[0]:
                row[0] = ex.data[i-1][0]
            if row != [s.replace("\n","") for s in expected]:
                raise ValueError(f"Inconsistent table row {ex.title} {i}")
        if any(True for _ in tab.iter(w+"shd")):
            raise ValueError("Unexpected fill in a table")
    print("Verified 18 step profiles and 8 inputs on each of two platforms.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--check",action="store_true")
    cli.add_argument("--html-dir",type=Path,help="Export Obsidian table fragments")
    args = cli.parse_args()
    exhibits = [coverage(),cross()]
    if args.html_dir:
        args.html_dir.mkdir(parents=True,exist_ok=True)
        for number,ex in zip((8,11),exhibits):
            (args.html_dir/f"table2-{number}.html").write_bytes(html(ex).encode())
    if not args.check and not args.html_dir:
        word(exhibits)
    if args.check or not args.html_dir:
        check(exhibits)
