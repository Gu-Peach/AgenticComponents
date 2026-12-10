"""为 S02–S18 构建工艺点目录，按模型选定的引用展开数值点，并保留每个路线段的用途、坐标系和未解约束。"""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path

from stage1.prepare_scene import read_json
from stage2.rules.frames.registered_location import register_locations
from stage2.rules.frames.local_interface import register_interfaces
from stage2.rules.frames.material_frame import register_material_frames
from stage2.rules.transfer.carrier_slots import register_carrier_slots
from stage2.rules.transfer.oriented_handoff import register_handoff
from stage2.rules.process.indexed_fixture import register_indexed_fixture
from stage2.rules.process.cutting_contour import cutting_contours
from stage2.rules.motion.warehouse_axes import warehouse_targets
from artifact_io import fingerprint
from dataset_versions import historical_dataset, result_dataset
from entity_labels import dataset_labels
from stage1.legacy import observed_scene
from stage1.route_schema import validate
from project_paths import DATASET, SOURCE, RESULTS


SYSTEM = """根据订单和已选路线推导每段的工艺点需求。你可以选择已有具名点、抓取/加工接口、槽位组，以及目录里的几何派生点。返回纯 JSON：
{"segments":[{"route":"原路线ID","uses":[{"purpose":"载荷、使用者、用途及约束","refs":["目录中的精确键"]}],"unresolved":["仍缺的位姿、路线冲突或几何约束"]}]}。
每个原路线 ID 恰好一段。按生产顺序为每段选择实际需要的来源、途中交接、支承、停靠和目的点。有料盘要选择本工段对应类别的全部槽位组，group@点表示按该停位把该组变换到世界系，静止料箱用 @initial；没有已知托盘位姿时用局部组。交接点要考虑双方，使用工件接口、机床、工具和分度位时引用适用的目录键。相同模板用于多个订单件。覆盖订单明确列出的工位和终点。
只返回目录中存在的键；目标用途、支承或姿态不相容时写入 unresolved。无已标定点的纯输送可以只说明缺口，不得用设备原点代替抓取点。自由运动、避障或协同可达性仍需求解时说明。不要输出坐标、代码或新的设备路线。"""


def geometry_catalog(scene, source, labels=None):
    """核对 GLB 与编译包来源哈希，按实例和适用工艺调用几何规则，返回点目录、点组和编译包。"""
    if "id_namespace" in scene:
        # 几何规则查发布模型的真实拥有者，输出时将每个点及其锚点投影回同一观测。
        labels = labels or dataset_labels(DATASET.parent / scene["scene_id"], scene)
        scene = labels.reversed().scene(scene)
    manifest = read_json(source / "scene.json")
    bundle = read_json(source / ".generated/scene.bundle.json")
    model_hash = hashlib.sha256((source / manifest["model"]).read_bytes()).hexdigest()
    if not (scene["scene_id"] == manifest["id"] == bundle["id"] and
            model_hash == scene["model_sha256"] == manifest["model_sha256"] == bundle["model_sha256"]):
        raise ValueError("Source scene or model differs from dataset")
    for path, h in bundle["source_hashes"].items():
        if hashlib.sha256((source / path).read_bytes()).hexdigest() != h:
            raise ValueError(f"Stale compiled geometry: {path}")
    devices = {d["instance_id"]: d for d in bundle["devices"] if d["instance_id"] in scene["instances"]}
    points, groups = {}, defaultdict(list)
    for name, d in devices.items():
        contract = d["contract"]
        types = contract["type_specific_contract"]
        register_locations(name, d, points)
        register_interfaces(name, contract, points)
        register_material_frames(name, types, points)
        register_indexed_fixture(name, d, types, points)
    register_carrier_slots(scene, devices, points, groups)
    register_handoff(devices, points)
    for env in manifest["environment"]:
        if env["kind"] == "sheet_cutting":
            cutting_contours(env, source, manifest, devices, points, groups)
    if labels:
        points = {labels.ref(key): labels.record_refs(row) for key, row in points.items()}
        groups = {labels.ref(key): [labels.ref(ref) for ref in members] for key, members in groups.items()}
    return points, dict(groups), bundle


