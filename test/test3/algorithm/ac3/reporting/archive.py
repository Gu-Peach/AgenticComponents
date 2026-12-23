"""Portable archive. Import data only, never execute a stored program or unpickle content."""

from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import gzip
import json
import csv
import io
import os
import re
import platform
import subprocess
import zipfile

from ac3.core import ROOT, APPS, ALG, LAB, WORK, T1, read, sha, write, require, lines
from ac3.datasets.inputs import source
from ac3.generation.model import ledger, CAP
from ac3.simulation.replay import engine_version
from ac3.reporting.metrics import table, jsonl


def runtime_info():
    return dict(
        python=platform.python_version(),
        node=subprocess.check_output(["node", "--version"], encoding="utf-8").strip(),
        platform=platform.system(),
        engine=engine_version(),
        mode="validation",
        step_hz=60,
        versions={
            f.relative_to(ROOT).as_posix(): sha(f)
            for f in [
                T1 / "algorithm/workbench" / name
                for name in ("oracle.py", "assemblies.py", "faults.ts", "trace.ts")
            ]
        },
    )


def model_log(root, tables):
    db = ledger()
    try:
        rows = [
            dict(
                zip(
                    (
                        "n",
                        "tag",
                        "prompt_hash",
                        "start",
                        "end",
                        "status",
                        "input_tokens",
                        "output_tokens",
                    ),
                    r,
                )
            )
            for r in db.execute("select * from requests order by n")
        ]
    finally:
        db.close()
    require(len(rows) <= CAP and all(r["status"] != "reserved" for r in rows), "Pending model calls")
    # Tags are attached by the caller; resolve the run scope by stored call IDs.
    formal = {}
    for p in root.rglob("attempt-*.json"):
        f = read(p)
        formal[f["n"]] = p.relative_to(root).as_posix()
    for r in rows:
        path = formal.get(r["n"])
        r["record"] = path or ""
        r["series"] = path.split("/")[0] if path else "development_or_other_run"
    table(tables / "requests.csv", rows)
    return dict(
        calls=len(rows),
        limit=CAP,
        archived=len(formal),
        timeouts=sum(r["status"] == "TimeoutError" for r in rows),
        input_tokens=sum(r["input_tokens"] for r in rows),
        output_tokens=sum(r["output_tokens"] for r in rows),
        by_status=Counter(r["status"] for r in rows),
        by_series=Counter(r["series"] for r in rows),
    )


def archived_keys(root):
    keys = set()
    for p in root.rglob("assessment.json"):
        v = read(p)
        if v.get("key"):
            keys.add(v["key"])
    for p in root.glob("frozen/*/*/*.run.json"):
        keys.add(read(p)["key"])
    for r in jsonl(root / "determinism.jsonl"):
        keys.update((r["original"], r["repeated"]))
    return sorted(keys)


def file_list(root, keys):
    for p in sorted((LAB / "dataset").iterdir()):
        if p.suffix in (".zip", ".jsonl"):
            yield "dataset/" + p.name, p
    for p in [
        ALG / "main.py",
        *sorted((ALG / "ac3").rglob("*")),
        *sorted((ALG / "tests").glob("*.py")),
    ]:
        if p.suffix in (".py", ".ts", ".mjs", ".html"):
            yield "source/" + p.relative_to(ALG).as_posix(), p
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.suffix in {".json", ".jsonl", ".py", ".diff", ".txt"}:
            if p.name.endswith("-errors.json") or p.name == "replay-missing.json":
                continue
            yield "study/" + p.relative_to(root).as_posix(), p
    for k in keys:
        d = WORK / "physical" / k[:2] / k
        meta = read(d / "meta.json")
        require(sha(meta["request"]) == k == meta["key"], "Evidence hash mismatch")
        yield f"physical/{k}/meta.json", d / "meta.json"
        if meta.get("evidence"):
            log = d / "replay.json.gz"
            require(sha(log) == meta["evidence"], "Raw data fingerprint mismatch")
            yield f"physical/{k}/replay.json.gz", log


