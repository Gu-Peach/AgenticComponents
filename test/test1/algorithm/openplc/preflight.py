"""V4 实验准入盘点。只读工作台发布包与已有证据，不生成 ST 或填报 PLC 结果。"""
from __future__ import annotations

import argparse
import ast
import csv
import gzip
import hashlib
import io
import json
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

from obligations import project

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
INPUTS = LAB / "dataset/openplc"
SCENES = LAB.parents[1] / "apps/public/scene"
ARCHIVE = LAB / "results/workbench"
SELECTED = ("S01", "S08")
VARIANTS = ("O", "V1", "V2", "V3", "D1", "D2", "D3", "D4", "F1", "F2")
REPEATS = 3
PAPER_NAMES = {"V1": "C1", "V2": "C2", "V3": "C3"}
STAGES = ("T1", "T2", "T3")
WORKBENCH_FILES = (
    "scripts/build-scene-catalog.py",
    "src/runtime/engine/SceneRuntimeProgram.ts",
    "src/runtime/scheduler/ProcessScheduler.ts",
    "src/runtime/scheduler/ResourceArbiter.ts",
    "src/runtime/scheduler/RequestBook.ts",
    "src/runtime/assembly/SceneRuntimeAssembler.ts",
    "src/devices/conveyor/behavior.ts",
    "src/runtime/assembly/SceneConditionBindings.ts",
    "src/runtime/signals/ConditionEvaluator.ts",
    "src/runtime/assembly/IndexedProcessingRuntimeAssembler.ts",
)
LAB_FILES = ("controllers.ts", "guard.ts", "faults.ts", "trace.ts", "replay.ts", "oracle.py", "evaluate.py")


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def csv_bytes(rows):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8-sig")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def paper_id(case):
    sid, code = case.split("-")
    return f"{sid}-{PAPER_NAMES.get(code, code)}"


def stage(sid, variant):
    if variant in ("D1", "D2"):
        return "static"
    if variant == "O" or (sid, variant) == ("S08", "D4"):
        return "T1"
    return "T3" if variant in ("F1", "F2") else "T2"


def schedule(rows):
    plan = {}
    cumulative = 0
    for tier in STAGES:
        selected = [row for row in rows if row["stage"] == tier]
        runs = sum(r["planned_pairs"] for r in selected) * 2
        cumulative += runs
        plan[tier] = {
            "configurations": len(selected),
            "main_inputs": sum(r["cohort"] == "paired" for r in selected),
            "closed_loop_runs_both_backends": runs,
            "cumulative_runs_both_backends": cumulative,
            "estimated_ticks_one_backend": sum(r["prior_native_ticks"] * r["planned_pairs"] for r in selected),
        }
    require([plan[k]["configurations"] for k in STAGES] == [4, 9, 4], "分级输入数量变化")
    require([plan[k]["main_inputs"] for k in STAGES] == [3, 9, 4], "主输入与负对照混算")
    return plan


def task_expression(program):
    tree = ast.parse(program.decode("utf-8-sig"))
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Name) and n.func.id == "process"]
    require(len(calls) == 1, "工艺入口不唯一")
    return ast.dump(next(arg.value for arg in calls[0].keywords if arg.arg == "task"))


