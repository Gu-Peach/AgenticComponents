"""Build a self-contained view of the workbench orders, paired cases and their evidence."""

import json
from analysis_tables import DISPLAY, LABELS, VERDICTS, DIAG, TITLES, UNITS
from collect import METHODS
from common import HERE, load
from paper import ablations, findings, order_table


def render(folder, data=None):
    study = data or load(folder / "summary.json")
    focus = load(HERE.parents[1] / "dataset/workbench/实验用例矩阵.json")
    groups = [*METHODS, "M-A1", "M-A2", "M-A3"]
    result = {
        "groups": groups,
        "orders": study["scenes"],
        "orderTable": order_table(folder, study),
        "compiled": study["compiled"],
        "inventory": study["inventory"],
        "evidence": study["evidence"],
        "findings": findings(study),
        "ablations": ablations(study),
        "methods": {k: DISPLAY.get(k, k) for k in groups},
        "labels": LABELS,
        "verdicts": VERDICTS,
        "stages": DIAG,
        "variants": TITLES,
        "goals": {d["id"]: d["obligations"] for d in focus["scenes"]},
        "units": UNITS,
        "design": {k: v["change"] for k, v in study["design"].items()},
    }
    source = (HERE / "report-template.html").read_text(encoding="utf8")
    js = (HERE / "report.js").read_text(encoding="utf8")
    encoded = json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    encoded = encoded.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    body = source.replace("__AC_DATA__", encoded).replace("__AC_REPORT_JS__", js)
    (folder / "report.html").write_text(body, encoding="utf8", newline="\n")


if __name__ == "__main__":
    render(HERE.parents[1] / "results/workbench")
