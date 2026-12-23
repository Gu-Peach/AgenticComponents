"""Produce a common frozen source archive and task/unit manifests, separated by visibility."""

from __future__ import annotations
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import json

from ac3.core import read, write, sha, lines, LAB, V3, require
from .inputs import source, BASE_CASES, IDS
from .transfer import TRANSFER
from ac3.robustness.conditions import intended
from ac3.generation.prompts import normalized_order
from ac3.verification.inspect_dsl import diagnose


def write_sources(out):
    path = out / "upstream.zip"
    with ZipFile(path, "w", ZIP_DEFLATED, compresslevel=6) as z:
        for s in IDS:
            for name in ("id-map", "input", "steps", "execution"):
                key = f"{s}/upstream/{name}.json"
                z.write(V3 / key, key)
        for case in BASE_CASES:
            f = source(case)
            for filename in ("points.json", "trajectory.json", "request.json"):
                key = f"{f.inputs.scene}/{f.layout}/Ours/{filename}"
                z.write(V3 / key, key)
    return path


def build(out):
    out.mkdir(parents=True, exist_ok=True)
    samples, programs, controls = [], [], []
    write_sources(out)
    with ZipFile(out / "public-inputs.zip", "w", ZIP_DEFLATED, compresslevel=6) as visible, ZipFile(
        out / "evaluation-only.zip", "w", ZIP_DEFLATED, compresslevel=6
    ) as blind:
        for case in (*BASE_CASES, *TRANSFER):
            f = source(case)
            x = f.inputs
            # Model-specific projection is narrower than this local agent context.
            package = x.raw()
            package["instruction"] = normalized_order(x)
            package["numbering"] = "workbench"
            visible.writestr(case + "/input.json", json.dumps(package, ensure_ascii=False, indent=2))
            blind.writestr(case + "/task-spec.json", json.dumps(f.goal, ensure_ascii=False, indent=2))
            expected = "block" if case == "S06" or case.endswith("-missing") else "deliver"
            require(bool(x.blocked) == (expected == "block"), "Admission inconsistent with case design")
            controls.extend(dict(case=case, **c) for c in intended(x))
            samples.append(
                dict(
                    case_id=case,
                    parent=x.scene,
                    subset=(
                        "transfer"
                        if case in TRANSFER
                        else ("supplement" if case.endswith("-low") else "original")
                    ),
                    task=x.instruction,
                    profile=x.profile,
                    input_hash=sha(x.raw()),
                    public_hash=sha(package),
                    inputs=x.hashes,
                    steps=len(x.steps),
                    transitions=len(x.operations),
                    points=len(x.points),
                    materials=len(x.materials),
                    carriers=len(x.pallets),
                )
            )
            programs.append(
                dict(
                    case_id=case,
                    goal=sha(f.goal),
                    expect=expected,
                    gate="geometry" if case == "S06" else "capability" if expected == "block" else None,
                )
            )
    lines(out / "generation.jsonl", samples)
    lines(out / "labels.jsonl", programs)
    lines(out / "conditions.jsonl", controls)
    return samples


def publish_cases(root, out):
    """Bind the allowed evaluation units to the hashes actually obtained during this study."""
    tests, labels = [], []
    for kind in ("controlled", "natural"):
        for line in (root / (kind + ".jsonl")).read_text(encoding="utf8").splitlines():
            row = json.loads(line)
            uid = row["id"]
            tests.append(
                dict(
                    program_id=uid,
                    case_id=row["case"],
                    input_hash=row["input"],
                    kind=kind,
                    source=row.get("origins", [f"paired/{uid}/first"]),
                    has_source=row.get("has_source", True),
                    paired=row.get("selected", True),
                )
            )
            if "label" in row:
                labels.append(dict(program_id=uid, **row["label"]))
    lines(out / "repair.jsonl", tests)
    lines(out / "defect-labels.jsonl", labels)
    units = []
    for file in sorted(root.glob("frozen/*/*/freeze.json")):
        rec = read(file)
        for c in intended(source(rec["case"]).inputs):
            units.append(
                dict(
                    case_id=rec["case"],
                    final_hash=rec["hashes"]["process"],
                    freeze_hash=rec["digest"],
                    condition_id=c["id"],
                    expected=c["expect"],
                    condition_hash=sha(c),
                )
            )
    lines(out / "robustness.jsonl", units)
    return len(tests), len(units)


def unpack_if_missing(out):
    """Recover only absent v3 inputs. Never replace a file in a different upstream version."""
    import re

    with ZipFile(out / "upstream.zip") as z:
        for k in z.namelist():
            require(
                bool(
                    re.fullmatch(
                        r"S\d\d/(?:upstream/(?:id-map|input|steps|execution)|(?:original|variation-01)/Ours/(?:points|trajectory|request))\.json",
                        k,
                    )
                ),
                "Invalid archive path",
            )
            file = V3 / k
            if not file.is_file():
                write(file, z.read(k))
            else:
                require(sha(file) == sha(z.read(k)), "Refuse to overwrite changed upstream file: " + k)