def change_inventory(archive, frozen, cards):
    """按模型语义标注 E4，文件触及次数由归档中每个候选与父例的摘要差异计算。"""
    rows = []
    labels = {
        "标识改名": "标识对照",
        "订单子集": "产品侧订单",
        "设备参数": "资源",
        "新增等待": "工艺",
        "改分度工艺": "工艺与资源",
    }

    def append(case, kind, desc, files, batch):
        sid = case.split("-")[0]
        group = labels[kind]
        rows.append({
            "case_id": case, "paper_case_id": paper_id(case), "batch": batch,
            "change": desc, "category": group, "order_scope": int(kind == "订单子集"),
            "process_logic": int("工艺" in group), "resource_settings": int("资源" in group),
            "rename_only": int(kind == "标识改名"), "file_touches": len(files),
            "files": " | ".join(f"{sid}/{path}" for path in sorted(files)),
        })

    for entry in csv.DictReader((ARCHIVE / "changes.csv").read_text(encoding="utf-8-sig").splitlines()):
        case = entry["id"]
        files = cards[case]["patches"]
        require(set(files) == set(json.loads(entry["files"])), f"{case} 变更清单不符")
        for name, patch in files.items():
            digest = sha(archive.read(f"inputs/edits/{case}/{name}"))
            require(digest == patch["sha256"] != frozen["inputs"][f"public/scene/{case[:3]}/{name}"], case)
        append(case, entry["kind"], entry["description"], files, "E4")
    extra = json.loads(archive.read("inputs/transfer/lock.json"))["inputs"]
    for sid, cfg in extra.items():
        root = f"inputs/transfer/{sid}/"
        paths = [name[len(root):] for name in archive.namelist() if name.startswith(root)]
        files = [p for p in paths if sha(archive.read(root + p)) != frozen["inputs"][f"public/scene/{sid}/{p}"]]
        append(f"{sid}-X", "订单子集" if "quantity" in cfg else "设备参数", cfg["description"], files, "追加")
    require(len(rows) == len({r["case_id"] for r in rows}) == 22, "E4 变更数量变化")
    return rows


def walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


def inspect_scene(sid, inventory, builds, archive):
    folder = SCENES / sid
    raw = (folder / ".generated/scene.bundle.json").read_bytes()
    b = json.loads(raw)
    p = b["process"]
    require(sha(raw) == builds["41"] == builds["73"], f"{sid} 发布包已变化，另立批次")
    require(p["schema_version"] == "ac-coordination-ir/0.4", f"{sid} IR 版本不同")
    require(p["language"] == "ac-declarative/0.4" and p["scene_id"] == sid, sid)
    for name, digest in b["source_hashes"].items():
        require(sha((folder / name).read_bytes()) == digest, f"{sid} 源文件已变化 {name}")
    model = json.loads((folder / "scene.json").read_bytes())["model"]
    require(sha((folder / model).read_bytes()) == b["model_sha256"], f"{sid} GLB 不匹配")
    witness = json.loads(archive.read(f"reference/{sid}/O.json"))
    require(witness["goal"] == json.loads((folder / "task-spec.json").read_bytes()), sid)
    require(witness["order"] == p["task"], f"{sid} 订单不匹配")
    kinds = Counter(o["kind"] for o in walk(p["body"]) if "kind" in o)
    calls = [n for n in walk(p["body"]) if n.get("kind") == "invoke"]
    require(len(calls) == len(b["calls"]), f"{sid} 调用点计数不同")
    pairs = sorted({(n["device"]["name"], n["behavior"]) for n in calls})
    devices = {d["instance_id"]: d["contract"] for d in b["devices"]}
    roots, leaves, providers = {}, {}, set()
    ops = Counter()
    for instance, name in pairs:
        key = f"{instance}.{name}"
        spec = devices[instance]
        model = spec["runtime_contract"]["condition_model"]
        behavior = next(x for x in spec["transport_behaviors"] if x["behavior_id"] == name)
        conditions = behavior["condition_contract"]
        checks = (conditions["preconditions"] + conditions["sustaining_conditions"]
                  + behavior["completion_contract"]["checks"])
        for check in checks:
            name_in_spec = check["key"]
            entry = model["expressions"][name_in_spec]
            root = f"{instance}/{name_in_spec}"
            if root in roots:
                continue
            roots[root] = entry["status"]
            for exp in walk(entry["expr"]):
                if "op" not in exp:
                    continue
                ops[exp["op"]] += 1
                if exp["op"] == "ref":
                    binding = model["bindings"][exp["binding"]]
                    leaves[(instance, exp["binding"])] = binding["kind"]
                    if binding.get("provider"):
                        providers.add(binding["provider"])
        require(key in inventory["actions"], f"{sid} 未归档的行为 {key}")
    return {
        "ir": p["schema_version"],
        "bundle_sha256": sha(raw),
        "task_spec_sha256": b["source_hashes"]["task-spec.json"],
        "ir_node_kinds": dict(sorted(kinds.items())),
        "instance_actions": [f"{d}.{a}" for d, a in pairs],
        "condition_roots": dict(Counter(roots.values())),
        "root_status": roots,
        "expression_operators": dict(sorted(ops.items())),
        "unique_instance_bindings": dict(sorted(Counter(leaves.values()).items())),
        "provider_ids": sorted(providers),
        "historical_tick_budget": inventory["budget"],
    }


