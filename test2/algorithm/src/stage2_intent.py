"""Ask the point-planning model for references and shared constraints, never coordinates."""
import json
import os

from stage1 import send_request, validate


SYSTEM = """你负责 S01 双臂分拣的第二阶段。给定已选定的设备路线和订单，沿路推导工艺点。
先查询供盘位置和输送入口，再区分通过的物理接缝与需要停靠的位置；两类分支共同取件时只用一个托盘停位。
输出以下 JSON 结构（示例中的值是字段说明，换为输入中的真实 ID）：
{"inbound":{"route":"满盘路线 ID","origin":"供料设备具名位置","entry":"首段带入口","pass":["上游出口","相接的下游入口"],"stop_on":"停盘设备 ID","mode":"search"},
"branches":[{"route":"分支路线 ID","category":"类别","robot":"此路线的机械臂 ID","place":"接收带入口","deliver":"订单出口"}],
"empty":{"route":"空盘路线 ID","deliver":"空盘出口"}}
branches 覆盖所有类别。mode 为 search 表示调用可达性求点；若给定可复用候选且与用途一致可用 reuse。
返回 JSON 正文，不提供猜测坐标、控制程序或行为名。"""


def infer(scene, task, route, allow_reference):
    endpoint = os.getenv("VLM_ENDPOINT")
    if not endpoint:
        base = os.environ["VLM_BASE_URL"].rstrip("/")
        endpoint = base + "/chat/completions"
    observation = {
        "task": task["requirements"], "route": route,
        "instances": {key: {"type": item["device_type"], "locations": item["locations"]}
                      for key, item in scene["instances"].items()},
        "connections": scene["connections"], "environment": scene["environment"],
        "groups": scene["drive_groups"], "available_stop_reference": allow_reference,
    }
    payload = {"model": os.environ["VLM_MODEL"], "stream": True, "messages": [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": json.dumps(observation, ensure_ascii=False)}]}
    return send_request(endpoint, payload, int(os.getenv("VLM_TIMEOUT_SECONDS", "300")))


def check_intent(intent, scene, task, route, allow_reference=False):
    """The LLM must preserve route identities, batch constraints and physical port ownership."""
    validate(route, scene)
    routes = {r["id"]: r for r in route["routes"]}
    req = task["requirements"]
    inbound, empty, branches = intent["inbound"], intent["empty"], intent["branches"]
    supply = next(e for e in scene["environment"] if e["kind"] == "finite_loaded_carrier_supply")
    source, first, stop = routes[inbound["route"]]["devices"]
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
    targets = req["delivery_targets"]
    if sorted(b["category"] for b in branches) != sorted(targets):
        raise ValueError("Branches must cover each ordered category once")
    for b in branches:
        r = routes[b["route"]]
        outfeed = targets[b["category"]].split(".")[0]
        if (r["devices"] != [b["robot"], outfeed] or b["deliver"] != targets[b["category"]]
                or b["place"] != outfeed + ".entry" or inbound["route"] not in r["after"]
                or scene["instances"][b["robot"]]["device_type"] != "robot_arm"):
            raise ValueError(f"Branch conflicts with route or delivery requirement: {b}")
    exit_route = routes[empty["route"]]
    used_routes = [inbound["route"], empty["route"], *(b["route"] for b in branches)]
    if (sorted(used_routes) != sorted(routes) or req["sorting_stops_per_pallet"] != 1
            or empty["deliver"] != req["empty_pallet_target"] or exit_route["devices"] != [stop]
            or not all(b["route"] in exit_route["after"] for b in branches)):
        raise ValueError("Route coverage, common stop or empty-carrier exit is inconsistent")
