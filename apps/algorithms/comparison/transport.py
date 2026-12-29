"""Non-redirecting model transport. One immutable reservation per HTTP request, including failures."""

from __future__ import annotations
import base64
import json
import re
import time
import urllib.error
import urllib.request

from algorithms.contracts import APPS, Issue, digest, encode, read, require, save
from algorithms.harness.agents import NoRedirect, config

RUN = "paired-direct-20261229"
ROOT = APPS / ".agentic" / "evaluation" / RUN
USAGE = APPS / ".agentic" / "usage" / RUN
PROVIDERS = ("dashscope", "llm")
CAP = 80
IDS = tuple(f"S{i:02}" for i in range(1, 19)) + ("casting-demo",) + tuple(f"W{i:02}" for i in range(1, 6))


def count(provider):
    return len(list((USAGE / provider).glob("*.json")))


def reserve(provider, key, role, attempt, limit=CAP, ledger=USAGE):
    require(provider in PROVIDERS and key in IDS and role in ("plan", "dsl"), "SCOPE", "未知模型、场景或阶段")
    require(type(attempt) is int and 0 <= attempt <= 1, "RETRY", "不支持的尝试编号")
    folder = ledger / provider
    folder.mkdir(exist_ok=True, parents=True)
    for index in range(1, min(limit, CAP) + 1):
        try:
            with (folder / f"{index:03}.json").open("x", encoding="utf8") as fp:
                json.dump(dict(scene=key, stage=role, attempt=attempt, started=time.time()), fp)
            return index
        except FileExistsError:
            continue
    raise Issue("BUDGET", "新增请求已达本批上限")


def messages(system, query, images):
    parts = [{"type": "text", "text": encode(query).decode()}]
    for path in images:
        uri = "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")
        parts.append({"type": "image_url", "image_url": {"url": uri}})
    return [{"role": "system", "content": system}, {"role": "user", "content": parts}]


def read_stream(resp, row, started):
    fragments = []
    stop = False
    total = 0
    for line in resp:
        total += len(line)
        require(total <= 16_000_000, "SIZE", "响应超出预期")
        if not line.startswith(b"data:"):
            continue
        body = line[5:].strip()
        if body == b"[DONE]":
            stop = True
            break
        if not body:
            continue
        chunk = json.loads(body)
        require("error" not in chunk, "MODEL", "模型返回了错误事件")
        if chunk.get("model"):
            row["returnedModel"] = chunk["model"]
        if chunk.get("usage"):
            row["usage"] = {
                k: chunk["usage"].get(k) for k in ("total_tokens", "prompt_tokens", "completion_tokens")
            }
        for choice in chunk.get("choices") or []:
            if choice.get("finish_reason"):
                row["finish"] = choice["finish_reason"]
            text = choice.get("delta", {}).get("content")
            if text:
                if not fragments:
                    row["ttft"] = round(time.monotonic() - started, 3)
                fragments.append(text)
    require(stop or row.get("finish"), "STREAM", "响应不完整")
    return "".join(fragments)


def send(provider, key, role, attempt, system, query, images=(), *, max_tokens):
    output = ROOT / provider / key / role / str(attempt)
    if (output / "call.json").exists():
        return read(output / "call.json")
    url, model, token = config(provider)
    require(not str(model).startswith("sk-"), "MODEL", "模型名配置错误")
    msg = messages(system, query, images)
    settings = {
        "temperature": 0,
        "max_tokens": max_tokens,
        "enable_thinking": False,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    body = encode({"messages": msg, "model": model, **settings})
    request = urllib.request.Request(
        url, body, {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    )
    output.mkdir(parents=True, exist_ok=True)
    with (output / "started").open("x", encoding="utf8") as marker:
        marker.write(RUN)
    save(
        output / "request.json",
        dict(
            system=system,
            query=query,
            images=[dict(name=p.name, sha256=digest(p.read_bytes())) for p in images],
            settings=settings,
        ),
    )
    row = dict(
        run=RUN,
        key=key,
        stage=role,
        provider=provider,
        model=model,
        attempt=attempt,
        inputHash=digest(msg),
        settingsHash=digest(settings),
        started=time.time(),
        ok=False,
    )
    row["number"] = reserve(provider, key, role, attempt)
    start = time.monotonic()
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=600) as resp:
            row["http"] = resp.status
            if "application/json" in resp.headers.get("Content-Type", "").lower():
                reply = json.loads(resp.read(2_000_000))
                row["returnedModel"] = reply.get("model")
                row["usage"] = {
                    k: reply.get("usage", {}).get(k)
                    for k in ("total_tokens", "prompt_tokens", "completion_tokens")
                }
                row["finish"] = reply["choices"][0].get("finish_reason")
                text = reply["choices"][0]["message"]["content"]
            else:
                text = read_stream(resp, row, start)
        require(isinstance(text, str) and 0 < len(text) <= 300000, "CONTENT", "空白或超长响应")
        require(token not in text and not re.search(r"sk-[\w.-]{20,}", text), "CONTENT", "禁止记录凭据")
        row.update(ok=True, outputHash=digest(text.encode()))
        save(output / "response.txt", text.encode())
    except urllib.error.HTTPError as ex:
        row.update(http=ex.code, error="HTTP_" + str(ex.code))
        try:
            code = json.loads(ex.read(4000)).get("error", {}).get("code")
            if isinstance(code, str) and re.fullmatch(r"[\w.-]{1,60}", code) and "sk-" not in code:
                row["code"] = code
        except Exception:
            pass
    except Exception as ex:
        row["error"] = ex.code if isinstance(ex, Issue) else type(ex).__name__
    finally:
        row["seconds"] = round(time.monotonic() - start, 3)
        save(output / "call.json", row)
    return row
