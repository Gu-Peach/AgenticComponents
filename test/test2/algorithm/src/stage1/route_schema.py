"""校验路线与同批依赖，供两阶段共用。"""
from graphlib import TopologicalSorter


def index_records(records, name):
    """按 id 建立索引，拒绝空白或重复标识，供后续解析前序段引用。"""
    if not isinstance(records, list):
        raise ValueError(f"{name} must be a list")
    index = {}
    for row in records:
        key = row["id"]
        if not isinstance(key, str) or not key.strip() or key in index:
            raise ValueError(f"Invalid or duplicate {name} ID: {key}")
        index[key] = row
    return index


def validate(plan, scene, *, fixtures=True):
    """检查路线段的字段、设备身份及 after 引用，对依赖图验环。这里检验的是工艺结构。"""
    routes = index_records(plan["routes"], "route")
    unresolved = plan.get("unresolved", [])
    if not isinstance(unresolved, list) or not all(isinstance(x, str) for x in unresolved):
        raise ValueError("unresolved must be a list of strings")
    if not routes and not unresolved:
        raise ValueError("Empty route plan with no explanation")
    if set(plan) - {"routes", "unresolved"}:
        raise ValueError("Expected only routes and optional unresolved")
    devices = {key for key, item in scene["instances"].items()
               if item["asset_kind"] == "device" or (fixtures and item["asset_kind"] == "fixture")}
    graph = TopologicalSorter()
    for key, route in routes.items():
        extra = set(route) - {"id", "subject", "devices", "after", "destination"}
        if extra:
            raise ValueError(f"Unexpected route fields at {key}: {sorted(extra)}")
        path = route["devices"]
        if not isinstance(path, list) or not path:
            raise ValueError(f"Missing ordered device path at {key}")
        for device in path:
            if not isinstance(device, str) or device not in devices:
                raise ValueError(f"Unknown route device at {key}: {device!r}")
        if not isinstance(route["subject"], str) or not route["subject"].strip():
            raise ValueError(f"Missing subject at {key}")
        if route.get("destination") is not None and not isinstance(route["destination"], str):
            raise ValueError(f"Expected destination description at {key}")
        parents = route["after"]
        if not isinstance(parents, list) or any(p not in routes for p in parents):
            raise ValueError(f"Unknown dependency at {key}")
        graph.add(key, *parents)
    graph.prepare()  # 确认前序 ID 均存在后，再检查依赖图是否有环。


def validate_device_route(plan, scene, *, fixtures=True):
    """在路线结构校验基础上检查设备列表是否混入工件，并要求至少有一段路线可供求点。"""
    validate(plan, scene, fixtures=fixtures)
    for row in plan["routes"]:
        for device in row["devices"]:
            entity = scene["instances"][device]
            if entity["device_type"] == "workpiece" and not (fixtures and entity["asset_kind"] == "fixture"):
                raise ValueError(f"Workpiece used as route device: {device}")
    if not plan["routes"]:
        raise ValueError(f"No route proposed: {plan.get('unresolved', [])}")
