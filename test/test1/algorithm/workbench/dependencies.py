"""Install optional Python controls into a private batch directory only."""

from __future__ import annotations
import argparse
import hashlib
import io
import subprocess
import sys
import tarfile
from pathlib import Path

from common import WORK, write

SMACH = "f14c51a949519a6532125cc1fa5d026e07e210a0"
SKIROS = "c4438e71a25978b14c30191539e4de68943fe863"
PLC = "a882102c2b1e89ee04fb219b7dd0e1bddb3da632"
PYPI = ("py_trees==2.3.0", "pydot==3.0.4", "pyparsing==3.2.3", "py==1.11.0")


def checkout(slug, commit, allowed, output):
    repo = WORK / "upstream" / slug.split("/")[-1]
    repo.parent.mkdir(parents=True, exist_ok=True)
    if not (repo / ".git").exists():
        subprocess.run(["git", "init", "--quiet", str(repo)], check=True)
    if subprocess.run(
        ["git", "-C", str(repo), "cat-file", "-e", commit + "^{commit}"], capture_output=True
    ).returncode:
        subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "fetch",
                "--no-tags",
                "--depth=1",
                "https://github.com/" + slug + ".git",
                commit,
            ],
            check=True,
        )
    # Select Python package files only. The GUI in SkiROS2 includes names illegal on Windows.
    raw = subprocess.check_output(["git", "-C", str(repo), "archive", "--format=tar", commit, *allowed])
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        for obj in archive:
            if not obj.isfile() or not obj.name.endswith((".py", "package.xml")):
                continue
            path = (output / obj.name).resolve()
            if output.resolve() not in path.parents:
                raise ValueError("Unsafe archive path")
            content = archive.extractfile(obj).read()
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists() and path.read_bytes().replace(b"\r\n", b"\n") != content.replace(
                b"\r\n", b"\n"
            ):
                raise ValueError("Dependency drift: " + str(path))
            path.write_bytes(content)


def identify():
    paths = [WORK / "deps/python/py_trees", WORK / "deps/executive_smach/smach/smach", WORK / "skiros"]
    summaries = {}
    for prefix in paths:
        h = hashlib.sha256()
        for f in sorted(prefix.rglob("*.py")):
            if f.name == "setup.py":
                continue
            h.update(f.relative_to(prefix).as_posix().encode())
            h.update(f.read_bytes().replace(b"\r\n", b"\n"))
        summaries[prefix.relative_to(WORK).as_posix()] = h.hexdigest()
    return dict(
        smach={"tag": "3.0.3", "commit": SMACH},
        skiros=SKIROS,
        open_industry=PLC,
        pip=list(PYPI),
        python_package_sources_sha256_lf=summaries,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--install", action="store_true", help="Download the pinned external controllers"
    )
    args = parser.parse_args()
    if args.install:
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--only-binary",
                ":all:",
                "--target",
                str(WORK / "deps/python"),
                *PYPI,
            ],
            check=True,
        )
        checkout("ros/executive_smach", SMACH, ["smach"], WORK / "deps/executive_smach")
        checkout(
            "RobotLabLTH/SkiROS2",
            SKIROS,
            ["skiros2_common", "skiros2_skill", "skiros2_world_model"],
            WORK / "skiros",
        )
    write(WORK / "dependencies.json", identify())
