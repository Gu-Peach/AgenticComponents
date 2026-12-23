"""Offline release audit. Only the Python standard library and checked-in scorer are used.

No programs in the archive are executed. All scoring inputs are read from the released ZIP.
"""

from __future__ import annotations

import gzip
import json
import sys
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

from common import HERE, digest, load, sha
from analysis_tables import summarize, compare
from evaluate import evaluate
from evidence import verify


def check(condition, detail):
    if not condition:
        raise ValueError(detail)


def audit(folder):
    folder = Path(folder)
    checksums = (folder / "checksums.sha256").read_text(encoding="utf8").splitlines()
    check({line.split("  ", 1)[1] for line in checksums} ==
          {p.name for p in folder.iterdir() if p.is_file() and p.name != "checksums.sha256"},
          "Unlisted or missing release file")
    for pair in checksums:
        h, name = pair.split("  ", 1)
        check(Path(name).name == name and digest(folder / name) == h, "Release file changed " + name)
    verify(folder)
    from claims import claims

    check(load(folder / "case-evidence.json") == claims(folder), "Trace-level findings changed")
    study = load(folder / "summary.json")
    checked = 0
    with ZipFile(folder / "evidence.zip") as z:
        names = set(z.namelist())
        check(len(names) == len(z.infolist()), "Duplicate archive entry")
        loading = lambda p: json.loads(z.read(p))
        env = load(folder / "environment.json")
        check(env["archive"]["archive_sha256"] == digest(folder / "evidence.zip"), "Archive hash")
        count = Counter()
        records = {}
        for line in z.read("runs.jsonl").decode().splitlines():
            item = json.loads(line)
            b = item["batch"]
            count[b] += 1
            records[(b, item["case"], item["method"], item["repeat"])] = item["sha256"]
        check(dict(count) == env["archive"]["attempts_by_batch"], "Archive batch counts differ")
        check(len(records) == env["archive"]["files"] == 1288, "Archive run count")
        check(count == {"confirmed": 1216, "all18": 36, "completeM": 36},
              "Chapter 2 trial population changed")

        def extract(h):
            buf = z.read("raw/" + h + ".json.gz")
            check(sha(buf) == h, "Raw trace hash differs")
            return json.loads(gzip.decompress(buf))

        for uid, entry in study["evidence"].items():
            x = entry["summary"]
            key = (x["batch"], x["label"] + "-" + x["case"], x["method"])
            n = x["attempts"] or 1
            replicas = [records[(*key, i + 1)] for i in range(n)]
            check(len(set(replicas)) == 1 and replicas[0] == x["sha256"], "Different repeats " + uid)
            d = extract(x["sha256"])
            check((d["scene"], d["variant"], d["method"]) == (x["label"], x["case"], x["method"]),
                  "Trace identity " + uid)
            check(n == (1 if d["status"] == "rejected" else 3), "Attempt count " + uid)
            variant = x["case"] if x["case"].startswith("V") else "O"
            ref = loading("reference/" + x["label"] + "/" + variant + ".json")
            again = evaluate(d, scope=x["scope"], ref=(ref["goal"], ref["order"]))
            check(again["assessment"] == entry["assessment"], "Assessment mismatch " + uid)
            for field, value in again["summary"].items():
                check(x[field] == value, "Changed summary " + uid + " " + field)
            check(again.get("correlation") == entry.get("correlation"), "Changed identity check " + uid)
            check(again.get("stop") == entry.get("stop"), "Changed stop check " + uid)
            checked += 1
        check(checked == len({k[:3] for k in records}) == 480, "Missing case assessment")
        check(all(r == study["evidence"][r["trace_id"]]["summary"] for r in study["primary"]),
              "Matrix and evidence disagree")
        check(study["totals"] == summarize(study["primary"]), "Computed totals differ")
        check(study["relations"] == compare(study["primary"]), "Paired verdicts differ")
        for field in ("oracle.py", "evaluate.py", "assemblies.py", "analysis_tables.py"):
            check(
                sha(z.read("harness/" + field)) == digest(HERE / field),
                "Evaluator version differs: " + field,
            )
        for row in study["scenes"]:
            record = study["evidence"][row["trace_id"]]["summary"]
            check(
                (row["complete"], row["stop"], row["ticks"], row["delivered"])
                == (record["complete"], record["expected_stop"], record["ticks"], record["out"]),
                "Order mismatch",
            )
        checks = []
        for sid in sorted({r["scene"] for r in study["scenes"]}):
            orders = {r["method"]: extract(study["evidence"][r["trace_id"]]["summary"]["sha256"])
                      for r in study["scenes"] if r["scene"] == sid}
            same = {k: orders["M0"][k] == orders["M"][k]
                    for k in ("frameHash", "world", "steps", "ticks", "resources", "status")}
            check(all(same.values()), "Original orders differ " + sid)
            checks.append(dict(scene=sid, **same))
        check(checks == study["orders_agree"], "Original order comparison")
        check(
            len([z for z in names if z.startswith("raw/")]) == env["archive"]["unique_gzip"] == 480,
            "Dedup count",
        )
    print("Re-scored", checked, "case summaries from", len(records), "records")
    print("Digests, raw traces, repeated runs, unit verdicts and paired comparisons agree.")


if __name__ == "__main__":
    audit(sys.argv[1] if len(sys.argv) > 1 else HERE.parents[1] / "results/workbench")
