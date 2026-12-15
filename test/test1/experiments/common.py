"""Shared paths and canonical encodings for the test1 experiment, not a runtime dependency."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
APPS = ROOT / "apps"
WORK = Path(os.environ.get("AC1_WORK", HERE / ".work")).resolve()
SNAP = WORK / "apps"
SCENES = SNAP / "public/scene"
IDS = [f"S{i:02}" for i in range(1, 19)]
FOCUS = ("S01", "S03", "S05", "S06", "S08", "S14")
# Fixed before replay. Expensive batch scenes need more than the 72k S01 budget.
BUDGET = dict(zip(IDS, (90000, 600000, 72000, 120000, 90000, 90000,
                        90000, 72000, 60000, 90000, 160000, 90000,
                        72000, 100000, 60000, 260000, 180000, 180000)))
SEEDS = ("41", "73")


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(path):
    return sha(Path(path).read_bytes())


def write(path, value, *, pretty=True):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) if pretty else canonical(value)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(body + "\n", encoding="utf-8", newline="\n")
    tmp.replace(path)


def command(*args):
    return subprocess.check_output(args, cwd=ROOT, encoding="utf-8", stderr=subprocess.STDOUT).strip()


def bundle(root, scene):
    return root / scene / ".generated" / "scene.bundle.json"
