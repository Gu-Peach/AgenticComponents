"""Offline reader for a released 017 report. No service, local job cache or model keys."""

import json
from pathlib import Path
from zipfile import ZipFile
from algorithms.contracts import APPS, digest, read, require

EVIDENCE = APPS / "docs/development-plans/evidence/017"


def verify(path=EVIDENCE):
    report = read(path / "report.json")
    scope = report["scope"]
    checked = []
    calls = {}
    require(len(scope) == len(set(scope)), "SCOPE", "场景标识重复")
    for file in path.glob("*.zip"):
        with ZipFile(file) as archive:
            names = archive.namelist()
            require(
                len(names) == len(set(names))
                and archive.testzip() is None
                and all(not Path(name).is_absolute() and ".." not in Path(name).parts for name in names),
                "ZIP",
                "文件损坏或条目重复 " + file.name,
            )
    for provider, model in report["models"].items():
        require(
            model["calls"] <= model["used"] <= 40
            and sum(row["requests"] for row in model["rows"]) == model["calls"],
            "COST",
            "模型计数不一致",
        )
        with ZipFile(path / f"{provider}-evidence.zip") as archive:
            for row in model["rows"]:
                key = row["scene"]

                def load(name):
                    return json.loads(archive.read(key + "/" + name))

                job = load("result.json")
                for call in job["modelCalls"]:
                    if call["ok"]:
                        role = call["role"]
                        decision = job["controlProposal" if role == "control" else "proposal"]
                        calls[provider, key, role] = (
                            call["inputHash"],
                            call["request"],
                            call["seconds"],
                            decision["valid"],
                        )
                require(
                    key in scope
                    and job["sceneId"] == key
                    and job["provider"] == provider
                    and [item["inputHash"] for item in job["modelCalls"]] == row["inputHashes"],
                    "INPUT",
                    key,
                )
                if row.get("reviewedCalls"):
                    reviews = load("request-review.json")
                    require(
                        len(reviews) == row["requests"]
                        and all(
                            r["reconstructedMessageHash"] == r["measuredMessageHash"] == h
                            for r, h in zip(reviews, row["inputHashes"])
                        ),
                        "REQUEST",
                        key,
                    )
                    for review in reviews:
                        for image in review["images"]:
                            require(
                                digest(archive.read(key + "/" + image["path"])) == image["sha256"],
                                "IMAGE",
                                key,
                            )
                if not row["verified"]:
                    require(row["outcome"] != "delivered", "UNMEASURED", key)
                    continue
                if key == "S06":
                    require(
                        job["error"]["code"] == "TARGET_UNREACHABLE"
                        and job["error"]["material"] == "M04"
                        and job["error"]["stage"] == "points"
                        and job["error"]["available_m"] < job["error"]["required_m"]
                        and all(
                            key + "/" + n not in archive.namelist()
                            for n in ("process.py", "compiled.json", "acceptance.json")
                        ),
                        "EXPECTED_BLOCK",
                        key,
                    )
                    checked.append((provider, key, "blocked"))
                    continue
                proof = load("audit.json")
                run = load("acceptance.json")
                compiled = load("compiled.json")
                require(
                    proof["runId"] == run["runId"] == row["runId"]
                    and proof["status"] == "passed"
                    and run["status"] == "succeeded"
                    and run["verified"]
                    and run["resources"] == {}
                    and proof["delivered"] == row["delivered"],
                    "RUN",
                    key,
                )
                require(
                    run["sourceHash"]
                    == compiled["hash"]
                    == row["programHash"]
                    == digest(archive.read(key + "/process.py"))
                    and run["goalHash"] == compiled["goalHash"] == digest(load("task-spec.json"))
                    and compiled["treeHash"] == digest(load("tree.json"))
                    and compiled["stHash"] == digest(archive.read(key + "/program.st")),
                    "PROGRAM",
                    key,
                )
                if compiled.get("bundleHash"):
                    require(
                        digest(archive.read(key + "/scene.bundle.json")) == compiled["bundleHash"],
                        "PACKAGE",
                        key,
                    )
                points = load("points.json")
                candidate = points.pop("candidate_sha256")
                require(
                    candidate
                    == digest(points)
                    == row["planHash"]
                    == compiled["pointsHash"]
                    == run["candidate"]
                    and len(points["points"]) == row["points"]
                    and len(points["segments"]) == row["segments"],
                    "POINTS",
                    key,
                )
                if job["program"].get("bindingHash"):
                    index = load("call-map.json")
                    require(
                        job["program"]["bindingHash"] == digest(index)
                        and {v for a in index.values() for v in a["transitions"]}
                        == {p["transition"] for p in points["points"]},
                        "TRACE",
                        key,
                    )
                if row.get("terminalEvents"):
                    events = [json.loads(s) for s in archive.read(key + "/runtime.jsonl").splitlines()]
                    require(
                        len(events) == len(set(r["eventId"] for r in events)) == row["terminalEvents"]
                        and all(
                            r["programHash"] == row["programHash"]
                            and r["runId"] == run["runId"]
                            and r["seq"] == n
                            for n, r in enumerate(events, 1)
                        )
                        and sum(r["type"] == "delivery" for r in events) == row["delivered"],
                        "TELEMETRY",
                        key,
                    )
                checked.append((provider, key, "delivered"))
    if "pairedRequests" in report:
        compared = set()
        for comparison in report["pairedRequests"]:
            key, role = comparison["scene"], comparison["role"]
            require((key, role) not in compared, "PAIR", "重复配对 " + key)
            compared.add((key, role))
            for provider in ("llm", "dashscope"):
                require(
                    calls.get((provider, key, role))
                    == (
                        comparison["inputHash"],
                        comparison[provider + "Request"],
                        comparison[provider + "Seconds"],
                        comparison[provider],
                    ),
                    "PAIR",
                    "两侧请求、结果或耗时不匹配 " + key,
                )
        if (
            all(
                len(r["rows"]) == len(scope) and r["verified"] == len(scope)
                for r in report["models"].values()
            )
            and {"dashscope", "llm"} <= report["models"].keys()
        ):
            for provider in ("llm", "dashscope"):
                require(
                    compared == {(s, r) for p, s, r in calls if p == provider}, "PAIR", "缺少可比的模型请求"
                )
    if report.get("portable"):
        with ZipFile(path / "workcells.zip") as pack:
            for case in report["cases"]:
                root = case["id"] + "/"
                doc = json.loads(pack.read(root + case["id"] + ".scene.json"))
                require(
                    doc["format"] == "agentic-scene/1"
                    and doc["sceneId"] == case["id"]
                    and doc["sampleOrder"]["instruction"] == case["order"],
                    "DOCUMENT",
                    root,
                )
                for filename in ("example/", "alternate/"):
                    folder = root + filename
                    if folder + "audit.json" not in pack.namelist():
                        continue
                    receipt = json.loads(pack.read(folder + "audit.json"))
                    require(
                        receipt["status"] == "passed"
                        and receipt["sourceHash"] == digest(pack.read(folder + "process.py")),
                        "WORKCELL",
                        root,
                    )
    for image in (path / "screens").glob("*.png"):
        require(image.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", "SCREENSHOT", image.name)
    return checked


if __name__ == "__main__":
    for provider, key, status in verify():
        print(provider, key, status)
