"""由自然语言订单和现场双图直接规划设备路径、主支线与挂点。"""
import argparse
import base64
from hashlib import sha256
import json
import os
from pathlib import Path

from dotenv import load_dotenv

from artifact_io import fingerprint, save
from entity_labels import dataset_labels
from model_client import send_request
from project_paths import ALGORITHM, DATASET
from .carriers import payload_inventory, template_slots
from .prepare_scene import read_json
from .route_schema import index_records, validate, validate_device_route


TASK_FILES = {"deterministic": "tasks.json", "vague": "tasks.vague.json"}
CHAIN_METHOD = "transport-chains"
SKILL = ALGORITHM / "docs/skills/plan-transport-chains/SKILL-guided.md"
CHAIN_SKILLS = {"guided": SKILL, "original": SKILL.with_name("SKILL.md")}
WORK_AREA_SKILL = ALGORITHM / "docs/skills/plan-work-areas/SKILL.md"
OPTIONS = {"stream": True, "temperature": 0, "enable_thinking": False, "max_tokens": 16384,
           "response_format": {"type":"json_object"}}
OUTPUT_CUE = "请结合以上两张图与订单完成规划，按系统约定输出一个以 { 开头的 JSON 对象。将待核条件写入 unresolved。"
BASELINE = """根据自然语言订单、两张带实例标签的现场图、实体能力、已声明连接和载具初态，规划载荷经过的设备路线。
按真实经过或承接的顺序使用设备实例 ID。工件和载具作为载荷。区分载具容量、初始占用和订单目标。
每段给出 id、subject、devices、after，可选 destination 复述订单指定终点。subject 表达载荷、批次、状态和订单约束。
after 是同批前序段 ID 数组，无前序时为 []。不同物料的支路分别列出，保留来源、交接、依赖和交付。
根据端口和订单确定方向。图片邻近仅支持候选接续。将缺少的依据或能力及受影响的段写入 unresolved。
只输出含 routes 和 unresolved 两个数组的 JSON 对象。unresolved 为字符串数组。"""


def system_text(method=CHAIN_METHOD, *, skill="guided"):
    """读取实际发送的提示词，剥离技能文件的 YAML 文件头。"""
    if method == "route-only":
        return BASELINE
    if method not in (CHAIN_METHOD, "work-areas"):
        raise ValueError(f"Unknown planning method {method!r}")
    source = (CHAIN_SKILLS[skill] if method == CHAIN_METHOD else WORK_AREA_SKILL).read_text(encoding="utf-8-sig")
    if source.startswith("---\n"):
        _, marker, source = source[4:].partition("\n---\n")
        if not marker:
            raise ValueError("Malformed skill front matter")
    return source.strip()


def project_scene(scene):
    """投影能力、初始占用与物理连接。源文件中其余字段留在调用之外。"""
    capacities, carriers = payload_inventory(scene, template_slots(scene))
    marked_views = {}
    for view in scene.get("views", []):
        for item in view.get("visible", []):
            if item.get("material_representative"):
                marked_views.setdefault(item["instance_id"], []).append(view["view"])
    entities = {}
    for key, entity in scene["instances"].items():
        row = {f: entity[f] for f in ("device_type", "asset_kind", "skill_ref", "display_name") if f in entity}
        if key in marked_views:
            row["marked_views"] = marked_views[key]
        if key in capacities:
            row["capacity"] = capacities[key]
        entities[key] = row
    skills = {}
    for ref, skill in scene["skills"].items():
        capabilities = skill.get("capabilities")
        if capabilities is None:
            capabilities = [item["name"] for item in skill.get("behaviors", {}).values()]
        row = {"device_type": skill["device_type"], "capabilities": list(dict.fromkeys(capabilities))}
        if "loading" in skill:
            row["loading"] = {k: skill["loading"][k] for k in ("name","confirm_behavior","effect","release_condition")}
        skills[ref] = row
    connections = []
    for c in scene["connections"]:
        ends = {side: {k: c[side][k] for k in ("instanceId", "interfaceId", "role", "locations")}
                for side in ("a", "b")}
        connections.append({"id": c["id"], **ends})
    return {"entities": entities, "skills": skills, "carriers": carriers, "connections": connections}


