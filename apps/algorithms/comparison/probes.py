"""Local, unscored fault isolation on the saved repair candidates. No model access."""

import difflib
from algorithms.contracts import read, save, digest, require
from .inputs import dsl_data
from .author import compile_direct
from .replay import run
from .transport import ROOT


def patch(source, key):
    if key == "W02":
        return source.replace("material=subject_id(job.material)", "material=job.material")
    if key in ("S14", "W04"):
        return source.replace(
            "payload('R1.pick_and_place', material=", "payload('R1.pick_and_place', grasp='grip', material="
        )
    if key == "S03":
        return source.replace(
            "invoke('s04_stop_out',",
            "invoke('s04_release', C2, 'release_material', subject_id=subject_id(job.material))\n                invoke('s04_stop_out',",
        )
    raise ValueError(key)


def warehouse(source):
    # Fuse adjacent loops without rewriting any device action.
    for code in ("s02", "s04"):
        source = source.replace(
            f"        with repeat('{code}', over=task.jobs, bind='job', limit=3):\n            with seq('{code}_seq'):\n",
            "",
        )
    return source


def probe(provider, key, name, description, transform):
    parent = ROOT / "dsl-1" / provider / key
    before = (parent / "process.py").read_text("utf8")
    original = read(ROOT / provider / key / "dsl/1/score.json")
    require(digest(before.encode()) == original["sourceHash"], "SOURCE", "修复稿已变化")
    folder = ROOT / "diagnostic" / name / provider / key
    scene, kind, query = dsl_data(key)
    altered = transform(before)
    require(altered != before, "UNCHANGED", "诊断未生效")
    summary = {
        "scene": key,
        "provider": provider,
        "test": name,
        "description": description,
        "original": original["sourceHash"],
        "changed": digest(altered.encode()),
        "scored": False,
    }
    if not (folder / "probe.json").exists():
        save(
            folder / "change.diff",
            "".join(
                difflib.unified_diff(
                    before.splitlines(True), altered.splitlines(True), fromfile="model", tofile="probe"
                )
            ).encode(),
        )
        compile_direct(scene, kind, query, folder, altered, {})
        run(folder)
        summary["result"] = read(folder / "verdict.json")
        save(folder / "probe.json", summary)
    else:
        require(read(folder / "probe.json")["changed"] == summary["changed"], "STALE", "诊断版本已变化")


def warehouse_with_release(source):
    return warehouse(source).replace(
        "invoke('s04_b', C2, 'stop_conveying')",
        "invoke('s04_release', C2, 'release_material', subject_id=subject_id(job.material))\n                invoke('s04_b', C2, 'stop_conveying')",
    )


def main():
    for p, k, label, note in [
        ("dashscope", "W02", "material", "将载荷中的数值主体号改回工件引用，保留工位角和动作结构。"),
        ("dashscope", "W04", "grasp", "只在机械臂取放载荷补上 grip 抓取帧。"),
        ("llm", "S14", "grasp", "只在机械臂取放载荷补上 grip 抓取帧。"),
        ("dashscope", "S14", "grasp", "只在机械臂取放载荷补上 grip 抓取帧。"),
        ("dashscope", "S03", "release", "只在出料带停带前补充当前瓶的移交确认。"),
    ]:
        probe(p, k, label, note, lambda text: patch(text, k))
    probe("llm", "W03", "loops", "逐件把进料与存放合并、取出与出料合并，保持所有动作和参数不变。", warehouse)

    probe(
        "llm",
        "W03",
        "loops-release",
        "在合并循环的版本中，只增加出料停带前的逐件移交确认。",
        warehouse_with_release,
    )


if __name__ == "__main__":
    main()
