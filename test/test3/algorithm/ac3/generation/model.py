"""Opt-in, single-endpoint model transport. Responses are never Python execution inputs.
A persistent SQLite reservation is acquired BEFORE each HTTP attempt, including retries.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from ac3.core import ROOT, WORK, sha, write, require, read

CAP = 1200
MODEL = "qwen3.8-flash"
HOST = "https://dashscope.aliyuncs.com/compatible-mode/v1"
LEDGER = WORK / "dashscope.sqlite3"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def api_key():
    cfg = ROOT / "test/test2/algorithm/.env"
    entries = {}
    if cfg.is_file():
        for line in cfg.read_text(encoding="utf-8-sig").splitlines():
            name, _, value = line.partition("=")
            if name.strip().startswith("VLM_"):
                entries[name.strip()] = value.strip().strip("'\"")
    require(entries.get("VLM_BASE_URL", HOST).rstrip("/") == HOST, "Only the configured Beijing endpoint is allowed")
    require(entries.get("VLM_MODEL", MODEL) == MODEL, "Model changed, check protocol")
    token = entries.get("VLM_API_KEY") or os.getenv("DASHSCOPE_API_KEY")
    require(token, "Service key not configured")
    return token


def ledger(path=LEDGER):
    path.parent.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(path, timeout=60)
    db.execute("CREATE TABLE IF NOT EXISTS requests (n INTEGER PRIMARY KEY, tag TEXT, digest TEXT,"
               " created REAL, finished REAL, status TEXT, prompt INTEGER, completion INTEGER)")
    return db


def reserve(tag, digest, *, path=LEDGER, cap=CAP):
    db = ledger(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        n = db.execute("SELECT coalesce(max(n),0)+1 FROM requests").fetchone()[0]
        if n > min(cap,CAP):
            raise RuntimeError("Request limit reached")
        db.execute("INSERT INTO requests VALUES(?,?,?,?,NULL,'reserved',0,0)",
                   (n, tag, digest, time.time()))
        db.commit()
        return n
    finally:
        db.close()


def finish(n, status, usage):
    db = ledger()
    try:
        db.execute("UPDATE requests SET status=?,finished=?,prompt=?,completion=? WHERE n=?",
                   (status, time.time(), usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0), n))
        db.commit()
    finally:
        db.close()


def stats():
    db = ledger()
    try:
        return db.execute("SELECT status,count(*),sum(prompt),sum(completion) FROM requests GROUP BY status").fetchall()
    finally:
        db.close()


def ask(tag, messages, folder, *, limit=4096, temperature=0.3, retries=1):
    """Do not silently replace a failed call with a local rule."""
    token = api_key()
    payload = dict(model=MODEL, messages=messages, max_tokens=limit, temperature=temperature,
                   enable_thinking=False, stream=False, response_format={"type":"json_object"})
    digest = sha(payload)
    archive = folder / "answer.json"
    if archive.exists():
        prev = read(archive)
        require(prev["digest"] == digest, f"{tag} protocol changed - use a new experiment")
        return prev
    raw = json.dumps(payload,ensure_ascii=False).encode("utf8")
    require(len(raw)<450000 and token.encode() not in raw, "Request too large or contains credentials")
    require(all(m["role"] in ("system","user") for m in messages), "Unsupported model input")
    write(folder / "prompt.json", payload)
    opener = build_opener(NoRedirect)
    for attempt in range(retries+1):
        n = reserve(tag,digest)
        rec = dict(n=n,digest=digest,tag=tag,usage={},model=MODEL)
        started = time.monotonic()
        retry = False
        try:
            request = Request(HOST+"/chat/completions",raw,headers={
                "Content-Type":"application/json", "Authorization":"Bearer "+token})
            with opener.open(request,timeout=360) as r:
                reply = json.loads(r.read())
            choice = reply["choices"][0]
            text = choice["message"].get("content") or ""
            require(token not in text, "Invalid echo")
            rec.update(text=text, request_id=reply.get("id"), usage=reply.get("usage",{}),
                       finish=choice.get("finish_reason"),status="ok")
            try:
                rec["parsed"]=json.loads(text)
            except json.JSONDecodeError:
                rec["status"]="invalid_json"
        except HTTPError as exc:
            rec["status"]=f"http_{exc.code}"
            retry=exc.code in (429,500,502,503,504)
            try:
                rec["error"]=str(json.loads(exc.read()).get("error",{}).get("code",""))[:100]
            except ValueError:
                pass
        except (OSError, URLError, KeyError, IndexError, ValueError) as exc:
            rec["status"]=type(exc).__name__
            rec["error"]=str(exc).replace(token,"[redacted]")[:140]
            retry=isinstance(exc,(OSError,URLError))
        rec["seconds"]=round(time.monotonic()-started,3)
        finish(n,rec["status"],rec["usage"])
        write(folder/f"attempt-{n}.json",rec)
        if rec["status"] in ("ok","invalid_json"):
            write(archive,rec)
            return rec
        if not retry or attempt==retries:
            raise RuntimeError(f"Model {rec['status']} {rec.get('error','')} ({n})")
        time.sleep(3*2**attempt)
