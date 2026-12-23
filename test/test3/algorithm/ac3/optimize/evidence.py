"""Read-only release audit. No model or simulator invocation when reviewing evidence."""

from __future__ import annotations

import csv
import gzip
import json
from concurrent.futures import ThreadPoolExecutor
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from ac3.core import WORK, ALG, require, read, write, sha
from ac3.datasets.inputs import source
from ac3.reporting.archive import secrets
from ac3.reporting.programs import parser
from ac3.experiments.assess import grade
from ac3.verification.temporal import correlate
from . import audit
from .common import PREVIOUS, previous, prior_json
from .experiments import request
from .planning import decode, network


def items(root):
    for f in sorted(root.rglob("*")):
        if not f.is_file():
            continue
        name = f.relative_to(root).as_posix()
        # A development attempt failed while logging retention. No partial scores
        # from that attempt enter the released study.
        if name.startswith(("rebinding/", "rebinding.lock", "preflight/")):
            continue
        if f.suffix in (".json", ".py", ".diff", ".jsonl"):
            yield "study/" + name, f
    for f in [
        ALG / "optimize.py",
        ALG / "OPTIMIZATION.md",
        ALG / "tests/test_optimize.py",
        *sorted((ALG / "ac3/optimize").glob("*")),
    ]:
        if f.suffix in (".py", ".html", ".md"):
            yield "source/" + f.relative_to(ALG).as_posix(), f


def archive_member(z, name, raw):
    """Set only ZIP metadata to the study date. Raw time measurements remain unmodified."""
    info = ZipInfo(name, date_time=(2026, 12, 16, 0, 0, 0))
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    z.writestr(info, raw, compress_type=ZIP_DEFLATED, compresslevel=5)


def snapshot(root, out):
    keys = set()
    all_files = list(items(root))
    for name, f in all_files:
        if name.endswith("/assessment.json"):
            keys.add(read(f)["key"])
    for key in sorted(keys):
        path = WORK / "physical" / key[:2] / key
        meta = read(path / "meta.json")
        require(
            key == sha(meta["request"]) and meta["request"]["replicate"] in (31, 32),
            "Wrong replay identity",
        )
        all_files.append((f"physical/{key}/meta.json", path / "meta.json"))
        if "evidence" in meta:
            all_files.append((f"physical/{key}/replay.json.gz", path / "replay.json.gz"))
    private = secrets()

    def load(item):
        name, p = item
        require(p.resolve().is_relative_to(ALG.resolve()) and not p.is_symlink(), "Non-study source")
        raw = p.read_bytes()
        if p.suffix != ".gz":
            require(not any(s in raw for s in private), "Credential in " + name)
        return name, raw

    manifest = {}
    dest = out / "evidence.zip"
    tmp = out / "evidence.tmp"
    with ZipFile(tmp, "w", ZIP_DEFLATED, compresslevel=5) as z:
        with ThreadPoolExecutor(6) as pool:
            for name, raw in pool.map(load, sorted(all_files, key=lambda item: item[0])):
                require(name not in manifest, "Duplicate evidence file")
                manifest[name] = sha(raw)
                archive_member(z, name, raw)
        archive_member(z, "manifest.json", json.dumps(manifest, sort_keys=True))
    tmp.replace(dest)
    return dict(members=len(manifest), requests=len(keys), zip_sha256=sha(dest))


