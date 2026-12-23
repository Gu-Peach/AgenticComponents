"""Measure a submitted file without giving the generator access to hidden scores."""

from pathlib import Path
from ac3.core import WORK, read, write, sha, require
from ac3.simulation.replay import run, records
from ac3.verification.inspect_dsl import diagnose
from ac3.robustness.evidence import review


def cached(key):
    directory = WORK / "physical" / key[:2] / key
    meta = read(directory / "meta.json")
    require(meta["key"] == key == sha(meta["request"]), "Invalid execution request fingerprint")
    if "evidence" not in meta:
        return meta, None
    path = directory / "replay.json.gz"
    require(meta["evidence"] == sha(path), "Changed raw evidence")
    return meta, records(path)


def grade(f, meta, d):
    report = dict(
        source=meta["source"],
        key=meta["key"],
        compiled=meta["compiled"],
        assembled=meta["stage"] in ("runtime", "finished"),
        status=meta.get("status"),
        stage=meta["stage"],
        ticks=meta.get("ticks"),
        error=meta.get("error"),
    )
    if d and d.get("world"):
        audit = review(f, meta, d)
        report.update(audit)
    else:
        report.update(complete=False, observed=0, checks={}, failing=[meta["stage"]])
    return report


def evaluate(f, folder, code, *, cross=True):
    meta, path = run(f, code)
    d = records(path) if meta.get("evidence") else None
    report = grade(f, meta, d)
    diag = diagnose(f.inputs, code, meta, d, cross)
    write(folder / "assessment.json", report)
    write(folder / "diagnosis.json", diag)
    return report, diag


def no_submission(folder, rec):
    result = dict(
        complete=False,
        compiled=False,
        assembled=False,
        status=rec["status"],
        stage="input" if rec["status"] == "blocked" else "generation",
        error=rec.get("error"),
        failing=[rec["status"]],
    )
    issue = dict(
        code=rec["status"],
        layer="input" if rec["status"] == "blocked" else "L1",
        message=rec.get("error") or str(rec.get("reasons", ""))[:350],
    )
    write(folder / "assessment.json", result)
    write(folder / "diagnosis.json", dict(issues=[issue], edges=[]))
    return result


def initial(f, folder):
    record = read(folder / "initial.json")
    if record["status"] != "generated":
        return no_submission(folder, record)
    code = (folder / "process.py").read_bytes().decode("utf-8")
    require(
        record["source"] == sha(code) and record["input"] == sha(f.inputs.raw()),
        "Initial hash mismatch",
    )
    if (folder / "execution.json").exists():
        meta, d = cached(read(folder / "execution.json")["key"])
        require(meta["source"] == record["source"], "Wrong replay")
        report = grade(f, meta, d)
        write(folder / "assessment.json", report)
        write(folder / "diagnosis.json", diagnose(f.inputs, code, meta, d))
        return report
    return evaluate(f, folder, code)[0]