def build():
    matrix = json.loads((LAB / "dataset/workbench/实验用例矩阵.json").read_bytes())
    inventory = json.loads((ARCHIVE / "e1-inventory.json").read_bytes())["scenes"]
    env = json.loads((ARCHIVE / "environment.json").read_bytes())
    summary = json.loads((ARCHIVE / "summary.json").read_bytes())
    index = {(x["scene"], x["case"], x["method"]): x for x in summary["primary"]}
    planned = [(sid, v, "M") for sid in SELECTED for v in VARIANTS] + [("S08", "D4", "M-A3")]
    ref = {"status": "input_preflight", "source_batch": env["batch"], "scenes": {}}
    rows, timing, examples = [], set(), {}
    ref["evidence_sha256"] = sha((ARCHIVE / "evidence.zip").read_bytes())
    require(ref["evidence_sha256"] == env["archive"]["archive_sha256"], "归档摘要不符")
    with ZipFile(ARCHIVE / "evidence.zip") as archive:
        frozen = json.loads(archive.read("freeze.json"))
        inputs = {f"apps/{f}": frozen["inputs"][f] for f in WORKBENCH_FILES}
        inputs.update({f"test/test1/algorithm/workbench/{f}": sha(archive.read("harness/" + f)) for f in LAB_FILES})
        for relative, expected in inputs.items():
            require(sha((LAB.parents[1] / relative).read_bytes()) == expected, "基线文件已变化 " + relative)
        ref["checked_reference_files"] = inputs
        require(matrix == json.loads(archive.read("inputs/cases/reviewed.json")), "用例定义已变化")
        raw_cards = json.loads(archive.read("inputs/cases/cards.json"))
        changes = change_inventory(archive, frozen, raw_cards)
        ref["change_inventory"] = {
            "categories": dict(Counter(x["category"] for x in changes)),
            "file_touches": sum(x["file_touches"] for x in changes),
            "distinct_files": len({name for x in changes for name in x["files"].split(" | ")}),
        }
        for sid in SELECTED:
            ref["scenes"][sid] = inspect_scene(sid, inventory[sid], env["original_builds"][sid], archive)
            original = archive.read(f"inputs/original/{sid}/process.py")
            dropped = archive.read(f"inputs/edits/{sid}-D4/process.py")
            require(original != dropped and task_expression(original) == task_expression(dropped),
                    f"{sid}-D4 必须改变程序并保留任务声明")
            for v in ("O", "V1", "V2", "V3"):
                pair = json.loads(archive.read(f"reference/{sid}/{v}.json"))
                sample = json_bytes(project(pair["goal"], pair["order"]))
                name = f"examples/{sid}/obligations.json"
                if v == "O":
                    examples[name] = sample
                elif v == "V2":
                    require(sample != examples[name], "子订单应缩小核验范围")
                    examples[f"examples/{sid}-V2/obligations.json"] = sample
                else:
                    require(sample == examples[name], f"{sid}-{v} 意外改动放行义务")
        attempts = defaultdict(list)
        for line in archive.read("runs.jsonl").decode().splitlines():
            item = json.loads(line)
            if item["batch"] == "confirmed":
                attempts[(item["case"], item["method"])].append(item)
        for sid, v, method in planned:
            case = f"{sid}-{v}"
            card = raw_cards[case]
            history = index[sid, v, method]
            group = attempts[case, method]
            ready = history["stage"] == "finished"
            require(ready == (v not in ("D1", "D2")), f"{case} 准入阶段变化")
            repetitions = list(range(1, REPEATS + 1)) if ready else [1]
            require(sorted(x["repeat"] for x in group) == repetitions, f"{case} 轮次不完整")
            require({x["sha256"] for x in group} == {history["sha256"]}, f"{case} 历史记录不一致")
            blob = archive.read(group[0]["path"])
            require(sha(blob) == history["sha256"], f"{case} 证据哈希错误")
            trial = json.loads(gzip.decompress(blob))
            require((trial["scene"], trial["variant"], trial["method"]) == (sid, v, method), case)
            require(trial["stage"] == history["stage"] and trial["status"] == history["terminal"], case)
            require(trial["ticks"] == history["ticks"], case)
            if ready:
                timing.add(json.dumps(trial["deadlines"], sort_keys=True))
                require(sum(e[1] == "submit" for e in trial["events"]) == history["submitted"], case)
                require(len(trial["control"].get("guards", [])) == history["guards"], case)
                require(trial["bundle"], case)
                if v in ("F1", "F2"):
                    require(trial["bundle"] == ref["scenes"][sid]["bundle_sha256"], case)
                    require(trial["control"].get("injection"), f"{case} 历史故障未触发")
            if v.startswith(("F", "D")):
                require(card["goal"] == ref["scenes"][sid]["task_spec_sha256"], f"{case} 目标漂移")
            sample = f"examples/{sid}{'-V2' if v == 'V2' else ''}/obligations.json"
            rows.append({
                "case_id": case, "paper_case_id": paper_id(case), "profile": method, "stage": stage(sid, v),
                "cohort": "guard_off" if method == "M-A3" else ("paired" if ready else "frontend"),
                "input_change": card["change"], "planned_pairs": REPEATS if ready else 0,
                "planned_closed_loops": REPEATS * 2 if ready else 0,
                "release_example": sample if ready else "",
                "release_example_sha256": sha(examples[sample]) if ready else "",
                "task_sha256": card["goal"], "bundle_sha256": trial.get("bundle", ""),
                "prior_native_verdict": history["verdict"], "prior_native_ticks": history["ticks"],
                "prior_submits": history["submitted"], "prior_release_checks": history["guards"],
                "prior_native_gzip_sha256": history["sha256"],
            })
    require(len(timing) == 1, "存在多组时限，请显式分层")
    ref["deadlines_ticks"] = json.loads(timing.pop())
    ref["planned_case_counts"] = dict(Counter(x["cohort"] for x in rows))
    ref["V4b"] = schedule(rows)
    ref["planned_paired_runs"] = sum(x["planned_pairs"] for x in rows)
    ref["historical_ticks_one_pass"] = sum(x["prior_native_ticks"] for x in rows if x["cohort"] == "paired")
    ref["distinct_paired_bundles"] = len({x["bundle_sha256"] for x in rows if x["cohort"] == "paired"})
    require(ref["planned_case_counts"] == {"paired": 16, "frontend": 4, "guard_off": 1}, "设计计数漂移")
    require(rows[-1]["bundle_sha256"] == next(
        x["bundle_sha256"] for x in rows if x["case_id"] == "S08-D4"), "消融更改了工艺输入")
    return {
        "inventory.json": json_bytes(ref),
        "cases.csv": csv_bytes(rows),
        "changes-ppr.csv": csv_bytes(changes),
        **examples,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="核对已保存文件，不改写")
    args = parser.parse_args()
    files = build()
    for filename, data in files.items():
        path = INPUTS / filename
        if args.check:
            require(path.read_bytes().replace(b"\r\n", b"\n") == data, f"{filename} 与预检不符")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    print("V4 preflight OK: 22 changes; T1/T2/T3: 24+54+24; 4 static rejects. No simulation in this check.")