def verify(out, quick=False):
    from .common import files

    summary = read(out / "summary.json")
    require(sha(files(PREVIOUS)) == summary["baseline_hash"], "Historical results drifted")
    require(summary["archive"]["zip_sha256"] == sha(out / "evidence.zip"), "Evidence zip hash mismatch")
    listed = set()
    for line in (out / "checksums.sha256").read_text(encoding="utf8").splitlines():
        digest, k = line.split("  ", 1)
        require(k not in listed, "Repeated artifact")
        listed.add(k)
        require(
            (out / k).resolve().is_relative_to(out.resolve()) and sha(out / k) == digest,
            "Invalid artifact " + k,
        )
    require(
        listed
        == {
            p.relative_to(out).as_posix()
            for p in out.rglob("*")
            if p.is_file() and p.name != "checksums.sha256"
        },
        "Unlisted release file",
    )
    contexts = {}

    def fixture(key):
        if key not in contexts:
            contexts[key] = source(key)
        return contexts[key]

    calls = {}
    scores = 0
    successful = 0
    temporal = 0
    runs = set()
    with ZipFile(out / "evidence.zip") as z, previous() as old:

        def get(name):
            return json.loads(z.read(name))

        digest = get("manifest.json")
        require(
            len(digest) + 1 == len(set(z.namelist())) == len(z.namelist())
            and len(digest) == summary["archive"]["members"],
            "Missing or extra records",
        )
        version = audit.baseline(get, digest, summary)
        released = set()
        for name, h in digest.items():
            require(sha(z.read(name)) == h, "Fingerprint mismatch " + name)
            if name.endswith("/answer.json"):
                a = get(name)
                require(
                    a["n"] not in calls and sha(get(name[:-11] + "prompt.json")) == a["digest"],
                    "Invalid prompt",
                )
                require(
                    a == get(name[:-11] + f"attempt-{a['n']}.json")
                    and a["status"] == "ok"
                    and a["model"] == "qwen3.8-flash",
                    "Invalid attempt record",
                )
                calls[a["n"]] = a["status"]
            if name.startswith("physical/") and name.endswith("/meta.json"):
                m = get(name)
                require(m["key"] == sha(m["request"]) == name.split("/")[1], "Execution hash mismatch")
                released.add(m["key"])
                req = m["request"]
                require(
                    req["source"] == m["source"]
                    and req["version"] == version
                    and req["replicate"] in (31, 32)
                    and not req["dry"]
                    and req["budget"] == 500000
                    and req["condition"] == dict(id="nominal", expect="deliver"),
                    "Wrong physical experiment",
                )
                if "evidence" in m:
                    require(
                        m["evidence"] == digest["physical/" + m["key"] + "/replay.json.gz"],
                        "Trace changed",
                    )
        require(len(released) == summary["archive"]["requests"], "Unreported executions")
        limit = summary["calls"]
        require(
            set(calls) == set(range(limit["before"] + 1, limit["last"] + 1))
            and len(calls) == limit["total"] == 58
            and max(calls) <= 1200,
            "Model budget drift",
        )

        def physical(key):
            prefix = f"physical/{key}/"
            m = get(prefix + "meta.json")
            d = (
                json.loads(gzip.decompress(z.read(prefix + "replay.json.gz")))
                if "evidence" in m
                else None
            )
            return m, d

        if not quick:
            for name in digest:
                if not name.endswith("/assessment.json"):
                    continue
                base = name.rpartition("/")[0] + "/"
                orig = get(name)
                key = orig["key"]
                m, d = physical(key)
                case = m["request"]["scene"]
                if base.startswith("study/transfer/"):
                    case = base.split("/")[2]
                elif case == "S06":
                    case = "S06-low"
                f = fixture(case)
                require(
                    m["request"]["input"] == f.inputs.hashes
                    and m["request"]["goal"] == sha(f.goal)
                    and m["request"]["change"] == f.inputs.change
                    and m["request"]["overlay"] == sha(f.overlay)
                    and m["request"]["locations"] == f.inputs.locations,
                    "External input mismatch",
                )
                require(
                    m["source"] == digest[base + "process.py"] and m["request"]["replicate"] in (31, 32),
                    "Invalid source or old cache",
                )
                res = grade(f, m, d)
                require(res == orig, "Grade does not reproduce " + name)
                scores += 1
                if res["complete"]:
                    successful += 1
                    ir = parser()(z.read(base + "process.py").decode("utf8"), "process.py").compile()
                    check = correlate(ir["body"], m["task"], d)
                    require(
                        check["passed"] and sha(check) == sha(get(base + "temporal.json")),
                        "Timing disagreement",
                    )
                    temporal += 1
                runs.add(key)
            require(runs == released, "Missing physical requests")
        with (out / "tables/generation.csv").open(encoding="utf-8-sig", newline="") as fp:
            results = list(csv.DictReader(fp))
        require(
            len(results) == len({(r["case"], r["trial"]) for r in results}) == 54, "Wrong trial count"
        )
        for r in results:
            s = r["case"]
            number = f"{int(r['trial']):02}"
            x = fixture(s).inputs
            path = f"study/generation/{s}/"
            q = get(path + "agent/" + number + "/answer.json")
            require(q["n"] == int(r["call"]) and r["input"] == sha(x.raw()), "Wrong model sample")
            g = network(x)
            require(
                request(x, g, int(r["trial"]))
                == get(path + "agent/" + number + "/prompt.json")["messages"],
                "Prompt no longer replicable",
            )
            for method in ("constrained", "raw"):
                p = path + method + "/" + number + "/"
                snapshot = get(p + "result.json")
                require(
                    snapshot["passed"]
                    == (r["passed" if method == "constrained" else "raw_pass"] == "True"),
                    "Bad paired result",
                )
                if snapshot.get("source"):
                    code, _, _ = decode(x, q["parsed"], g, constrained=method == "constrained")
                    require(
                        sha(code) == snapshot["source"] == digest[p + "process.py"],
                        "Different deterministic emission",
                    )
                    require(
                        get(p + "assessment.json")["complete"] == snapshot["passed"],
                        "Invalid success flag",
                    )
            require(
                prior_json(old, f"generation/{s}/M/{number}/initial.json")["input"] == r["input"],
                "Different task",
            )
        audit.generation(out, summary, results, old, get, fixture, digest, physical, quick)
        audit.transfers(summary, get, fixture, digest)
        with (out / "tables/repairs.csv").open(encoding="utf-8-sig", newline="") as fp:
            rows = list(csv.DictReader(fp))
        require(len(rows) == len({r["uid"] for r in rows}) == 211, "Missing pairs")
        for r in rows:
            uid = r["uid"]
            initial = f"study/repair/{uid}/initial.py"
            require(digest[initial] == r["initial"], "Incorrect initial file")
            if r["kind"] in ("natural", "controlled"):
                require(
                    sha(old.read(f"study/paired/{uid}/first/process.py")) == r["initial"],
                    "Unpaired input",
                )
            for run in ("repair", "refinement", "typed") if r["kind"] != "double" else ("repair",):
                prefix = f"study/{run}/{uid}/"
                result = get(prefix + ("result.json" if run == "typed" else "verdict.json"))
                require(result["initial"] == r["initial"], "Different repair problem")
                if result["passed"]:
                    require(digest[prefix + "final.py"] == result["source"], "Final program changed")
                    if run == "typed":
                        act = str(len(result["attempts"]))
                    elif run == "repair":
                        act = result["last"]
                    else:
                        act = result["attempts"][-1]["stage"]
                    score = get(prefix + act + "/assessment.json")
                    require(
                        score["complete"] and score["source"] == result["source"], "Unverified repair"
                    )
        audit.repair(out, summary, rows, get, digest, old, z)
        for stat in summary["repair"]:
            subset = [r for r in rows if r["kind"] == stat["group"]]
            require(
                len(subset) == stat["n"]
                and sum(v["passed"] == "True" for v in subset) == stat["passed"],
                "Wrong repair denominator",
            )
    return dict(
        model_attempts=len(calls),
        generation=len(results),
        repair_inputs=len(rows),
        raw_challenge=summary["recovery"]["n"],
        unique_runs=len(released),
        grades=scores,
        success=successful,
        temporal=temporal,
        archived=len(digest),
        baseline_unchanged=True,
    )