def make_experiment(dataset, source, task, folder, variant="deterministic"):
    """将订单、上游路线和候选点名称整理为模型输入，用输入指纹约束离线复算。"""
    scene = read_json(dataset / "scene.json")
    if variant is not None:
        scene = observed_scene(scene, variant)
    plan = read_json(folder / "stage1" / f'{scene["scene_id"]}-route.json')
    if task["scene_id"] != scene["scene_id"]:
        raise ValueError("Order belongs to another observation")
    validate(plan, scene)
    points, groups, bundle = geometry_catalog(scene, source, dataset_labels(dataset, scene))
    # 模型选择点名、点组与用途，实际坐标由下游几何规则解析。
    menu = {k: {f: row[f] for f in ("frame", "reference", "support_device", "anchor") if f in row}
            for k, row in points.items() if row["method"] != "carrier_at_stop"}
    observation = {"task": task if variant is not None else task["instruction"], "route": plan, "point_catalog": menu,
                   "groups": {k: len(v) for k, v in groups.items()}}
    named = {key: {"device_type": row["device_type"], "display_name": row["display_name"]}
             for key, row in scene["instances"].items() if "display_name" in row}
    if named:
        observation["named_entities"] = named
    signature = fingerprint([task, plan, scene, bundle["source_hashes"]])
    return scene, plan, points, groups, bundle, observation, signature


def resolve(plan, points, groups, intent):
    """要求每个路线段恰有一组点位需求。将组引用展开为有序点 ID，同一个点在总表中只存一次。"""
    segments = intent["segments"]
    if sorted(s["route"] for s in segments) != sorted(r["id"] for r in plan["routes"]):
        raise ValueError("Expected one point request per route ID")
    selected, bindings = {}, []
    for seg in segments:
        issues = seg["unresolved"]
        if not isinstance(issues, list) or not all(isinstance(i, str) for i in issues):
            raise ValueError("unresolved must be a list of explanations")
        uses = []
        for use in seg["uses"]:
            refs = use["refs"]
            if not isinstance(refs, list) or not refs or not isinstance(use["purpose"], str) or not use["purpose"].strip():
                raise ValueError("A point use requires a purpose and references")
            ids = []
            for key in refs:
                for ref in groups.get(key, [key]):
                    if ref not in points:
                        raise ValueError(f"Unknown point or group: {key}")
                    ids.append(ref)
                    selected[ref] = {"id": ref, **points[ref]}
            uses.append({"purpose": use["purpose"], "point_ids": ids})
        if not uses and not issues:
            raise ValueError("Empty route needs an explanation")
        bindings.append({"route": seg["route"], "uses": uses, "unresolved": issues})
    return list(selected.values()), bindings


def plan_points(dataset, source, task, folder, model, ask, save, recorded=None, *, variant="deterministic"):
    """在线获取或离线读取点位需求，解析所选点。仓储配置还会为已选接驳点计算轨道和升降轴目标。"""
    scene, plan, points, groups, bundle, observation, signature = make_experiment(dataset, source, task, folder, variant)
    if recorded is None:
        payload = {"model": model, "stream": True, "messages": [{"role": "system", "content": SYSTEM},
                   {"role": "user", "content": json.dumps(observation, ensure_ascii=False)}]}
        intent, attempts = ask(payload, lambda obj: resolve(plan, points, groups, obj))
        record = {"model": model, "attempts": attempts, "input_sha256": signature, "intent": intent}
        if "id_namespace" in scene:
            record.update({k: scene[k] for k in ("scene_id", "model_sha256", "id_namespace")})
    else:
        record = read_json(recorded)
        if record["input_sha256"] != signature:
            raise ValueError("Recorded intent does not match the scene, order, route and geometry")
    selected, bindings = resolve(plan, points, groups, record["intent"])
    result = {"scene_id": scene["scene_id"], "task_id": task["task_id"], "input_sha256": signature,
              "model_sha256": bundle["model_sha256"], "source_hashes": bundle["source_hashes"], "unit": "m",
              "scope": "Route-specific nominal geometry. Local points require the owner's operation-time pose.",
              "points": selected, "segments": bindings, "stage1_unresolved": plan.get("unresolved", [])}
    if "id_namespace" in scene:
        result["id_namespace"] = scene["id_namespace"]
    targets = warehouse_targets(scene, bundle, plan, bindings, points, dataset_labels(dataset, scene))
    if targets:
        result["axis_targets"] = targets
    save(folder / "stage2" / "intent.json", record)
    save(folder / "stage2" / "result.json", result)


def main(argv=None):
    """从已有运行目录加载 intent.json，复算当前场景的几何点表。"""
    from artifact_io import save
    parser = argparse.ArgumentParser(description="Repeat geometry resolution from a saved model intent.")
    parser.add_argument("scene", choices=[f"S{i:02}" for i in range(2,19)])
    parser.add_argument("--results", type=Path, default=RESULTS)
    args = parser.parse_args(argv)
    folder = args.results / args.scene
    stage = folder / "stage2"
    # 保存的需求本身即可复算，即使上次尚未来得及写出点表。
    record = read_json(stage / "intent.json")
    ds = result_dataset(stage, record) if "id_namespace" in record else historical_dataset(args.scene)
    task, = read_json(ds / "tasks.json")
    plan_points(ds, SOURCE.parent / args.scene, task, folder, None, None, save, folder / "stage2/intent.json")


if __name__ == "__main__":
    main()
