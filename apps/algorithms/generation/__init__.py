"""Code-generation agent and isolated recompilation of its output."""

from pathlib import Path
import importlib.util
import tempfile
from copy import deepcopy
import shutil
from algorithms.contracts import APPS, Issue, require, read, save, digest, contained
from algorithms.harness.agents import check_waves
from .tree import emit
from .schedule import explain
from .cells import cell
from .lines import line


def load_compiler():
    spec = importlib.util.spec_from_file_location("ac_compiler", APPS / "scripts/build-scene-catalog.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def generate(scene, network, plan, execution, points, control, folder, goal_hash, trial_limit_ms=None):
    require(
        points["geometry_feasible"]
        and points["input_hashes"]["steps"] == digest(plan)
        and points["input_hashes"]["execution"] == digest(execution)
        and points["input_hashes"]["order"] == digest(network.order)
        and points["input_hashes"]["model"] == scene.model_hash
        and points["candidate_sha256"]
        == digest({k: v for k, v in points.items() if k != "candidate_sha256"}),
        "STALE",
        "工步、点表或场景不属于本次任务",
    )
    require(
        {p["transition"] for p in points["points"]}
        == {t["id"] for s in plan["steps"] for t in s["transitions"]},
        "POINT_MISSING",
        "点表未覆盖全部物料转移",
    )
    rank = check_waves(plan["steps"], control["waves"])
    kind = network.order["kind"]
    if kind in ("assemble", "index", "push", "line_weld", "cut", "wrap", "dual_load"):
        task, root, aliases = line(network, points["bindings"])
    else:
        task, root, aliases = cell(network, points["bindings"], rank)
    sid = scene.manifest["id"]
    source, line_map, details = emit(root, sid, task, network, points["candidate_sha256"], aliases)
    # One optional, stricter limit on the first invocation. Never change the goal.
    requested = network.order["requirements"].get("first_action_ms")
    for limit in (requested, trial_limit_ms):
        require(limit is None or type(limit) is int and 1 <= limit <= 86400000,
                "DEADLINE", "执行时限超出范围")
    if requested is not None or trial_limit_ms is not None:
        limit = min(i for i in (requested, trial_limit_ms) if i is not None)
        node_id = min(details, key=lambda k: details[k]["line"])
        index = details[node_id]["line"] - 1
        lines = source.splitlines(keepends=True)
        require(lines[index].strip().startswith("invoke(") and lines[index].endswith(")\n"),
                "MAPPING", "无法定位首个动作")
        lines[index] = lines[index][:-2] + f", execution_limit_ms={limit})\n"
        source = "".join(lines)
        save(folder / "execution-bound.json", {"node":node_id, "line":index+1,
              "trialMs":trial_limit_ms,"contractMs":requested,"effectiveMs":limit})
    save(folder / "process.py", source.encode())
    flow = load_compiler().SceneParser(source, "process.py").compile()
    save(folder / "tree.json", flow)
    save(folder / "call-map.json", details)
    schedule = explain(flow["body"], details, control)
    save(
        folder / "schedule.json",
        {
            "proposal": control,
            "iterations": execution["runs"],
            "planned_parallel": plan["parallel_groups"],
            "compiled": schedule,
            "steps": line_map,
            "roles": aliases,
            "bindings": points["bindings"],
        },
    )
    return {
        "source": source,
        "hash": digest(source.encode()),
        "kind": kind,
        "body": flow["body"],
        "lineMap": line_map,
        "routeMap": {k: v["stepIds"] for k, v in details.items()},
        "bindingHash": digest(details),
        "scheduleHash": digest(schedule),
        "selection": network.roles if kind == "transfer" else None,
        "goalHash": goal_hash,
        "pointsHash": points["candidate_sha256"],
    }


def validate_transfer(ir, scene, program, goal, points):
    select = program["selection"]
    require(
        select["material"] == goal["material"]
        and select["conveyor"] + ".exit" == goal["source"]
        and select["support"] + ".center" == goal["target"],
        "BINDING",
        "交付边界与工件不一致",
    )
    require(all(k in scene.devices for k in select.values()), "BINDING", "组合角色绑定到未知设备")
    root = ir["body"]
    require(root["kind"] == "seq" and len(root["children"]) == 2, "CONTROL", "输送与抓放必须依次执行")
    a, b = root["children"]
    check = (
        lambda node, symbol, skill: node["kind"] == "invoke"
        and node["device"] == {"kind": "ref", "name": symbol}
        and node["behavior"] == skill
    )
    require(
        check(a, "belt", "transport_to_exit") and check(b, "arm", "pick_and_place"),
        "CONTROL",
        "组合程序包含未知行为或顺序错误",
    )
    mat = {"kind": "ref", "name": "material"}
    require(
        a["arguments"] == {"subject_id": {"kind": "subject_id", "args": [mat], "kwargs": {}}}
        and not a.get("payload"),
        "PAYLOAD",
        "输送主体无效",
    )

    def loc(owner, attr):
        return {"kind": "field", "base": {"kind": "ref", "name": owner}, "field": attr}

    require(
        not b["arguments"]
        and b.get("payload")
        == {
            "kind": "payload",
            "args": [{"kind": "literal", "value": "arm.pick_and_place"}],
            "kwargs": {"material": mat, "source": loc("belt", "exit"), "target": loc("receiver", "center")},
        },
        "PAYLOAD",
        "抓放载荷与所选来源、目标不匹配",
    )
    require(
        points["bindings"].get("placement_center_m")
        and ir["task"]["material_count"] == 1
        and ir["task"]["jobs"][0]["material"] == select["material"],
        "BINDING",
        "物料身份或位置不匹配",
    )


def compile_program(scene, program, points, folder):
    compiler = load_compiler()
    raw = (folder / "process.py").read_bytes()
    goal = read(folder / "task-spec.json")
    index = read(folder / "call-map.json")
    require(
        digest(index) == program["bindingHash"]
        and {k: v["stepIds"] for k, v in index.items()} == program["routeMap"]
        and {k: v["step"] for k, v in index.items()} == program["lineMap"],
        "STALE",
        "工步与源码行的关联已变化",
    )
    require(
        digest(goal) == program["goalHash"]
        and digest(raw) == program["hash"]
        and digest(raw) == digest(program["source"].encode()),
        "STALE",
        "源码或任务书已经变化",
    )
    require(
        program["pointsHash"]
        == points["candidate_sha256"]
        == digest({k: v for k, v in points.items() if k != "candidate_sha256"}),
        "STALE",
        "点表内容变化",
    )
    ir = compiler.SceneParser(raw.decode("utf-8"), "process.py").compile()
    require(
        ir["body"] == program["body"] and ir["scene_id"] == scene.manifest["id"] == goal["scene_id"],
        "CONTROL",
        "源码与控制树或场景不一致",
    )
    result = {
        "kind": program["kind"],
        "hash": program["hash"],
        "goalHash": program["goalHash"],
        "treeHash": digest(ir),
        "modelHash": scene.model_hash,
        "pointsHash": points["candidate_sha256"],
        "sources": scene.sources,
    }
    if program["kind"] == "transfer":
        validate_transfer(ir, scene, program, goal, points)
        result["selection"] = program["selection"]
    else:
        # Stage only verified platform resources. The original program never enters the build.
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            root = Path(tmp)
            sid = scene.manifest["id"]
            package = root / sid
            for path, hash_value in scene.sources.items():
                original = contained(scene.folder, path)
                require(digest(original.read_bytes()) == hash_value, "STALE", "契约或静态场景变化")
                dest = contained(package, path)
                dest.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(original, dest)
            manifest = scene.manifest
            if "stop_m" in points["bindings"]:
                require(
                    manifest["sorting_station"]["position_m"] == points["bindings"]["stop_m"],
                    "BINDING",
                    "共同停位与发布清单的工装标定不符",
                )
            model = contained(package, manifest["model"])
            model.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(contained(scene.folder, manifest["model"]), model)
            save(contained(package, manifest["goal"]), goal)
            save(contained(package, manifest["process"]), raw)
            compiler.build(root, sid, root, workcell=sid.startswith("W"))
            path = package / ".generated" / "scene.bundle.json"
            bundle = read(path)
            require(
                bundle["process"]["body"] == ir["body"]
                and bundle["source_hashes"]["process.py"] == program["hash"]
                and bundle["source_hashes"]["task-spec.json"] == program["goalHash"],
                "STALE",
                "重编译结果与生成源码不一致",
            )
            body = path.read_bytes()
            result["bundleHash"] = digest(body)
            save(folder / "scene.bundle.json", body)
    from algorithms.verification.st import project

    if program["kind"] == "transfer":
        devices = [{**d, "instance_id": key} for key, d in scene.devices.items()]
        bundle = {
            "id": scene.sid,
            "devices": devices,
            "process": ir,
            "source_hashes": {"process.py": program["hash"]},
            "model_sha256": scene.model_hash,
        }
        r = program["selection"]
        aliases = {
            "arm": r["robot"],
            "belt": r["conveyor"],
            "material": r["material"],
            "receiver": r["support"],
        }
    else:
        aliases = {}
    view = project(bundle, aliases, folder)
    result["stHash"] = view["stHash"]
    save(folder / "compiled.json", result)
    return result
