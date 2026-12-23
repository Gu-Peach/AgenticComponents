"""Shared file conventions. Never load dotenv, task or replay fixtures implicitly."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

ALG = Path(__file__).resolve().parents[1]
LAB = ALG.parent
ROOT = LAB.parents[1]
APPS = ROOT / "apps"
SCENES = APPS / "public/scene"
UPSTREAM = ROOT / "test/test2/algorithm/results"
V10 = UPSTREAM / "stage1-process-steps-v10"
V3 = UPSTREAM / "stage2-geometry-v3"
T1 = ROOT / "test/test1"
ORIGINALS = T1 / "results/workbench"
WORK = ALG / ".work"
IDS = tuple(f"S{i:02}" for i in range(1, 19))


def read(path):
    return json.loads(Path(path).read_bytes())


def sha(data):
    if isinstance(data, Path):
        with data.open("rb") as f:
            h = hashlib.sha256()
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
            return h.hexdigest()
    if not isinstance(data, bytes):
        if not isinstance(data, str):
            data = json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False)
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not isinstance(data, bytes):
        if not isinstance(data, str):
            data = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        data = data.encode("utf-8")
    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
    Path(f.name).replace(path)
    return path


def lines(path, entries):
    return write(path, "".join(json.dumps(e, ensure_ascii=False, allow_nan=False) + "\n" for e in entries))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def one(items, label="record"):
    values = list(items)
    require(len(values) == 1, f"Expected one {label}, found {len(values)}")
    return values[0]


def env_for_worker():
    # No inherited service credentials, Python path overrides or model configuration.
    return {k: v for k, v in os.environ.items() if k.upper() in {
        "PATH", "PATHEXT", "SYSTEMROOT", "TEMP", "TMP", "OS", "HOME", "USERPROFILE",
        "WINDIR", "COMSPEC", "LOCALAPPDATA", "APPDATA", "SYSTEMDRIVE", "LANG"
    }}
