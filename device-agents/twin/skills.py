"""Read-only packages and local-only schemas. No arbitrary file/tool execution."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import yaml
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from .model import digest
from .scene import BASE, read, require

KINDS = (
    "agv",
    "conveyor",
    "human-operator",
    "lift-table",
    "linear-rail",
    "machine-tool",
    "material-source-station",
    "robot-arm",
    "rotary-table",
    "storage-rack",
    "workpiece",
)
TOPICS = ("capabilities", "states", "decision-rules", "communication", "exceptions", "examples")


@lru_cache(maxsize=1)
def registry():
    entries = {}
    for path in (BASE / "protocols").glob("*.schema.json"):
        value = read(path)
        Draft202012Validator.check_schema(value)
        entries[path.resolve().as_uri()] = Resource.from_contents(value)
    return Registry().with_resources(entries.items())


@lru_cache(maxsize=40)
def schema(key):
    path = BASE / key
    value = read(path)
    Draft202012Validator.check_schema(value)
    if "$ref" in value:
        expected = (BASE / "protocols" / (path.stem + ".schema.json")).resolve()
        require((path.parent / value["$ref"]).resolve() == expected, "字段约定越界")
    return Draft202012Validator(dict(value, **{"$id": path.resolve().as_uri()}), registry=registry())


@dataclass(frozen=True)
class Skill:
    name: str
    content: str
    policy: dict
    references: dict[str, str]
    sha: str

    def reference(self, topic):
        require(topic in self.references and topic != "examples", "资料章节未授权", "ACCESS")
        return self.references[topic]

    def validate(self, name, data):
        schema(f"skills/{self.name}/schemas/{name}.json").validate(data)


def load_skill(name, base=BASE):
    require(name in (*KINDS, "supervisor"), f"未知技能 {name}", "SKILL")
    directory = base / "supervisor" if name == "supervisor" else base / "skills" / name

    def load(path):
        f = directory / path
        require(
            f.is_file() and f.resolve().is_relative_to(directory.resolve()),
            f"{name} 缺少或禁止读取 {path}",
            "SKILL",
        )
        text = f.read_text(encoding="utf-8-sig").strip()
        require(bool(text), f"{name} 缺少正文", "SKILL")
        return text

    raw = load("SKILL.md")
    pieces = raw.split("---\n", 2)
    require(len(pieces) == 3 and not pieces[0] and pieces[-1].strip(), "技能正文为空", "SKILL")
    header = yaml.safe_load(pieces[1])
    require(header.get("name") == name and header.get("description"), f"技能名称错绑 {name}", "SKILL")
    policy = {}
    topics = ("assignment", "coordination", "examples") if name == "supervisor" else TOPICS
    refs = {}
    for topic in topics:
        ref = f"references/{topic}.md"
        require(ref in raw, f"{name} 未引用 {topic}", "SKILL")
        refs[topic] = load(ref)
    if name == "robot-arm":
        refs["s14-priority"] = load("references/s14-priority.md")
    if name != "supervisor":
        policy = read(directory / "policy.json")
        require(policy["type"].replace("_", "-") == name, "技能参数错绑", "SKILL")
        for field in ("observation", "memory", "decision"):
            schema(f"skills/{name}/schemas/{field}.json")
        load("scripts/接口.md")
    return Skill(name, raw, policy, refs, digest(raw))


def catalog():
    return {name: load_skill(name) for name in (*KINDS, "supervisor")}


def get_capabilities(scene, name, skill):
    require(scene.types[name].replace("_", "-") == skill.name, "实例与技能类型不符", "BINDING")
    acts = skill.policy["operations"]
    public = {
        op["behavior_id"]
        for op in scene.contracts[name].get("transport_behaviors", [])
        if op.get("schedulable")
    }
    return sorted(k for k in acts if k in public or k.startswith("@"))


def check_candidates(rows, allowed):
    for r in rows:
        require(r["behavior"] in allowed, "越权候选", "CANDIDATE")
    return [r for r in rows if not r.get("blocked")]


def validate_choice(reply, visible, evidence, actions):
    if not schema("protocols/decision.schema.json").is_valid(reply):
        return "决策格式错误。仅提交一项选择，严格限定字段。"
    if reply["action"] not in actions:
        return "本轮输出类型不在许可中"
    if not set(reply["evidenceRefs"]) <= set(evidence):
        return "evidenceRefs 必须逐字引用当前输入中的证据编号"
    if reply["action"] == "PROPOSE" and reply["candidateId"] not in visible:
        return "candidateId 失效或未授权"
    return ""


def propose_action(reply, context, version):
    require(context["version"] == version, "候选集版本失效", "STALE")
    issue = validate_choice(reply, context["candidates"], context["evidenceRefs"], ["PROPOSE"])
    require(not issue, issue, "INVALID")
    return context["candidates"][reply["candidateId"]]
