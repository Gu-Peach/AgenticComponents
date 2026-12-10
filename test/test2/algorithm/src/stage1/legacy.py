"""复现旧实验的请求。新实验使用 planner.make_request。"""
import base64
import json


SYSTEM = """你负责工艺路径规划的第一阶段：确定物料或托盘沿途经过哪些设备。
结合订单、两张带实例 ID 的初态图、设备能力、供料和收料端点、物理连接及联动组，从交付去向反推设备路径。
connections 的 a/b 表示物理连接的两端，流向结合出入口判断。连续输送段按经过的顺序列出所有设备。
共同来料部分只写一次；各物料分支引用它。相同路线按盘复用。保留订单的分流、交付、停靠和空盘退出要求。
用一个 JSON 对象返回 routes 数组，可附 unresolved 字符串数组说明缺少的路线信息。
每条路径段的字段为 id、subject、devices、after，可选 destination。subject 写明载荷及适用范围。
devices 是载荷在本段依次经过或由其承接的设备实例 ID 数组。工件、托盘作为载荷。
after 是前序段 ID 数组，表达路径分支或汇合。destination 仅用于复述订单指定的交付去向；中间段列出沿途设备即可。
停靠次数是订单约束。点位的需要与否、已有点的选用和新点搜索均由第二阶段负责。第一阶段仅输出设备路径。"""


def read_json(path):
    """按 UTF-8 读取数据集中的订单或场景描述。"""
    return json.loads(path.read_text(encoding="utf-8"))


def strings_in(value):
    """递归枚举订单或场景记录中的字符串值，用于查找显式引用的设备或端点。"""
    if isinstance(value, str):
        yield value
    elif isinstance(value, (list, dict)):
        for item in (value.values() if isinstance(value, dict) else value):
            yield from strings_in(item)


TASK_FILES = {"deterministic": "tasks.json", "vague": "tasks.vague.json"}


def observed_scene(scene, variant):
    """确定性输入保留原场景约束。模糊输入保留物理连接和基础供收口，并屏蔽预设分工与整段工艺路线。"""
    if variant == "deterministic":
        return scene
    if variant != "vague":
        raise ValueError(f"Unknown order variant: {variant}")
    physical = {"finite_material_supply", "finite_loaded_carrier_supply", "material_takeaway",
                "empty_carrier_takeaway", "loaded_carrier_takeaway", "external_pallet_exchange",
                "stationary_loaded_bin"}
    return {**scene,
            "instances": {k: {f: v for f, v in row.items() if f != "access"}
                          for k, row in scene["instances"].items()},
            "slots": [{k: v for k, v in slot.items() if k not in ("source_device", "source_devices")}
                      for slot in scene["slots"]],
            "drive_groups": {k: {**g, "members": sorted(g["members"])} for k, g in scene["drive_groups"].items()},
            "environment": [row for row in scene["environment"] if row["kind"] in physical]}


def make_request(dataset, task_id, model, *, stream=True, variant="deterministic"):
    """匹配订单与场景，按俯视、斜视顺序附上实际 PNG 字节，返回所用观测和多模态请求。"""
    scene = read_json(dataset / "scene.json")
    scene = observed_scene(scene, variant)
    tasks = [row for row in read_json(dataset / TASK_FILES[variant]) if row["task_id"] == task_id]
    if len(tasks) != 1 or tasks[0]["scene_id"] != scene["scene_id"]:
        raise ValueError("Expected one matching task for this scene")
    views = scene["views"]
    if [v["view"] for v in views] != ["top", "oblique"]:
        raise ValueError("Expected the top and oblique observations in order")
    # 第一阶段发送静态连接与订单约束，完整点位目录在第二阶段查询。
    route_scene = {k: scene[k] for k in ("scene_id", "model_sha256", "description", "slots",
                                         "initial", "environment", "connections", "drive_groups", "views")
                   if k in scene}
    route_scene["instances"] = {
        name: {k: instance[k] for k in ("instance_id", "device_type", "node_name", "binding_name",
                                        "asset_kind", "skill_ref", "access", "display_name") if k in instance}
        for name, instance in scene["instances"].items()
    }
    route_scene["skills"] = {
        key: {"device_type": skill["device_type"],
              "capabilities": skill.get("capabilities",
                                        [item["name"] for item in skill.get("behaviors", {}).values()])}
        for key, skill in scene.get("skills", {}).items()
    }
    content = [{"type": "text", "text": json.dumps(
        {"scene": route_scene, "task": tasks[0]}, ensure_ascii=False)}]
    for view in views:
        png = (dataset / view["image"]).read_bytes()
        if not png.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError(f"Invalid PNG for {view['view']}")
        content.append({"type": "text", "text": view["view"]})
        content.append({"type": "image_url", "image_url": {
            "url": "data:image/png;base64," + base64.b64encode(png).decode("ascii")}})
    system = SYSTEM if scene["scene_id"] == "S01" else """你负责数字孪生工艺规划第一阶段。根据两张初态图、设备能力、连接、初态和订单，从终态反推各载荷经过的设备。
输出纯 JSON 对象 {"routes":[{"id":"唯一ID","subject":"载荷、适用批次和限制","devices":["设备实例ID"],"after":["实际依赖的段ID"],"destination":"订单指定的终点"}],"unresolved":[]}。destination 可省略。
只用 asset_kind=device 且类型不是 workpiece 的实例，托盘、零件、工具载荷和槽位不能充当设备。沿途经过的同组带段逐台列出，按支路、交接、汇合拆分；先后关系针对同批载荷，相邻订单允许流水并行。各支路归属和最终交付应与订单一致。
盘、原料、组件、废料分别追踪。保留工件返回原槽、存后取、加工姿态、层序、回收、分支、并行或停稳等本单约束。按任务实际需要规划，禁止添加本单没有的分拣或空盘回收。
逐条检查：来源设备、承接带段、实际抓放者、临时支承和终端设备都进入 devices；新载荷产生、不同去向和最后交付单独成段。满盘必须在全部装载后送出，层序或加工先后用 after 表达。destination 仅复述订单指定的终端，中间段可省略。相同工件工序可按批复用。
不能确定时在 unresolved 中写明。不要输出行为、坐标或程序。"""
    return scene, {"model": model, "stream": stream, "messages": [
        {"role": "system", "content": system}, {"role": "user", "content": content}]}
