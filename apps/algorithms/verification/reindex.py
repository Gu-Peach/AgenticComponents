"""Rebuild only a verified program's action index in a new offline audit directory.
Never contacts a provider. Reject any difference in compiled DSL, task, or point inputs.
"""

from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
import re
import shutil
from algorithms.contracts import APPS, digest, read, require, save
from algorithms.generation import generate
from algorithms.planning.routes import plan_routes
from algorithms.scene.assembly import assemble


def actions(source: Path, destination: Path):
    job = read(source / "result.json")
    metadata = {
        "kind": "offline-action-index/1",
        "originalLabel": source.parents[1].name,
        "requestHashes": [r["inputHash"] for r in job["modelCalls"]],
    }
    require(not destination.exists(), "OUTPUT", "复核目录已存在 " + destination.name)
    if job["status"] == "blocked":
        require(
            job["sceneId"] == "S06" and job["error"]["code"] == "TARGET_UNREACHABLE" and "program" not in job,
            "BLOCKED",
            "非预期的阻断",
        )
        shutil.copytree(source, destination)
        save(destination / "lineage.json", metadata)
        return
    require(job["status"] == "ready", "READY", "该程序尚未编译")
    scene = assemble(read(source / "snapshot.json"), APPS / ".agentic/assets")
    network = plan_routes(scene, job["order"], read(source / "sag.json"))
    plan = read(source / "stage1/steps.json")
    execution = read(source / "stage1/execution.json")
    points = read(source / "points.json")
    goal = digest(read(source / "task-spec.json"))
    program = job["program"]
    require(
        job["steps"] == network.steps == plan["steps"] and job["points"] == points,
        "ROUTES",
        "工步或点表与原始版本不同",
    )
    require(goal == program["goalHash"] == job["compiled"]["goalHash"], "GOAL", "原任务书发生变化")
    control = job.get("controlProposal", job["proposal"])
    with TemporaryDirectory() as temp:
        scratch = Path(temp)
        version = generate(scene, network, plan, execution, points, control, scratch, goal)
        require(
            program["hash"]
            == version["hash"]
            == job["compiled"]["hash"]
            == digest((source / "process.py").read_bytes())
            and digest(read(scratch / "tree.json"))
            == digest(read(source / "tree.json"))
            == job["compiled"]["treeHash"]
            and program["body"] == version["body"],
            "IDENTITY",
            "工艺或控制树已变化，拒绝关联 " + source.name,
        )
        index = read(scratch / "call-map.json")
        expected = {t for step in plan["steps"] for t in step["transition_ids"]}
        require({t for row in index.values() for t in row["transitions"]} == expected, "TRACE", "工步未覆盖")
        metadata.update(
            sourceHash=program["hash"],
            pointsHash=points["candidate_sha256"],
            goalHash=goal,
            bindingHash=version["bindingHash"],
            transitions=len(expected),
            calls=len(index),
            sharedActions=sum(len(row["transitions"]) > 1 for row in index.values()),
            changedLinks=sum(program["lineMap"].get(k) != v for k, v in version["lineMap"].items()),
        )
        # Preserve the original requests, measured answers, outputs, and any first replay.
        shutil.copytree(
            source,
            destination,
            ignore=shutil.ignore_patterns("acceptance.json", "audit.json", "runtime.jsonl"),
        )
        before = destination / "original"
        before.mkdir()
        for name in ("result.json", "call-map.json", "schedule.json", "acceptance.json", "audit.json"):
            if (source / name).exists():
                shutil.copyfile(source / name, before / name)
        for name in ("call-map.json", "schedule.json"):
            shutil.copyfile(scratch / name, destination / name)
        job["program"] = version
        save(destination / "result.json", job)
        save(destination / "lineage.json", metadata)


def main():
    parser = ArgumentParser()
    parser.add_argument("--provider", choices=("local", "llm", "dashscope"), required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--recheck")
    parser.add_argument("--target", required=True)
    args = parser.parse_args()
    for label in (args.label, args.recheck, args.target):
        require(not label or re.fullmatch(r"[a-zA-Z0-9_-]{1,36}", label), "LABEL", "运行标签不合法")
    base = APPS / ".agentic/evaluation"
    root = base / args.label / args.provider
    saved = sorted(p.parent for p in root.glob("*/result.json"))
    require(saved, "INPUT", "原始测量数据不存在")
    for folder in saved:
        selected = base / args.recheck / args.provider / folder.name if args.recheck else folder
        if not (selected / "result.json").is_file():
            selected = folder
        target = base / args.target / args.provider / folder.name
        actions(selected, target)
        info = read(target / "lineage.json")
        print(
            target.name, info.get("calls", 0), "calls", info.get("transitions", 0), "transitions", flush=True
        )


if __name__ == "__main__":
    main()
