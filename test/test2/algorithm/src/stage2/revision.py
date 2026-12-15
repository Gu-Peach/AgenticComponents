"""校准修订的增量回放。重新求解所有方法和种子，仅对逐字节相同的同一提交沿用独立执行记录。"""

from pathlib import Path
from shutil import copy2

from artifact_io import save
from stage1.prepare_scene import read_json
from .problem import file_sha
from .benchmark import run_replays, submission_paths


def compare_inputs(previous, out):
    old, new = (read_json(folder / "protocol.json") for folder in (previous, out))
    for key in ("engine", "inputs", "plan", "runtime", "jobs"):
        if old[key] != new[key]:
            raise ValueError(f"两次归档的 {key} 不一致，不能沿用回放")
    for key, digest in new["sha256"].items():
        if key.endswith((".ts", ".mjs", "validation.py")) and old["sha256"][key] != digest:
            raise ValueError(f"执行器 {key} 有变化")
    return new


def amend(previous, out, workers, only_changed=False):
    """不比较成败，不跨方法或种子共享，不重试失败。已有证据不再回放。"""
    proto = compare_inputs(previous, out)
    cfg = proto["plan"]
    cases = submission_paths(out, cfg, proto["jobs"])
    changed = []
    reused = []
    for case in cases:
        relative = case.relative_to(out)
        src = previous / relative
        if not (src / "request.json").exists() or file_sha(case / "request.json") != file_sha(
            src / "request.json"
        ):
            changed.append(relative.as_posix())
            continue
        if only_changed:
            continue
        if not (src / "replay.json").exists():
            raise FileNotFoundError(src / "replay.json")
        record = read_json(src / "replay.json")
        if record["request_sha256"] != file_sha(case / "request.json"):
            raise ValueError("执行器请求指纹不匹配")
        for file, digest in record["artifact_sha256"].items():
            if file_sha(src / file) != digest:
                raise ValueError(f"上次回放证据被修改 {src/file}")
        for file in [*record["artifact_sha256"], "replay.json"]:
            if not (case / file).exists():
                copy2(src / file, case / file)
            if file_sha(src / file) != file_sha(case / file):
                raise ValueError(f"不同结果不能覆盖 {case/file}")
        reused.append(relative.as_posix())
    if only_changed:
        # 两次清单一致后，仅把已变化的场景送入重放器。每个场景的主结果和消融随同核验。
        relevant = [j for j in proto["jobs"] if j["path"] in changed]
        all_selected = submission_paths(out, cfg, relevant)
        if set(changed) != {p.relative_to(out).as_posix() for p in all_selected}:
            raise ValueError("存在部分变化的同池或偏移对照，需要执行完整核验")
        save(out / "changed-submissions.json", changed)
        run_replays(out, cfg, relevant, workers)
    else:
        save(
            out / "evidence-reuse.json",
            {
                "prior_protocol": file_sha(previous / "protocol.json"),
                "changed": changed,
                "identical": reused,
                "criterion": "相同相对路径、完整请求字节、执行器和物理输入完全一致",
            },
        )
        run_replays(out, cfg, proto["jobs"], workers)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="对接同一执行器的不可变历史证据")
    parser.add_argument("previous", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--only-changed", action="store_true")
    ns = parser.parse_args()
    amend(ns.previous.resolve(), ns.out.resolve(), ns.workers, ns.only_changed)