def secrets():
    # Reject accidental credential inclusion, without ever logging a credential.
    private = [
        val.encode()
        for key, val in os.environ.items()
        if (key.endswith("API_KEY") or key.endswith("_TOKEN")) and len(val) > 15
    ]
    env = ROOT / "test/test2/algorithm/.env"
    if env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "VLM_API_KEY" and len(v) > 15:
                private.append(v.strip().strip("'\"").encode())
    return private


def pack(root, out):
    keys = archived_keys(root)
    files = list(file_list(root, keys))
    manifest = {}
    archive = out / "evidence.zip"
    secret = secrets()

    def fetch(item):
        name, path = item
        parent = (
            (LAB / "dataset")
            if name.startswith("dataset/")
            else ALG if name.startswith("source/") else WORK
        )
        require(
            not path.is_symlink() and path.resolve().is_relative_to(parent.resolve()), "Non-study input"
        )
        binary = path.read_bytes()
        if path.suffix != ".gz":
            require(not any(key in binary for key in secret), "Sensitive field in archive " + name)
        return name, binary

    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as z:
        with ThreadPoolExecutor(8) as pool:
            for name, data in pool.map(fetch, files):
                require(name not in manifest, "Duplicate archive entry")
                manifest[name] = sha(data)
                z.writestr(name, data)
        z.writestr("manifest.json", json.dumps(manifest, sort_keys=True))
    return dict(files=len(files), keys=len(keys), bytes=archive.stat().st_size, sha256=sha(archive))


def checksum(out):
    rows = []
    for f in sorted(out.rglob("*")):
        if f.is_file() and f.name != "checksums.sha256":
            rows.append(sha(f) + "  " + f.relative_to(out).as_posix())
    write(out / "checksums.sha256", "\n".join(rows) + "\n")


def rescore(root):
    """Apply the same additional identity check to early and late runs without
    overwriting the original assessment. Any changed acceptance invalidates the study."""
    from ac3.experiments.assess import cached, grade
    from ac3.datasets.inputs import source

    fixtures = {}
    rows = []
    for file in sorted(root.rglob("assessment.json")):
        before = read(file)
        if not before.get("key"):
            continue
        meta, obs = cached(before["key"])
        case = meta["request"]["scene"]
        if file.relative_to(root).parts[0] == "transfer":
            case = file.relative_to(root).parts[2]
        elif case == "S06" and meta["request"].get("change"):
            case = "S06-low"
        if case not in fixtures:
            fixtures[case] = source(case)
        after = grade(fixtures[case], meta, obs)
        require(
            all(
                after.get(k) == before.get(k)
                for k in ("complete", "observed", "incorrect_effects", "bad_subjects")
            ),
            "Re-scoring changed result: " + str(file),
        )
        require(
            all(after["checks"].get(k) == v for k, v in before["checks"].items()),
            "Changed registered check: " + str(file),
        )
        extra = set(after["checks"]) - set(before["checks"])
        require(extra <= {"receipt-identity"}, "Unknown scoring change")
        rows.append(
            dict(
                case=case,
                submission=file.relative_to(root).as_posix(),
                key=before["key"],
                original=sha(file),
                complete=after["complete"],
                checks=after["checks"],
                supplemental=sorted(extra),
            )
        )
    lines(root / "rescored.jsonl", rows)
    return len(rows)


