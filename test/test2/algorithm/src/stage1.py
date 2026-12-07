"""Package two labeled views and their node/type mapping for a multimodal planner."""
import argparse
import base64
import hashlib
from graphlib import TopologicalSorter
import json
import os
from pathlib import Path
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from dotenv import load_dotenv
from project_paths import ALGORITHM, DATASET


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
    return json.loads(path.read_text(encoding="utf-8"))


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def strings_in(value):
    """Yield string values (including endpoint names) from nested order or scene records."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, (list, dict)):
        for item in (value.values() if isinstance(value, dict) else value):
            yield from strings_in(item)


def make_request(dataset, task_id, model, *, stream=True):
    scene = read_json(dataset / "scene.json")
    tasks = [row for row in read_json(dataset / "tasks.json") if row["task_id"] == task_id]
    if len(tasks) != 1 or tasks[0]["scene_id"] != scene["scene_id"]:
        raise ValueError("Expected one matching task for this scene")
    views = scene["views"]
    if [v["view"] for v in views] != ["top", "oblique"]:
        raise ValueError("Expected the top and oblique observations in order")
    # Use the static topology and order destinations here. Point catalogs belong to stage two.
    route_scene = {k: scene[k] for k in ("scene_id", "model_sha256", "description", "slots",
                                         "initial", "environment", "connections", "drive_groups", "views")
                   if k in scene}
    route_scene["instances"] = {
        name: {k: instance[k] for k in ("instance_id", "device_type", "node_name", "binding_name",
                                        "asset_kind", "skill_ref", "access") if k in instance}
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


def index_records(records, name):
    if not isinstance(records, list):
        raise ValueError(f"{name} must be a list")
    index = {}
    for row in records:
        key = row["id"]
        if not isinstance(key, str) or not key.strip() or key in index:
            raise ValueError(f"Invalid or duplicate {name} ID: {key}")
        index[key] = row
    return index


def validate(plan, scene):
    routes = index_records(plan["routes"], "route")
    unresolved = plan.get("unresolved", [])
    if not isinstance(unresolved, list) or not all(isinstance(x, str) for x in unresolved):
        raise ValueError("unresolved must be a list of strings")
    if not routes and not unresolved:
        raise ValueError("Empty route plan with no explanation")
    if set(plan) - {"routes", "unresolved"}:
        raise ValueError("Expected only routes and optional unresolved")
    devices = {key for key, item in scene["instances"].items()
               if item["asset_kind"] == "device"}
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
    graph.prepare()  # Detect cycles after checking that every predecessor exists.


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_stream(reply):
    """Assemble the OpenAI chat content deltas; reasoning and usage chunks carry no plan text."""
    parts = []
    finished = False
    started = last_notice = time.monotonic()
    for line in reply:
        now = time.monotonic()
        if now - last_notice >= 30:
            print(f"响应流仍在接收，已用时 {int(now - started)} 秒…", file=sys.stderr, flush=True)
            last_notice = now
        if not line.startswith(b"data:"):
            continue
        data = line[5:].strip()
        if data == b"[DONE]":
            finished = True
            break
        if not data:
            continue
        chunk = json.loads(data)
        if chunk.get("error"):
            code = chunk["error"].get("code", "unknown")
            if code in ("DataInspectionFailed", "data_inspection_failed"):
                raise ValueError(f"服务端内容审核拦截（{code}）")
            raise ValueError(f"VLM stream error: {code}")
        for choice in chunk.get("choices", []):
            if choice.get("index", 0) != 0:
                continue
            reason = choice.get("finish_reason")
            if reason and reason != "stop":
                raise ValueError(f"Incomplete VLM reply (finish_reason={reason})")
            if reason == "stop":
                finished = True
            content = choice.get("delta", {}).get("content")
            if content:
                parts.append(content)
    if not finished or not parts:
        raise ValueError("VLM stream ended without a complete plan")
    return "".join(parts)


def send_request(endpoint, payload, timeout=300):
    address = urlsplit(endpoint)
    if address.scheme not in ("http", "https") or not address.hostname:
        raise ValueError("Expected an HTTP(S) chat completions URL")
    headers = {"Content-Type": "application/json"}
    token = os.environ.get("VLM_API_KEY")
    if token:
        if address.scheme != "https" and address.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError("Use HTTPS to send a key to a remote endpoint")
        headers["Authorization"] = "Bearer " + token
    req = Request(endpoint, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"), headers=headers)
    print(f"正在请求 {payload['model']}，单次等待上限 {timeout} 秒…", file=sys.stderr, flush=True)
    phase = "等待服务响应头"
    try:
        with build_opener(NoRedirect()).open(req, timeout=timeout) as reply:
            phase = "读取模型响应"
            request_id = reply.headers.get("x-request-id") or reply.headers.get("x-dashscope-request-id")
            trace = f" (request_id={request_id})" if request_id else ""
            print(f"已收到响应头{trace}，正在接收模型输出…", file=sys.stderr, flush=True)
            if reply.headers.get_content_type() == "text/event-stream":
                text = read_stream(reply)
            else:
                text = json.load(reply)["choices"][0]["message"]["content"]
    except (TimeoutError, URLError) as exc:
        if not isinstance(getattr(exc, "reason", exc), TimeoutError):
            raise
        raise TimeoutError(f"{phase}时连续 {timeout} 秒无响应。可通过 --timeout 调整等待时间。") from exc
    return json.loads(text)


def main():
    load_dotenv(ALGORITHM/".env", override=False, encoding="utf-8-sig")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--task", default="S01-sort-001")
    parser.add_argument("--model", default=os.getenv("VLM_MODEL"), help="Override VLM_MODEL")
    parser.add_argument("--send", action="store_true", help="Send the request using the configured endpoint")
    parser.add_argument("--endpoint", help="Send to this full chat completions URL instead")
    parser.add_argument("--timeout", type=int, default=os.getenv("VLM_TIMEOUT_SECONDS", "300"),
                        help="Socket wait in seconds (default: VLM_TIMEOUT_SECONDS or 300)")
    parser.add_argument("--no-stream", action="store_true", help="Use a single JSON response")
    parser.add_argument("--request-out", type=Path, help="Save the actual multimodal JSON request")
    parser.add_argument("--plan-out", type=Path, help="Write the validated model response")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout / VLM_TIMEOUT_SECONDS must be positive")
    sending = args.send or bool(args.endpoint)
    if (sending or args.request_out) and not args.model:
        parser.error("Set VLM_MODEL in test/test2/algorithm/.env or use --model")
    if args.plan_out and not sending:
        parser.error("--plan-out requires --send or --endpoint")
    if sending:
        endpoint = args.endpoint or os.getenv("VLM_ENDPOINT")
        if not endpoint:
            base_url = os.getenv("VLM_BASE_URL", "").strip().rstrip("/")
            if not base_url:
                parser.error("Set VLM_BASE_URL in test/test2/algorithm/.env or use --endpoint")
            endpoint = base_url + "/chat/completions"
        if (urlsplit(endpoint).hostname or "").endswith(".aliyuncs.com") and not os.getenv("VLM_API_KEY"):
            parser.error("Fill in the Alibaba Cloud Model Studio API key as VLM_API_KEY in test/test2/algorithm/.env")
    scene, request = make_request(args.dataset, args.task, args.model, stream=not args.no_stream)
    if args.request_out:
        args.request_out.write_text(json.dumps(request, ensure_ascii=False), encoding="utf-8")
    if sending:
        try:
            plan = send_request(endpoint, request, args.timeout)
        except HTTPError as exc:
            parser.exit(1, f"VLM 请求失败：HTTP {exc.code} {exc.reason}\n")
        except (TimeoutError, URLError, ValueError) as exc:
            parser.exit(1, f"VLM 请求失败：{exc}\n")
        try:
            validate(plan, scene)
        except (ValueError, KeyError, TypeError) as exc:
            parser.exit(1, f"模型已返回，工艺路线校验失败：{exc}\n")
        output = json.dumps(plan, ensure_ascii=False, indent=2)
        if args.plan_out:
            args.plan_out.write_text(output + "\n", encoding="utf-8")
            print(f"工艺路线已保存到 {args.plan_out}", file=sys.stderr)
        else:
            print(output)
    else:
        print(f"Offline input ready: {args.task}, {len(scene['instances'])} instance/template "
              f"records, {len(scene['views'])} labeled PNGs; nothing sent.")


if __name__ == "__main__":
    main()
