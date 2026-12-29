"""Rebuild both views for every published script. Keep the version and coverage ledger."""

from algorithms.contracts import PUBLIC, read, save, digest, require, encode
from algorithms.verification.st import project
from zipfile import ZipFile, ZIP_DEFLATED


def publish_tree_views(output):
    coverage = []
    with ZipFile(output / "reference-trees.zip", "w", ZIP_DEFLATED, compresslevel=7) as archive:
        for entry in read(PUBLIC / "scene/index.json")["entries"]:
            scene = entry["id"]
            source = PUBLIC / "scene" / scene
            blob = source / ".generated" / "scene.bundle.json"
            require(digest(blob.read_bytes()) == entry["bundleSha256"], "STALE", "内置包摘要变化 " + scene)
            view = project(read(blob))
            steps = {s["source"] for s in view["states"]}
            require(
                set(view["source"]) == steps
                and digest((source / "process.py").read_bytes()) == view["programHash"],
                "ST",
                "映射或源码摘要不同 " + scene,
            )
            commands = sum(bool(s["command"]) for s in view["states"])
            archive.write(source / "process.py", scene + "/process.py")
            archive.writestr(scene + "/program.st", view["st"].encode())
            archive.writestr(
                scene + "/node-map.json",
                encode(
                    {
                        key: view[key]
                        for key in (
                            "programHash",
                            "stHash",
                            "source",
                            "states",
                            "commands",
                            "origin",
                            "structure",
                        )
                    }
                ),
            )
            coverage.append(
                {
                    "scene": scene,
                    "source": view["origin"],
                    "nodes": len(steps),
                    "mappedNodes": len(view["source"]),
                    "states": len(view["states"]),
                    "calls": commands,
                    "programHash": view["programHash"],
                    "stHash": view["stHash"],
                }
            )
    save(output / "st-coverage.json", coverage)
    return coverage