def verify(out, *, full=True):
    """Verify file identity, every counted program and all independent physical verdicts."""
    from ac3.experiments.assess import grade
    from ac3.robustness.score import score
    from ac3.verification.temporal import correlate
    from ac3.reporting.programs import parser

    for entry in (out / "checksums.sha256").read_text(encoding="utf8").splitlines():
        digest, key = entry.split("  ", 1)
        file = out / key
        require(
            file.resolve().is_relative_to(out.resolve()) and sha(file) == digest,
            "Changed output: " + key,
        )
    summary = read(out / "summary.json")
    config = read(out / "protocol.json")
    temporal_count = 0
    num_replays = num_verdicts = num_tests = num_sources = num_revisions = num_prompts = 0
    with zipfile.ZipFile(out / "evidence.zip") as z:
        hashes = json.loads(z.read("manifest.json"))
        require(len(hashes) == len(z.namelist()) - 1, "Unexpected files in archive")
        for filename, digest in config["inputs"].items():
            require(hashes["dataset/" + filename] == digest, "Data snapshot changed: " + filename)
        for filename, digest in config["sources"].items():
            require(hashes["source/" + filename] == digest, "Source snapshot changed: " + filename)
        fixtures = {}

        def get(name):
            return json.loads(z.read(name))

        scored = {
            r["submission"]: r for r in map(json.loads, z.read("study/rescored.jsonl").splitlines())
        }

        def fixture(case):
            if case not in fixtures:
                fixtures[case] = source(case)
            return fixtures[case]

        def observation(k):
            meta = get(f"physical/{k}/meta.json")
            require(sha(meta["request"]) == k == meta["key"], "Invalid fingerprint " + k)
            raw = None
            if meta.get("evidence"):
                compressed = z.read(f"physical/{k}/replay.json.gz")
                require(sha(compressed) == meta["evidence"], "Trace digest mismatch")
                raw = json.loads(gzip.decompress(compressed))
            return meta, raw

        for name, digest in hashes.items():
            require(sha(z.read(name)) == digest, "Corrupt member: " + name)
            parent = name.rpartition("/")[0] + "/"
            if name.startswith("physical/") and name.endswith("/replay.json.gz"):
                num_replays += 1
            if name.endswith("/answer.json"):
                item = get(name)
                require(item["digest"] == sha(get(parent + "prompt.json")), "Prompt changed")
                num_prompts += 1
            if name.endswith("/initial.json"):
                item = get(name)
                f = fixture(item["case"])
                require(sha(f.inputs.raw()) == item["input"], "Input drift " + name)
                if item.get("source"):
                    require(hashes[parent + "process.py"] == item["source"], "Wrong initial submission")
                    num_sources += 1
            if name.endswith("/repair.json"):
                r = get(name)
                prev = r["input"]
                for h in r["history"]:
                    require(prev == h["parent"], "Repair chain broken")
                    prev = h.get("source") or sha("")
                    if h.get("source"):
                        require(hashes[parent + f"r{h['round']}/process.py"] == prev, "Wrong revision")
                    num_revisions += 1
                if r["passed"]:
                    require(
                        prev == r["final"] == hashes[parent + "final/process.py"], "Wrong final program"
                    )
            if not full:
                continue
            if name.endswith("/assessment.json"):
                saved = get(name)
                if not saved.get("key"):
                    continue
                meta, obs = observation(saved["key"])
                require(meta["source"] == hashes[parent + "process.py"], "Evaluated different source")
                label = meta["request"]["scene"]
                if "/transfer/" in name:
                    label = name.split("/generation/")[1].split("/")[0]
                elif label == "S06" and meta["request"].get("change"):
                    label = "S06-low"
                result = grade(fixture(label), meta, obs)
                paired = scored[name.removeprefix("study/")]
                require(
                    all(
                        result.get(k) == saved.get(k)
                        for k in ("complete", "observed", "incorrect_effects", "bad_subjects")
                    )
                    and result["checks"] == paired["checks"]
                    and paired["original"] == hashes[name]
                    and paired["key"] == saved["key"]
                    and paired["complete"] == result["complete"],
                    "Independent ledger differs: " + name,
                )
                num_verdicts += 1
            if name.endswith(".run.json"):
                row = get(name)
                m, d = observation(row["key"])
                frozen = get(parent + "freeze.json")
                require(sha(frozen["hashes"]) == row["frozen"] == frozen["digest"], "Changed freeze")
                require(m["source"] == hashes[parent + "process.py"], "Wrong fixed program")
                under_test = fixture(frozen["case"])
                require(sha(under_test.inputs.raw()) == frozen["hashes"]["inputs"], "Input changed")
                now = score(under_test, frozen, row["condition"], m, d)
                saved = get(name.replace(".run.json", ".score.json"))
                require(now == saved, "Changed condition grade: " + name)
                if row["condition"]["id"] == "nominal" and now["passed"]:
                    code = z.read(parent + "process.py").decode("utf-8")
                    task_tree = parser()(code, "process.py").compile()["body"]
                    graph = correlate(task_tree, m["task"], d)
                    require(
                        sha(graph) == sha(get(parent + "temporal.json")),
                        "Tree and physical timeline differ",
                    )
                    temporal_count += 1
                num_tests += 1
        if full:
            require(num_tests == summary["conditions"], "Missing conditions")
            require(temporal_count == summary["temporal"]["tested"], "Missing expanded programs")
            require(num_verdicts == len(scored), "Missing scores")
        with (out / "tables/requests.csv").open(encoding="utf-8-sig", newline="") as file:
            api = list(csv.DictReader(file))
        require(
            len(api) == summary["models"]["calls"] <= CAP and len({r["n"] for r in api}) == len(api),
            "Invalid call budget or duplicate reservation",
        )
        archived = [item for item in api if item["record"]]
        require(len(archived) == summary["models"]["archived"], "Missing model evidence")
        for record in archived:
            attempt = get("study/" + record["record"])
            require(
                attempt["n"] == int(record["n"])
                and attempt["digest"] == record["prompt_hash"]
                and attempt["status"] == record["status"],
                "Invalid model ledger entry",
            )
        with (out / "tables/repairs.csv").open(encoding="utf-8-sig", newline="") as file:
            pairs = list(csv.DictReader(file))
        for row in pairs:
            directory = "study/paired/" + row["id"] + "/"
            require(
                hashes[directory + "first/process.py"] == row["source"], "Different paired repair input"
            )
            trial = get(directory + row["method"] + "/repair.json")
            require(
                trial["input"] == row["source"] and str(trial["passed"]) == row["passed"],
                "Unmatched repair",
            )
        for result in summary["repairs"]:
            samples = [
                r for r in pairs if (r["kind"], r["method"]) == (result["kind"], result["method"])
            ]
            require(
                len(samples) == result["n"] == len({r["id"] for r in samples})
                and sum(r["passed"] == "True" for r in samples) == result["passed"],
                "Wrong repair denominator",
            )
        with (out / "tables/generation.csv").open(encoding="utf-8-sig", newline="") as file:
            rows = list(csv.DictReader(file))
        for row in rows:
            if row["final_pass"] == "True":
                require(
                    hashes["study/" + row["final_dir"] + "/process.py"] == row["final"],
                    "Wrong program in table",
                )
                path = f"study/frozen/{row['case']}/{row['final']}/"
                require(hashes[path + "process.py"] == row["final"], "Missing freeze")
        for group in summary["methods"]:
            units = [
                r
                for r in rows
                if (r["method"], r["series"]) == (group["method"], group["series"])
                and r["initial_status"] != "blocked"
            ]
            require(
                len(units) == group["n"]
                and sum(r["final_pass"] == "True" for r in units) == group["final"]
                and sum(r["passed"] == "True" for r in units) == group["first"],
                "Wrong denominator",
            )
    return dict(
        files=len(hashes),
        submitted_sources=num_sources,
        model_responses=num_prompts,
        revision_links=num_revisions,
        replays=num_replays,
        scores=num_verdicts,
        conditions=num_tests,
        programs_checked_temporally=temporal_count,
        paired_repairs=len(pairs),
    )
