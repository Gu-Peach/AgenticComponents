"""两阶段共用的模型客户端。发送对话请求，接收模型输出并解析 JSON，可将请求号、返回正文和流式片段交给实验归档。"""
import json
import os
import sys
import time
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    """阻止客户端自动跟随重定向，保证请求只发往配置的端点。"""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_stream(reply, capture=None):
    """拼接首个候选的正文增量。检查结束标志和服务端错误，向调用方保留已收到的片段。"""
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
            if capture is not None and reason:
                capture["finish_reason"] = reason
            if reason and reason != "stop":
                raise ValueError(f"Incomplete VLM reply (finish_reason={reason})")
            if reason == "stop":
                finished = True
            content = choice.get("delta", {}).get("content")
            if content:
                parts.append(content)
                if capture is not None:
                    capture["chunks"].append(content)
    if not finished or not parts:
        raise ValueError("VLM stream ended without a complete plan")
    return "".join(parts)


def send_request(endpoint, payload, timeout=300, *, capture=None):
    """向指定端点发送请求并返回解析后的对象。启用 capture 时，在 JSON 校验前保留模型返回的正文。"""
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
            if capture is not None:
                capture["request_id"] = request_id
            trace = f" (request_id={request_id})" if request_id else ""
            print(f"已收到响应头{trace}，正在接收模型输出…", file=sys.stderr, flush=True)
            if reply.headers.get_content_type() == "text/event-stream":
                if capture is not None:
                    capture["chunks"] = []
                text = read_stream(reply, capture)
            else:
                text = json.load(reply)["choices"][0]["message"]["content"]
            if capture is not None:
                capture["content"] = text
    except (TimeoutError, URLError) as exc:
        if not isinstance(getattr(exc, "reason", exc), TimeoutError):
            raise
        raise TimeoutError(f"{phase}时连续 {timeout} 秒无响应。可通过 --timeout 调整等待时间。") from exc
    return json.loads(text)
