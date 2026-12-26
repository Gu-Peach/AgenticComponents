"""Read-only acceptance check against the thesis inputs and the existing SceneParser."""
from __future__ import annotations

import csv
from collections import Counter
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys
from xml.etree import ElementTree as ET

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
DATA = HERE.parent / "dataset" / "scenes"
PUBLISHED = REPO / "apps" / "public" / "scene"
OUTPUT = HERE / "output"
SVG = "{http://www.w3.org/2000/svg}"


def read(path):
    return path.read_text(encoding="utf-8-sig")


def require(value, message):
    if not value:
        raise ValueError(message)


def walk(node):
    """Traverse only structural fields. Data such as select(..., kind=...) are not nodes."""
    yield node
    for child in node.get("children", []):
        yield from walk(child)
    if "body" in node:
        yield from walk(node["body"])
    for case in node.get("cases", []):
        yield from walk(case["body"])
    if "otherwise" in node:
        yield from walk(node["otherwise"])


def verify_svg(sid, nodes):
    tree = ET.parse(OUTPUT / "svg" / (sid + ".svg"))
    groups = list(tree.iter(SVG + "g"))
    boxes = [g for g in groups if g.get("class") == "node"]
    arcs = [g for g in groups if g.get("class") == "arc"]
    names = [(n["id"], n["device"]["name"] + "." + n["behavior"])
             for n in nodes if n["kind"] == "invoke"]
    drawn = [(g.get("data-id"), g.findtext(SVG + "text")) for g in boxes]
    require(drawn == names, sid + " action identities, labels or source order")
    require(sum(1 for g in tree.iter(SVG + "rect") if g.get("class") == "outline") == len(names),
            sid + " control-only nodes must not draw rectangles")
    require({g.get("data-id") for g in arcs} == {n["id"] for n in nodes if n["kind"] == "repeat"},
            sid + " missing loop")
    require(all(re.fullmatch(r"×[0-9]+", a.findtext(SVG + "text", "")) for a in arcs),
            sid + " expected finite, known counts for these inputs")
    for el in tree.iter():
        if el.tag == SVG + "rect" and el.get("class") == "outline":
            require(el.get("fill") == "#FFCC00" and el.get("stroke") == "#000",
                    sid + " expected a yellow action box with a black outline")
        else:
            require(el.get("fill") in (None, "none", "#000", "#fff")
                    and el.get("stroke") in (None, "none", "#000"),
                    sid + " unexpected colour outside an action box")
    require(len(list(tree.iter(SVG + "text"))) == len(boxes) + len(arcs), sid + " extra labels")


def main():
    subprocess.run(["node", str(HERE / "build.mjs"), "--check"], check=True)
    path = sys.path.copy()
    try:
        compiler = runpy.run_path(str(REPO / "apps/scripts/build-scene-catalog.py"))
    finally:
        sys.path[:] = path
    parser = compiler["SceneParser"]
    manifest = json.loads(read(DATA / "manifest.json"))
    ids = [row["scene"] for row in manifest]
    require(ids == [f"S{i:02d}" for i in range(1, 19)], "Expected S01–S18")
    require(sorted(p.stem for p in (OUTPUT / "svg").glob("*.svg")) == ids, "Unexpected SVG list")
    with (OUTPUT / "summary.csv").open(encoding="utf-8-sig", newline="") as stream:
        summary = list(csv.DictReader(stream))
    source = re.search(r'<script id="source" type="application/json">(.*?)</script>',
                       read(OUTPUT / "index.html"), re.S)
    require(source, "Missing embedded dataset")
    embedded = json.loads(source[1])
    inventory = json.loads(read(HERE.parent / "results/workbench/e1-inventory.json"))["scenes"]
    totals = Counter()
    for sid, report, row in zip(ids, summary, embedded, strict=True):
        # Do not run process.py. Only the repo compiler is loaded as code.
        src = read(DATA / sid / "process.py")
        fresh = parser(src, "process.py").compile()
        published = json.loads(read(PUBLISHED / sid / ".generated/scene.bundle.json"))["process"]
        require(sid == report["scene"] == fresh["scene_id"] == row["id"], sid + " identity")
        require(fresh["body"] == published["body"] == row["body"], sid + " source/IR mismatch")
        require(row["task"] == published["task"] and row["source"] == src, sid + " task or DSL")
        nodes = list(walk(fresh["body"]))
        counts = Counter(n["kind"] for n in nodes)
        require(counts == Counter(inventory[sid]["controls"]), sid + " inventory mismatch")
        require(len(nodes) == int(report["nodes"]), sid + " node total")
        for k in ("seq", "par", "repeat", "branch", "invoke"):
            require(counts[k] == int(report[k]), sid + " count: " + k)
        verify_svg(sid, nodes)
        totals.update(counts)
    print("Verified source → IR → HTML and SVG:", len(ids), "scenes,", totals.total(), "nodes", dict(totals))


if __name__ == "__main__":
    main()
