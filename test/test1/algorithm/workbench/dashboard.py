"""Ship an offline, data-driven report. No telemetry or external files are needed to browse a case."""

from __future__ import annotations
import json
from pathlib import Path
from common import HERE, WORK, load
from analysis_tables import DISPLAY, LABELS, VERDICTS, DIAG, TITLES, UNITS


def render(folder, data=None):
    study = data or load(folder / "summary.json")
    focus = load(HERE.parents[1] / "dataset/workbench/实验用例矩阵.json")
    goals = {d["id"]: d["obligations"] for d in focus["scenes"]}
    study = {
        **study,
        "methods": DISPLAY,
        "labels": LABELS,
        "verdicts": VERDICTS,
        "stages": DIAG,
        "variants": TITLES,
        "goals": goals,
        "units": UNITS,
    }
    # The drawer and the tables point to the same evidence rows; exclude duplicate data from the HTML.
    study["design"] = {k: {"change": v["change"]} for k, v in study["design"].items()}
    source = (HERE / "report-template.html").read_text(encoding="utf8")
    js = (HERE / "report.js").read_text(encoding="utf8")
    encoded = json.dumps(study, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    encoded = encoded.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    body = source.replace("__AC_DATA__", encoded).replace("__AC_REPORT_JS__", js)
    (folder / "report.html").write_text(body, encoding="utf8", newline="\n")


if __name__ == "__main__":
    render(HERE.parents[1] / "results/workbench")
