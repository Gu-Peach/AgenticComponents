"""为 S01 双臂分拣生成点位需求请求，并校验来料接缝、共享停位、类别分支和空盘出口与上游路线一致。"""
import json
import os

from model_client import send_request
from stage1.planner import validate


SYSTEM = """你负责 S01 双臂分拣的第二阶段。给定已选定的设备路线和订单，沿路推导工艺点。
先查询供盘位置和输送入口，再区分通过的物理接缝与需要停靠的位置；两类分支共同取件时只用一个托盘停位。
输出以下 JSON 结构（示例中的值是字段说明，换为输入中的真实 ID）：
{"inbound":{"route":"满盘路线 ID","origin":"供料设备具名位置","entry":"首段带入口","pass":["上游出口","相接的下游入口"],"stop_on":"停盘设备 ID","mode":"search"},
"branches":[{"route":"分支路线 ID","category":"类别","robot":"此路线的机械臂 ID","place":"接收带入口","deliver":"订单出口"}],
"empty":{"route":"空盘路线 ID","deliver":"空盘出口"}}
branches 覆盖所有类别。mode 为 search 表示调用可达性求点；若给定可复用候选且与用途一致可用 reuse。
返回 JSON 正文，不提供猜测坐标、控制程序或行为名。"""


def intent_request(scene, task, route, allow_reference, model):
    """将当前订单、已选路线、具名位置和连接交给模型，由模型选择要引用或搜索的工艺点。"""
    observation = {
        "task": task, "route": route,
        "instances": {key: {"type": item["device_type"], "locations": item["locations"],
                            **({"display_name": item["display_name"]} if "display_name" in item else {})}
                      for key, item in scene["instances"].items()},
        "connections": scene["connections"], "environment": scene["environment"],
        "groups": scene["drive_groups"], "available_stop_reference": allow_reference,
    }
    return {"model": model, "stream": True, "messages": [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": json.dumps(observation, ensure_ascii=False)}]}


def infer(scene, task, route, allow_reference):
    """使用已配置的模型端点提交这一次点位需求请求。"""
    endpoint = os.getenv("VLM_ENDPOINT") or os.environ["VLM_BASE_URL"].rstrip("/") + "/chat/completions"
    payload = intent_request(scene, task, route, allow_reference, os.environ["VLM_MODEL"])
    return send_request(endpoint, payload, int(os.getenv("VLM_TIMEOUT_SECONDS", "300")))


def check_intent(intent, scene, task, route, allow_reference=False):
    """核对来料段的三台设备、实际输送接缝、两类件的不同交付端和空盘退出依赖，并约束参考停位的使用。"""
    validate(route, scene)
    routes = {r["id"]: r for r in route["routes"]}
    req = task["requirements"]
    inbound, empty, branches = intent["inbound"], intent["empty"], intent["branches"]
    supply = next(e for e in scene["environment"] if e["kind"] == "finite_loaded_carrier_supply")
    path = routes[inbound["route"]]["devices"]
    if len(path) != 3:
        raise ValueError(f"Shared-stop adapter expects supply + two conveyors in one inbound segment; got {path}")
    source, first, stop = path
    if (source != supply["source_device"] or inbound["entry"] != supply["target"]
            or inbound["origin"] not in scene["instances"][source]["locations"]
            or inbound["stop_on"] != stop or inbound["mode"] not in ("search", "reuse")
            or (inbound["mode"] == "reuse" and not allow_reference)):
        raise ValueError("Supply, entry or shared-stop request conflicts with scene or route")
    edge = [first + ".exit", stop + ".entry"]
    if inbound["pass"] != edge or not any(
        any(edge[0] in link[a]["locations"] and edge[1] in link[b]["locations"]
            for a, b in (("a","b"),("b","a"))) for link in scene["connections"]
    ):
        raise ValueError("No physical conveyor junction for this pass-through request")
    targets = req.get("delivery_targets", {})
    if sorted(b["category"] for b in branches) != sorted(req["items_per_pallet"]):
        raise ValueError("Branches must cover each ordered category once")
    if len({b["deliver"] for b in branches}) != len(branches):
        raise ValueError("Sorting requires distinct delivery destinations")
    used_routes = [inbound["route"], empty["route"]]
    for b in branches:
        r = routes[b["route"]]
        outfeed = b["deliver"].split(".")[0]
        used_routes.append(b["route"])
        if "delivery_route" in b:
            delivery = routes[b["delivery_route"]]
            if (delivery["devices"] != [outfeed] or b["route"] not in delivery["after"]
                    or delivery.get("destination", b["deliver"]) != b["deliver"]):
                raise ValueError(f"Independent delivery segment conflicts with pick/place: {b}")
            used_routes.append(b["delivery_route"])
        if (r["devices"] not in ([b["robot"], outfeed], [stop, b["robot"], outfeed])
                or r.get("destination", b["deliver"]) != b["deliver"]
                or b["deliver"] != targets.get(b["category"], b["deliver"])
                or b["deliver"] not in scene["instances"][outfeed]["locations"]
                or scene["instances"][outfeed]["device_type"] != "conveyor"
                or b["place"] != outfeed + ".entry" or inbound["route"] not in r["after"]
                or scene["instances"][b["robot"]]["device_type"] != "robot_arm"):
            raise ValueError(f"Branch conflicts with route or delivery requirement: {b}")
    exit_route = routes[empty["route"]]
    if (sorted(used_routes) != sorted(routes) or req["sorting_stops_per_pallet"] != 1
            or empty["deliver"] != req.get("empty_pallet_target", stop + ".exit") or exit_route["devices"] != [stop]
            or not all(b["route"] in exit_route["after"] for b in branches)):
        raise ValueError("Route coverage, common stop or empty-carrier exit is inconsistent")


def instruction_request(scene, instruction, route, model):
    """新版交接接收同一订单原文和路线投影。把批量及指定出口的原句一并交给本地核对。"""
    payload = intent_request(scene, instruction, route, False, model)
    payload["messages"][0]["content"] = SYSTEM + """
分支的 route 指向抓放段，若后续另有独立出料段，另给 delivery_route 指向该原段。保留输入中的段 ID。
另给 order_constraints，内含 pallet_count、sorting_stops_per_pallet、deliveries_per_item 三个整数，
以及对应原句的 evidence 对象（同名键映射到逐字引文）。用 delivery_targets 对象列出订单点名的类别出口，
订单点名空盘出口时给 empty_pallet_target。未说明的约束请留空。"""
    return payload


def instruction_task(scene, task, intent):
    """将有原文依据的本单数量、指定终点及实际载荷转换成现有共享停位求解器的参数。"""
    from collections import Counter
    from stage1.planner import project_scene
    instruction = task["instruction"]
    chosen = intent["order_constraints"]
    carrier, = project_scene(scene)["carriers"].values()
    counts = Counter(item["category"] for item in carrier["bindings"])
    if not counts or carrier["load_state"] != "loaded":
        raise ValueError("Shared-stop solving requires an observed loaded carrier")
    required = {"items_per_pallet": dict(counts)}
    digits = "零一二三四五六七八九十"
    for field in ("pallet_count","sorting_stops_per_pallet","deliveries_per_item"):
        value = chosen.get(field)
        quote = chosen.get("evidence", {}).get(field)
        if type(value) != int or value <= 0 or not isinstance(quote,str) or not quote or quote not in instruction:
            raise ValueError(f"Missing order evidence for {field}")
        numerals = [str(value)] + ([digits[value]] if value < len(digits) else [])
        if value == 1:
            numerals += ["每盘只停", "每盘只在", "每件只", "一"]
        if not any(number in quote for number in numerals):
            raise ValueError(f"Order quantity lacks a matching quotation for {field}")
        required[field] = value
    targets = chosen.get("delivery_targets", {})
    if not isinstance(targets,dict) or any(k not in counts or v not in instruction for k,v in targets.items()):
        raise ValueError("Invalid quoted delivery target")
    required["delivery_targets"] = targets
    empty = chosen.get("empty_pallet_target")
    if empty:
        if empty not in instruction:
            raise ValueError("Missing order evidence for empty pallet target")
        required["empty_pallet_target"] = empty
    return {**task, "requirements":required}
