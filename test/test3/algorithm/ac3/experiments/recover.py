"""Resume an already authorized, timed-out request via SSE without changing its sampling parameters."""

from __future__ import annotations
import json
from pathlib import Path
import time
from urllib.request import build_opener, Request
from concurrent.futures import ThreadPoolExecutor

from ac3.generation.model import HOST, MODEL, ledger, api_key, reserve, finish, NoRedirect
from ac3.core import require, read, write, sha


def retry_sse(folder):
    public = read(folder / "prompt.json")
    digest = sha(public)
    previous = max((read(file) for file in folder.glob("attempt-*.json")), key=lambda r: r["n"])
    db = ledger()
    try:
        row = db.execute(
            "select tag,digest,status from requests where n=?", (previous["n"],)
        ).fetchone()
    finally:
        db.close()
    require(
        row and row[1] == digest and row[2] == "TimeoutError" and row[0] == previous["tag"],
        "Only the original timed-out prompt can be retried",
    )
    require(
        public["model"] == MODEL and not (folder / "answer.json").exists(), "Changed model or completed"
    )
    token = api_key()
    raw = json.dumps(
        dict(public, stream=True, stream_options=dict(include_usage=True)), ensure_ascii=False
    ).encode()
    require(token.encode() not in raw and len(raw) < 450000, "Unsafe archive")
    req = Request(
        HOST + "/chat/completions",
        raw,
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
    )
    n = reserve(row[0], digest)
    rec = dict(
        n=n, tag=row[0], digest=digest, usage={}, model=MODEL, transport="sse", retry_of=previous["n"]
    )
    start = time.monotonic()
    chunks = []
    try:
        with build_opener(NoRedirect).open(req, timeout=600) as resp:
            for line in resp:
                if not line.startswith(b"data:"):
                    continue
                payload = line[5:].strip()
                if payload == b"[DONE]":
                    break
                if not payload:
                    continue
                v = json.loads(payload)
                if v.get("usage"):
                    rec["usage"] = v["usage"]
                rec["request_id"] = v.get("id")
                for part in v.get("choices", []):
                    if part.get("finish_reason"):
                        rec["finish"] = part["finish_reason"]
                    chunks.append(part.get("delta", {}).get("content") or "")
        text = "".join(chunks)
        require(bool(text) and token not in text and "finish" in rec, "Missing final stream marker")
        rec["text"] = text
        try:
            rec["parsed"] = json.loads(text)
            rec["status"] = "ok"
        except json.JSONDecodeError:
            rec["status"] = "invalid_json"
    except Exception as exc:
        rec["status"] = type(exc).__name__
        raise
    finally:
        rec["seconds"] = time.monotonic() - start
        finish(n, rec["status"], rec["usage"])
        write(folder / f"attempt-{n}.json", rec)
    write(folder / "answer.json", rec)
    print(n, rec["status"], rec["seconds"], rec["usage"].get("total_tokens"), flush=True)


def resume(root, online=False):
    require(online, "Use --online")
    folders = [p.parent for p in root.rglob("prompt.json") if not (p.parent / "answer.json").is_file()]
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(retry_sse, folders))
