
"""Paper data resolver. Check immutable scene text and fetch only the referenced shared GLBs."""
from __future__ import annotations

import shutil
from pathlib import Path

from common import APPS, HERE, IDS, ROOT, digest, load

DATA = HERE.parents[1] / "dataset"
PAIRED = DATA / "workbench"
SCENE_DATA = DATA / "scenes"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def materialize(destination: Path | None = None):
    scenes = load(SCENE_DATA / "manifest.json")
    require([s["scene"] for s in scenes] == IDS, "Missing or duplicate source scenes")
    expected = {}
    for info in scenes:
        sid = info["scene"]
        origin = SCENE_DATA / sid
        manifest = load(origin / "scene.json")
        require(manifest["id"] == sid, sid)
        names = {f.relative_to(origin).as_posix() for f in origin.rglob("*") if f.is_file()}
        require(names == set(info["source_files"]), f"{sid}: unregistered or missing input")
        model = APPS / "public/scene" / sid / manifest["model"]
        require(model.resolve().is_relative_to((APPS / "public/scene" / sid).resolve()), sid)
        require(model.relative_to(ROOT).as_posix() == info["model_path"], sid)
        require(digest(model) == info["model_sha256"] == manifest["model_sha256"], f"{sid}: stale GLB")
        for name, h in info["source_files"].items():
            require(digest(origin/name) == h, f"{sid}: changed input {name}")
        if destination is not None:
            dest = destination / sid
            shutil.copytree(origin, dest)
            target = dest / manifest["model"]
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(model, target)
        expected[sid] = info["bundle_sha256"]
    return expected


def validate_cases():
    design = load(PAIRED / "实验用例矩阵.json")
    definitions = {q["case_id"]:q for s in design["scenes"] for q in s["candidates"]}
    cards = load(PAIRED / "cards.json")
    require(len(cards) == 60 and cards.keys() == definitions.keys(), "Case matrix differs")
    for key, card in cards.items():
        require(card["change"] == definitions[key]["change"], key)
        source = SCENE_DATA / key[:3]
        modified = PAIRED / "edits" / key
        names = {p.relative_to(modified).as_posix() for p in modified.rglob("*") if p.is_file()}
        require(names == set(card["patches"]), f"{key}: changed input set")
        for name, patch in card["patches"].items():
            require(digest(modified/name) == patch["sha256"] != digest(source/name), f"{key}: {name}")
        goal = (modified if "task-spec.json" in names else source) / "task-spec.json"
        require(digest(goal) == card["goal"], f"{key}: changed task")
    return len(cards)


if __name__ == "__main__":
    print(f"Verified {len(materialize())} scene packages and {validate_cases()} paired inputs.")
