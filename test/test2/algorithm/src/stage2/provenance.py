"""校准修订的核验清单。对同一运行的每个历史输入进行字节比较，记录最后一次执行的来源。"""

from pathlib import Path
from collections import Counter
from artifact_io import save
from stage1.prepare_scene import read_json
from .problem import file_sha


def link_versions(roots, descriptions):
    """保持原有各版本记录不变，汇总既有版本中的已验执行证据。"""
    if len(descriptions) != len(roots) - 1:
        raise ValueError("修订说明数量与版本不符")
    current = roots[-1]
    paths = sorted(p.parent.relative_to(current).as_posix() for p in current.glob("S*/**/request.json"))
    for folder in roots:
        protocol = read_json(folder / "protocol.json")
        if not set(r["path"] for r in protocol["jobs"]).issubset(paths):
            raise ValueError("缺少必需的主实验")
    calibrations = []
    source = {k: 0 for k in paths}
    for i, (a, b, name) in enumerate(zip(roots, roots[1:], descriptions), 1):
        old, new = read_json(a / "protocol.json"), read_json(b / "protocol.json")
        for field in ("engine", "inputs", "jobs", "plan", "runtime"):
            if old[field] != new[field]:
                raise ValueError(f"版本间 {field} 不一致")
        changed = []
        for path in paths:
            f, g = a / path, b / path
            if file_sha(f / "request.json") != file_sha(g / "request.json"):
                source[path] = i
                changed.append(path)
            elif file_sha(f / "replay.json") != file_sha(g / "replay.json"):
                raise ValueError(f"{path} 对同一个请求回放了两次")
        calibrations.append(
            {
                "name": name,
                "prior": file_sha(a / "protocol.json"),
                "current": file_sha(b / "protocol.json"),
                "changed_paths": changed,
                "fresh": len(changed),
                "same": len(paths) - len(changed),
            }
        )
    records = []
    for path, index in source.items():
        parent = roots[index] / path
        for key in ("request.json", "replay.json"):
            if file_sha(parent / key) != file_sha(current / path / key):
                raise ValueError("执行来源不一致 " + path)
        records.append(
            {
                "path": path,
                "revision": index,
                "request_sha256": file_sha(parent / "request.json"),
                "replay_sha256": file_sha(parent / "replay.json"),
            }
        )
    result = {
        "schema": "stage2-provenance/1",
        "calibrations": calibrations,
        "evidence": records,
        "criterion": "输入、执行器、运行环境和同一路径下的完整请求逐字节一致才可沿用，不跨方法、配置或种子。",
        "changed": [k for k, n in source.items() if n],
        "identical": [k for k, n in source.items() if not n],
        "sources": dict(Counter(source.values())),
    }
    save(current / "evidence-reuse.json", result)
    return result


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description="将多轮校准统一为一份可追溯的证据清单")
    p.add_argument("versions", type=Path, nargs="+")
    p.add_argument("--change", action="append", required=True)
    ns = p.parse_args()
    print(link_versions(ns.versions, ns.change)["sources"])
