"""Table 2-10. Source the two decisions independently from the workbench release."""
from __future__ import annotations

import argparse
import csv
import json
from html import escape
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

RESULTS = Path(__file__).resolve().parents[1] / "results"
WB = RESULTS / "workbench"
OUT = RESULTS / "表2-10-代码编译与任务完成情况.docx"
TITLE = "表 2-10　18 个场景的代码编译与任务完成情况"
HEADERS = ["场景", "工艺任务", "编译结果", "实际交付量 / 要求量", "任务结果"]
NOTE = "注　交付量按各场景任务书规定的单位统计。S06 的前三件已入库，尚无工件出库，整单计为未完成。"


def table_rows():
    with (WB / "scenes.csv").open(encoding="utf-8-sig", newline="") as stream:
        trials = [r for r in csv.DictReader(stream) if r["method"] == "M"]
    builds = json.loads((WB / "environment.json").read_text(encoding="utf-8-sig"))["original_builds"]
    if sorted(r["scene"] for r in trials) != [f"S{i:02d}" for i in range(1, 19)]:
        raise ValueError("Expected 18 unique original orders")
    # Use the task titles shown next to the scene thumbnails in Figure 2-14(b).
    overview, = (RESULTS / "figures").glob("图2-14b-*.svg")
    labels = ["".join(t.itertext()).strip() for t in ET.parse(overview).iter() if t.tag.endswith("}text")]
    output = [HEADERS]
    for trial in sorted(trials, key=lambda x: x["scene"]):
        sid = trial["scene"]
        entry = builds[sid]
        compiled = bool(entry["published"]) and entry["41"] == entry["73"] == entry["published"]
        name = labels[labels.index(sid) + 1]
        if trial["consistent"] != "True":
            raise ValueError(f"Show differing repeats separately for {sid}")
        output.append([sid, name, "通过" if compiled else "未通过",
                       f"{trial['delivered']} / {trial['required']} {trial['unit']}",
                       "完成" if trial["complete"] == "True" else "未完成"])
    return output


def obsidian_table(rows):
    # Obsidian's normal table grid is disabled only for this element.
    style = ("width:100%;margin:0 auto;border-collapse:collapse;border-spacing:0;"
             "border:0;border-top:1.5pt solid #000;border-bottom:1.5pt solid #000;"
             "background:none;--table-border-width:0px;--table-header-border-width:0px;"
             "--table-row-alt-background:transparent;--table-column-alt-background:transparent;"
             "--table-header-background:transparent;--table-background:transparent;")
    def cells(tag, values):
        return "".join(f'<{tag} style="text-align:center;border:0;background:none">{escape(s)}</{tag}>' for s in values)
    lines = [f'<table style="{style}">', '<thead>',
             '<tr style="border-bottom:0.75pt solid #000;background:none">'+cells("th", rows[0])+'</tr>',
             '</thead>', '<tbody>']
    lines.extend('<tr style="background:none">'+cells("td", row)+'</tr>' for row in rows[1:])
    return "\n".join([*lines, '</tbody>', '</table>'])


def word_table(rows):
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT, WD_ROW_HEIGHT_RULE
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor

    doc = Document()
    doc.core_properties.title = TITLE
    doc.core_properties.author = "Agentic Components"
    page = doc.sections[0]
    page.page_width, page.page_height = Mm(210), Mm(297)
    page.left_margin = page.right_margin = Mm(25)
    page.top_margin = page.bottom_margin = Mm(25)
    def text(p, value, size, *, bold=False, center=True):
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER if center else WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.line_spacing = 1.1
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        run = p.add_run(value)
        run.font.name = 'Times New Roman'
        run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "宋体")
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = RGBColor(0, 0, 0)

    def border(parent, name, width=0):
        rule = OxmlElement("w:"+name)
        rule.set(qn("w:val"), "single" if width else "nil")
        if width:
            rule.set(qn("w:sz"), str(width))
            rule.set(qn("w:color"), "000000")
        parent.append(rule)

    caption = doc.add_paragraph()
    text(caption, TITLE, 12, bold=True)
    caption.paragraph_format.space_after = Pt(10)
    caption.paragraph_format.keep_with_next = True
    tbl = doc.add_table(rows=len(rows), cols=len(HEADERS))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    borders = OxmlElement("w:tblBorders")
    for side in ["top","left","bottom","right","insideH","insideV"]:
        border(borders, side, 12 if side in ("top","bottom") else 0)
    tbl._tbl.tblPr.insert_element_before(borders, "w:tblLayout", "w:tblLook")
    widths = (18, 45, 25, 45, 27)
    for col, width in zip(tbl.columns, widths):
        col.width = Mm(width)
    for idx, (row, values) in enumerate(zip(tbl.rows, rows)):
        row.height = Mm(10 if idx else 11)
        row.height_rule = WD_ROW_HEIGHT_RULE.AT_LEAST
        pr = row._tr.get_or_add_trPr()
        pr.append(OxmlElement("w:cantSplit"))
        if idx == 0:
            pr.append(OxmlElement("w:tblHeader"))
        for cell, val, width in zip(row.cells, values, widths):
            cell.width = Mm(width)
            if not idx:
                edge = OxmlElement("w:tcBorders")
                border(edge, "bottom", 6)
                cell._tc.get_or_add_tcPr().append(edge)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            text(cell.paragraphs[0], val, 10.5, bold=not idx)
    note = doc.add_paragraph()
    text(note, NOTE, 9.5, center=False)
    note.paragraph_format.space_before = Pt(8)
    doc.save(OUT)


def check(rows):
    with ZipFile(OUT) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    ns = {"w":"http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    table, = root.findall(".//w:tbl", ns)
    values = [["".join(t.text or "" for t in c.findall(".//w:t",ns))
               for c in r.findall("w:tc",ns)] for r in table.findall("w:tr",ns)]
    if values != rows or table.findall('.//w:shd', ns):
        raise ValueError("Unexpected values or cell fill")
    borders = table.find("w:tblPr/w:tblBorders",ns)
    def rule(elem, width):
        prop = "{"+ns['w']+"}"
        return (elem is not None and elem.get(prop+"val") == "single" and
                elem.get(prop+"color") == "000000" and int(elem.get(prop+"sz")) == width)
    for name in ["top","bottom"]:
        if not rule(borders.find('w:'+name,ns),12):
            raise ValueError("Missing outside rule")
    for name in ["left","right","insideH","insideV"]:
        if borders.find("w:"+name,ns).get("{"+ns['w']+"}val") != "nil":
            raise ValueError("Extra grid line")
    rules = table.findall(".//w:tcBorders/*", ns)
    if len(rules)!=5 or not all(rule(r,6) for r in rules) or table.findall("w:tr",ns)[0].findall(".//w:tcBorders/w:bottom",ns) != rules:
        raise ValueError("Header rule differs")
    print("Verified table 2-10: 18 orders, five columns, three black horizontal rules.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--html", type=Path, help="Write only the inline table markup to the named file")
    args = parser.parse_args()
    rows = table_rows()
    if args.html:
        args.html.write_bytes(obsidian_table(rows).encode())
    elif not args.check:
        word_table(rows)
    if not args.html or args.check:
        check(rows)
