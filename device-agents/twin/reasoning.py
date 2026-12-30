"""LangGraph decision cycle. The same configured client is used by every role."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Callable, TypedDict

from langgraph.graph import END, START, StateGraph

from .model import Client, digest, encode
from .scene import Refused
from .skills import Skill


@dataclass
class Request:
    client: Client
    skill: Skill
    ctx: dict
    data: dict
    instructions: str
    validate: Callable[[dict], str]
    topic: str | None = None
    lookup: bool = False
    limit: int = 220
    repairs: int = 2


class State(TypedDict, total=False):
    req: Request
    messages: list
    references: list
    ids: list
    reply: dict
    issue: str
    route: str
    errors: list


def _prepare(state):
    q = state["req"]
    system = (
        "你在隔离的离散车间中扮演一个设备或协调员。下列技能是本职操作准则。"
        "只处理当轮职责，身份与允许的输出格式以本次任务为准，不得声称动作已发生。\n" + q.skill.content
    )
    refs = []
    if q.topic:
        txt = q.skill.reference(q.topic)
        system += "\n本次适用资料 " + q.topic + "\n" + txt
        refs.append({"topic": q.topic, "sha": digest(txt)})
    request = q.instructions
    if q.lookup:
        request += (
            "\n本轮有专用试验条款。必须先查询对应资料，第一轮只输出"
            '{"read_reference":"章节名"}，可查 exceptions、states、communication、decision-rules。'
            "收到资料后再返回业务决策。"
        )
    return {
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": "当前输入\n" + encode(q.data) + "\n" + request},
        ],
        "references": refs,
        "ids": [],
        "errors": [],
    }


def needs_reference(state):
    req = state["req"]
    if not req.lookup:
        return False
    clause = req.data["task"]["parameters"]["testRule"]
    return not any(clause in req.skill.reference(r["topic"]) for r in state["references"])


def _model(state):
    q = state["req"]
    stage = "reference" if needs_reference(state) else q.ctx["stage"]
    ctx = q.ctx | {"skill": q.skill.name, "skill_sha": q.skill.sha, "stage": stage}
    call, obj = q.client.call(ctx, state["messages"], len(state["ids"]) + 1, limit=q.limit)
    return {"ids": state["ids"] + [call], "reply": obj}


def _check(state):
    q, obj = state["req"], state["reply"]
    topics = {r["topic"] for r in state["references"]}
    if needs_reference(state):
        choice = obj.get("read_reference")
        ok = (
            isinstance(choice, str)
            and choice in {"exceptions", "communication", "states", "decision-rules"}
            and choice not in topics
            and set(obj) == {"read_reference"}
        )
        issue = "" if ok else "尚未读到本次条款，仅能查询授权列表中未读的相关章节"
        route = "read_tool" if ok else "repair"
    else:
        try:
            issue = q.validate(obj)
        except (KeyError, TypeError, IndexError, ValueError):
            issue = "返回对象的字段结构或类型无效"
        route = "repair" if issue else "end"
    q.client.mark(state["ids"][-1], not issue, issue)
    errors = state["errors"] + ([issue] if issue else [])
    if issue and len(errors) > q.repairs:
        route = "end"
    return {"issue": issue, "route": route, "errors": errors}


def _read_tool(state):
    topic = state["reply"]["read_reference"]
    txt = state["req"].skill.reference(topic)
    followup = (
        "已查到试验条款。按本轮已知事实和模拟时刻判断。" + state["req"].instructions
        if state["req"].data["task"]["parameters"]["testRule"] in txt
        else '当前资料没有这次试验条款。根据技能入口继续查询其它未读章节，只输出 {"read_reference":"章节名"}。'
    )
    return {
        "references": state["references"] + [{"topic": topic, "sha": digest(txt)}],
        "messages": state["messages"]
        + [
            {"role": "assistant", "content": encode(state["reply"])},
            {"role": "user", "content": f"read_reference({topic}) 返回\n{txt}\n" + followup},
        ],
    }


def _repair(state):
    return {
        "messages": state["messages"]
        + [
            {"role": "assistant", "content": encode(state["reply"])[:1500]},
            {
                "role": "user",
                "content": "提案未执行。"
                + state["issue"]
                + "。按当轮事实重新提交严格 JSON，不要附加字段。",
            },
        ]
    }


@lru_cache(maxsize=1)
def graph():
    g = StateGraph(State)
    for name, fn in [
        ("load_skill", _prepare),
        ("call_model", _model),
        ("validate", _check),
        ("read_tool", _read_tool),
        ("repair", _repair),
    ]:
        g.add_node(name, fn)
    g.add_edge(START, "load_skill")
    g.add_edge("load_skill", "call_model")
    g.add_edge("call_model", "validate")
    g.add_conditional_edges(
        "validate", lambda st: st["route"], {"end": END, "read_tool": "read_tool", "repair": "repair"}
    )
    g.add_edge("read_tool", "call_model")
    g.add_edge("repair", "call_model")
    return g.compile()


def ask(req: Request):
    out = graph().invoke({"req": req})
    return {
        "callIds": out["ids"],
        "skill": req.skill.name,
        "skillHash": req.skill.sha,
        "references": out["references"],
        "decision": req.ctx["decision"],
        "firstPass": not out["errors"],
        "accepted": not out["issue"],
        "errors": out["errors"],
        "answer": out["reply"],
    }


def checked(req):
    data = ask(req)
    if not data["accepted"]:
        raise Refused(
            "MODEL_REJECTED",
            f"{req.ctx['agent']} {data['decision']} #{data['callIds'][-1]} {data['errors'][-1]}",
        )
    return data


def accept_task(client, context, skill, task):
    def check(obj):
        if obj.get("action") != "TASK_ACCEPT" or obj.get("device") != context["agent"]:
            return "请核对自己的身份、给定职责和可用能力"
        if obj.get("skill") != skill.name or obj.get("taskId") != task["taskId"]:
            return "技能或任务编号不匹配"
        if not str(obj.get("reason", "")).strip():
            return "需要给出与职责相关的简短依据"
        return ""

    return checked(
        Request(
            client,
            skill,
            context,
            task,
            "这是受理分工阶段，当前无需发令。核对本机职责及角色。即使没有独立调用，"
            "只负责联动、观察或服务也可接单。仅返回JSON对象，字段为 action(TASK_ACCEPT或TASK_REJECT)、"
            "device(本机instanceId)、skill(技能名)、taskId、reason(15字内职责依据)。",
            check,
        )
    )
