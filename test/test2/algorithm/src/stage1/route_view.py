"""把第一阶段的设备序列绘制成 SVG，按段标出载荷、逐台设备的顺序、前序编号和交付去向。"""
import xml.etree.ElementTree as ET

from .capture_views import label_font


def write_route(folder, manifest, plan):
    """按模型返回的顺序编号路线段，将 after 中的段 ID 换成对应图上编号，写出 device-route.svg。"""
    width = 1180
    svg = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", width=str(width), role="img")
    ET.SubElement(svg, "title").text = manifest["name"] + " · 候选设备路线"
    ET.SubElement(svg, "style").text = (
        'text {font-family:"Microsoft YaHei","Noto Sans CJK SC",sans-serif;fill:#163344}'
        '.heading {font-size:27px;font-weight:bold}.note {font-size:15px;fill:#516671}'
        '.subject {font-size:18px}.node {font-size:16px;font-weight:bold;fill:#125d59}')

    def text_at(parent, x, y, style, value):
        ET.SubElement(parent, "text", x=str(x), y=str(y), attrib={"class": style}).text = value

    ET.SubElement(svg, "rect", width="100%", height="100%", fill="#ffffff")
    text_at(svg, 24, 39, "heading", manifest["name"])
    routes = plan["routes"]
    text_at(svg, 24, 69, "note", f"第一阶段 · {len(routes)} 段候选路线　　箭头表示本段设备顺序，前序编号对应依赖的路线段。")
    index = {route["id"]: i for i, route in enumerate(routes, 1)}
    face, small = label_font(18), label_font(16, True)
    y = 89
    for i, route in enumerate(routes, 1):
        row = ET.SubElement(svg, "g", attrib={"data-route": route["id"]})
        ET.SubElement(row, "path", d=f"M24 {y} H{width-24}", stroke="#c6d4d9", fill="none")
        parents = "、".join(f"{index[k]:02d}" for k in route["after"])
        text_at(row, 24, y+25, "note", f"{i:02d}　{route['id']}　　 " + ("前序 " + parents if parents else "起始段"))
        y += 52
        line = ""
        for char in route["subject"]:
            if line and face.getlength(line + char) > width - 70:
                text_at(row, 24, y, "subject", line)
                y += 25
                line = ""
            line += char
        text_at(row, 24, y, "subject", line)
        x = 24
        for j, device in enumerate(route["devices"]):
            if j:
                text_at(row, x + 3, y + 31, "note", "→")
                x += 30
            w = int(small.getlength(device)) + 25
            ET.SubElement(row, "rect", x=str(x), y=str(y+11), width=str(w), height="29",
                          rx="5", fill="#e6f3ef", stroke="#afcfc6")
            text_at(row, x+12, y+32, "node", device)
            x += w
        if route.get("destination"):
            text_at(row, x+22, y+32, "note", "去向　" + route["destination"])
        y += 56
    svg.set("height", str(y))
    svg.set("viewBox", f"0 0 {width} {y}")
    folder.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(svg).write(folder / "device-route.svg", encoding="utf-8", xml_declaration=True)