def make_request(dataset, instruction, model, *, method=CHAIN_METHOD, stream=True, system_prompt=None):
    """直接接收自然语言与双图。批量运行时使用本次协议已经冻结的系统提示词。"""
    if not isinstance(instruction, str) or not instruction.strip():
        raise ValueError("An order instruction is required")
    scene = read_json(dataset / "scene.json")
    observation = project_scene(scene)
    views = scene["views"]
    if [view["view"] for view in views] != ["top", "oblique"]:
        raise ValueError("Expected top and oblique observations")
    content = [{"type": "text", "text": json.dumps({"instruction": instruction, **observation}, ensure_ascii=False)}]
    for view in views:
        png = (dataset / view["image"]).read_bytes()
        if not png.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError(f"Invalid PNG for {view['view']}")
        if "id_namespace" in scene and sha256(png).hexdigest() != view.get("sha256"):
            raise ValueError(f"视图与场景编号版本不一致 {view['image']}")
        content.extend([{"type": "text", "text": view["view"]}, {"type": "image_url", "image_url":
                        {"url": "data:image/png;base64," + base64.b64encode(png).decode("ascii")}}])
    content.append({"type":"text","text":OUTPUT_CUE})
    return scene, {"model":model, **OPTIONS, "stream": stream, "messages": [
        {"role": "system", "content": system_text(method) if system_prompt is None else system_prompt},
        {"role": "user", "content": content}]}


def main(argv=None):
    """单场景调试。可直接传入现场指令，未给出时才由调用层选择数据集里的订单。"""
    from .validation import inspect_plan
    from .transport import case_reference
    load_dotenv(ALGORITHM/".env", encoding="utf-8-sig")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--variant", choices=TASK_FILES, default="deterministic")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--task")
    group.add_argument("--instruction")
    parser.add_argument("--method", choices=(CHAIN_METHOD, "work-areas", "route-only"), default=CHAIN_METHOD)
    parser.add_argument("--skill", choices=CHAIN_SKILLS, help="运输链提示词版本，默认 guided")
    parser.add_argument("--model", default=os.getenv("VLM_MODEL"))
    parser.add_argument("--send", action="store_true")
    parser.add_argument("--endpoint")
    parser.add_argument("--timeout", type=int, default=int(os.getenv("VLM_TIMEOUT_SECONDS", "300")))
    parser.add_argument("--no-stream", action="store_true")
    parser.add_argument("--request-out", type=Path)
    parser.add_argument("--plan-out", type=Path)
    parser.add_argument("--expected", type=Path, help="仅用于首答完成后的逻辑链路对照")
    args = parser.parse_args(argv)
    if args.skill and args.method != CHAIN_METHOD:
        parser.error("--skill 仅适用于运输链方法")
    instruction = args.instruction
    if instruction is None:
        orders = [o for o in read_json(args.dataset/TASK_FILES[args.variant]) if not args.task or o["task_id"] == args.task]
        if len(orders) != 1:
            parser.error("Select exactly one order with --task or provide --instruction")
        instruction = orders[0]["instruction"]
    scene, payload = make_request(args.dataset, instruction, args.model, method=args.method, stream=not args.no_stream,
                                  system_prompt=system_text(args.method, skill=args.skill or "guided"))
    if args.request_out:
        save(args.request_out, payload)
    if not (args.send or args.endpoint):
        if args.plan_out:
            parser.error("--plan-out requires --send")
        print(f"{scene['scene_id']} · 两张初态图 · {len(scene['instances'])} 个实体 · 请求已就绪")
        return
    endpoint = args.endpoint or os.getenv("VLM_ENDPOINT") or os.environ["VLM_BASE_URL"].rstrip("/") + "/chat/completions"
    answer = send_request(endpoint, payload, args.timeout)
    expected=None
    if args.method==CHAIN_METHOD and (args.expected or args.instruction is None):
        references=read_json(args.expected or ALGORITHM/"experiments/transport-examples.json")
        expected=case_reference(references,scene["scene_id"],args.variant,dataset_labels(args.dataset,scene))
    result = inspect_plan(answer, scene, args.method, expected=expected)
    if result["errors"]:
        raise ValueError(result["errors"])
    if args.method==CHAIN_METHOD and result["passed"] is None:
        import sys
        message="所查必经接续均出现，完整线路仍待对照。" if result["expected_check"] else "链路结构可读，尚无该订单的预期对照。"
        print(message,file=sys.stderr)
    if args.plan_out:
        save(args.plan_out, answer)
    else:
        print(json.dumps(answer, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
