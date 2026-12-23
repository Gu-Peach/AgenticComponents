"""Use all failures from unprojected 3.1 decisions as a separate repair challenge.

Selection reads the original raw verdict. Algorithms see only source, input and
diagnostics. No projected solution, planning graph answer or task oracle is passed.
"""

from __future__ import annotations

from ac3.core import require, read, write, sha
from ac3.datasets.inputs import source, POSITIVES
from ac3.experiments.assess import cached
from ac3.verification.inspect_dsl import diagnose
from .common import batch, case_file, freeze_files
from .alignment import trial
from .binding_repair import study_one


def raw_failures(root):
    panel = []
    for sid in POSITIVES:
        for i in range(1, 4):
            p = case_file(root, sid, "raw", i)
            raw = read(p / "result.json")
            if raw["passed"]:
                continue
            text = (p / "process.py").read_bytes().decode()
            meta, data = cached(raw["key"])
            require(sha(text) == meta["source"] == raw["source"], "Wrong raw text")
            issues = diagnose(source(sid).inputs, text, meta, data)["issues"]
            panel.append(dict(kind="unprojected", case=sid, code=text, issues=issues, uid=f"{sid}-{i}"))
    require(len(panel) == 6 and len({sha(t["code"]) for t in panel}) == 6, "Different failure panel")
    return panel


def study(root, workers=3):
    freeze_files(
        root,
        "challenge",
        ["challenge.py", "binding_repair.py", "alignment.py", "reconcile.py"],
        dict(panel="every raw failure on the 54 responses", attempts=2, additional_model_calls=0),
    )
    directory = root / "challenge"

    def run_one(item):
        dossier = directory / "repair" / item["uid"]
        write(dossier / "initial.py", item["code"])
        write(dossier / "diagnosis.json", item["issues"])
        study_one(item, directory)
        return trial(item, directory)

    return batch(raw_failures(root), run_one, workers)
