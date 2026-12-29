"""Export the paired experiment for offline review, without credentials or private cache paths."""

import base64
import csv
import io
import json
import re
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from algorithms.contracts import APPS, read, save, digest, require
from .measure import measure
from .transport import ROOT, PROVIDERS, USAGE

OUT = APPS / "docs/model-evaluations/2026-12-29"
MEDIA = re.compile(rb"sk-[A-Za-z0-9._-]{20,}|Bearer [A-Za-z0-9._-]{16,}|(?i:api[_-]?key)=[^\s]{12,}")


def clean(data):
    require(not MEDIA.search(data), "SECRET", "发现不应发布的凭据")
    require(b"AppData\\" not in data and b"Users\\" not in data, "PATH", "输出包含本机目录")
    return data


def archive_file(archive, source, name):
    raw = source.read_bytes()
    if source.suffix != ".png":
        clean(raw)
    archive.writestr(name, raw)


def table(rows, target):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
    writer.writeheader()
    for row in rows:
        writer.writerow(
            {
                k: ("'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v)
                for k, v in row.items()
            }
        )
    save(OUT / target, clean(stream.getvalue().encode("utf-8-sig")))


def flat_row(item, p):
    data = item[p]
    a, b = data["plans"][0], data["plans"][-1]
    ds = data["programs"]
    first = ds[0] if ds else {}
    last = ds[-1] if ds else {}
    assisted = data["assisted"]
    return {
        "scene": item["key"],
        "name": item["name"],
        "provider": p,
        "model": data["calls"][0]["model"],
        "steps": len(item["steps"]),
        "points": item["points"],
        "plan_first": a["valid"],
        "plan_final": b["valid"],
        "edge_count": a["edges"],
        "correct_edges_first": a["correctEdges"],
        "correct_edges_final": b["correctEdges"],
        "eligible": bool(ds),
        "dsl_first_parsed": first.get("parsed"),
        "dsl_first_compiled": first.get("compiled"),
        "dsl_first_delivered": first.get("delivered"),
        "dsl_first_issue": first.get("reason"),
        "dsl_final_parsed": last.get("parsed"),
        "dsl_final_compiled": last.get("compiled"),
        "dsl_final_delivered": last.get("delivered"),
        "dsl_final_issue": last.get("reason"),
        "dsl_final_message": last.get("message"),
        "dsl_final_run": last.get("runId"),
        "dsl_final_ticks": last.get("ticks"),
        "dsl_final_source": last.get("sourceHash"),
        "assisted_first_plan_rebuilt": not a["valid"] if ds else None,
        "assisted_status": assisted["status"],
        "assisted_amount": assisted.get("amount"),
        "unit": assisted.get("unit"),
        "assisted_ticks": assisted.get("tick"),
        "assisted_run": assisted.get("runId"),
        "requests": len(data["calls"]),
        "first_api_seconds": round(sum(v["seconds"] for v in data["calls"] if not v["attempt"]), 3),
        "total_api_seconds": round(sum(v["seconds"] for v in data["calls"]), 3),
        "tokens": sum(v.get("usage", {}).get("total_tokens", 0) for v in data["calls"]),
    }


def publish():
    report = measure()
    OUT.mkdir(exist_ok=True, parents=True)
    probes = []
    for path in sorted((ROOT / "diagnostic").glob("*/*/*/probe.json")):
        record = read(path)
        require(
            not record["scored"] and record["changed"] == digest((path.parent / "process.py").read_bytes()),
            "PROBE",
            "排错复验版本不一致",
        )
        probes.append(record)
    report["probes"] = probes
    tab = []
    calls = []
    data = report["cases"]
    for item in data:
        key = item["key"]
        for p in PROVIDERS:
            tab.append(flat_row(item, p))
            for call in item[p]["calls"]:
                calls.append(
                    {
                        k: call.get(k)
                        for k in (
                            "provider",
                            "model",
                            "returnedModel",
                            "number",
                            "key",
                            "stage",
                            "attempt",
                            "http",
                            "ok",
                            "finish",
                            "started",
                            "seconds",
                            "ttft",
                            "inputHash",
                            "settingsHash",
                            "outputHash",
                        )
                    }
                    | {
                        k: call.get("usage", {}).get(k)
                        for k in ("prompt_tokens", "completion_tokens", "total_tokens")
                    }
                )
    table(tab, "scenes.csv")
    table(calls, "requests.csv")
    save(OUT / "results.json", clean(json.dumps(report, ensure_ascii=False, indent=2).encode()))
    # Whitelist the measured material. Do not export temporary source trees or model binaries.
    with ZipFile(OUT / "evidence.zip", "w", ZIP_DEFLATED, compresslevel=6) as z:
        for name in ("results.json", "scenes.csv", "requests.csv"):
            archive_file(z, OUT / name, name)
        for p in PROVIDERS:
            for path in sorted((USAGE / p).glob("*.json")):
                archive_file(z, path, "ledger/" + p + "/" + path.name)
        for path in sorted(ROOT.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(ROOT)
            if rel.parts[0] not in {"shared", "dsl-0", "dsl-1", "assisted", "diagnostic", *PROVIDERS}:
                continue
            if "source" in rel.parts or path.name in ("program-view.json", "replay-log.json"):
                continue
            if path.suffix not in {".json", ".jsonl", ".png", ".txt", ".diff", ".st", ".py"}:
                continue
            name = rel.as_posix()
            if path.suffix == ".py":
                name += ".txt"
            archive_file(z, path, name)
    # Embed diagrams and text in the page, so it also works when opened using file://.
    for item in data:
        key = item["key"]
        item["views"] = {
            view: base64.b64encode(
                (ROOT / "shared" / key / "observation" / (view + ".png")).read_bytes()
            ).decode("ascii")
            for view in ("top", "oblique")
        }
        for p in PROVIDERS:
            for n, trial in enumerate(item[p]["programs"]):
                path = ROOT / f"dsl-{n}" / p / key / "process.py"
                trial["text"] = path.read_text("utf8") if path.exists() else ""
            platform = ROOT / "assisted" / p / key / "process.py"
            if platform.is_file():
                item[p]["assisted"]["text"] = platform.read_text("utf8")
    template = Path(__file__).with_name("comparison.html").read_text("utf8")
    raw = json.dumps(report, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    save(OUT / "index.html", clean(template.replace("%%REPORT%%", raw).encode("utf8")))
    print(
        "cases",
        len(data),
        "requests",
        len(calls),
        "probes",
        len(probes),
        "evidence",
        (OUT / "evidence.zip").stat().st_size,
    )


if __name__ == "__main__":
    publish()
