"""Common accounting. Historical dossiers are read-only; all writes use a separate batch."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from zipfile import ZipFile
import json
from ac3.core import ALG, LAB, WORK, require, sha, write, read
from ac3.datasets.inputs import POSITIVES
from ac3.simulation.replay import run, records, engine_version
from ac3.experiments.assess import grade
from ac3.verification.temporal import correlate
from ac3.reporting.programs import parser

HERE = Path(__file__).parent
PREVIOUS = LAB / "results/2026-12-15"
STUDY = WORK / "opt2"
DELIVERY = LAB / "results/2026-12-16"


def files(root):
    return {p.relative_to(root).as_posix(): sha(p) for p in sorted(root.rglob("*")) if p.is_file()}


def check_sources(root=STUDY):
    baseline = read(root / "baseline.json")
    require(files(PREVIOUS) == baseline["files"], "Previous results changed")
    require(files(LAB / "dataset") == baseline["datasets"], "Upstream datasets changed")
    require(engine_version() == read(PREVIOUS / "protocol.json")["runtime"]["engine"], "Engine changed")
    return baseline["directory"]


def freeze_files(root, phase, names, protocol):
    data = dict(files={n: sha(HERE / n) for n in names}, protocol=protocol, engine=engine_version())
    path = root / (phase + ".lock.json")
    if path.exists():
        require(read(path) == data, "Changed experiment design, use a separate batch")
    else:
        write(path, data)


def batch(items, fn, workers=4):
    output = []
    failures = []
    with ThreadPoolExecutor(workers) as pool:
        tasks = {pool.submit(fn, j): j for j in items}
        for task in as_completed(tasks):
            label = tasks[task]
            try:
                row = task.result()
                output.append(row)
                print(
                    len(output),
                    len(tasks),
                    str(label)[:55],
                    row.get("passed", row.get("status", "")),
                    flush=True,
                )
            except Exception as exc:
                import traceback

                print(str(label)[:70], traceback.format_exc()[-900:], flush=True)
                failures.append(str(exc)[:300])
    if failures:
        raise RuntimeError(f"{len(failures)} infrastructure failures: {failures[0]}")
    return output


def recheck(f, code, path, *, replicate=31):
    """Every unique request is physically rerun for this edition, including rule-equivalent submissions."""
    write(path / "process.py", code)
    m, log = run(f, code, replicate=replicate)
    d = records(log) if m.get("evidence") else None
    report = grade(f, m, d)
    if report.get("complete"):
        ir = parser()(code, "process.py").compile()
        proof = correlate(ir["body"], m["task"], d)
        require(proof["passed"], "Temporal disagreement")
        write(path / "temporal.json", proof)
    write(path / "assessment.json", report)
    return dict(
        passed=report["complete"],
        compiled=report["compiled"],
        assembled=report["assembled"],
        stage=report["stage"],
        status=report["status"],
        source=sha(code),
        key=m["key"],
        ticks=report.get("ticks"),
        error=report.get("error"),
        observed=report.get("observed"),
    )


def prior_json(z, path):
    return json.loads(z.read("study/" + path))


@contextmanager
def previous():
    with ZipFile(PREVIOUS / "evidence.zip") as z:
        yield z


def case_file(root, sid, method, trial):
    return root / "generation" / sid / method / f"{trial:02d}"
