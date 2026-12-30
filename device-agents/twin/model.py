"""Single-provider transport with a durable, one-row-per-HTTP-attempt ledger."""

from __future__ import annotations

import hashlib
import json
import random
import re
import sqlite3
import uuid
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from threading import BoundedSemaphore, Lock
from time import monotonic, sleep, time

import httpx
from dotenv import dotenv_values

from .scene import BASE


def encode(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False)


def digest(value):
    return hashlib.sha256((value if isinstance(value, str) else encode(value)).encode()).hexdigest()


def json_object(text):
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text).strip()
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("object expected")
    return value


class ModelError(RuntimeError):
    """A transport error never grants an action."""


@dataclass(frozen=True)
class Config:
    name: str
    url: str = field(repr=False)
    key: str = field(repr=False)

    @staticmethod
    def load():
        env = dotenv_values(BASE / ".env", interpolate=False)
        key, url, name = (
            str(env.get("LLM_" + k) or "").strip() for k in ("API_KEY", "BASE_URL", "MODEL")
        )
        if not key or not name or not url:
            raise ModelError("device-agents/.env 中的 LLM 配置不全")
        parts = httpx.URL(url)
        if (
            parts.scheme != "https"
            or not parts.host
            or parts.username
            or parts.password
            or parts.query
            or parts.fragment
        ):
            raise ModelError("模型服务地址需为 HTTPS 服务根路径")
        url = url.rstrip("/")
        if parts.path in ("", "/"):
            url += "/v1"
        if not url.endswith("/chat/completions"):
            url += "/chat/completions"
        return Config(name, url, key)


class Client:
    """One explicit request per attempt. HTTP redirects and SDK retries are disabled."""

    def __init__(self, folder, config=None, *, timeout=80.0, parallel=4):
        self.config = config or Config.load()
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.lock = Lock()
        self.capacity = BoundedSemaphore(max(1, parallel))
        self.cooldown = 0.0
        self.db = sqlite3.connect(self.folder / "calls.sqlite", check_same_thread=False, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE IF NOT EXISTS calls (
          id INTEGER PRIMARY KEY AUTOINCREMENT, run TEXT, scene TEXT, agent TEXT, stage TEXT,
          decision TEXT, turn INTEGER, attempt INTEGER, skill TEXT, skill_sha TEXT, context_sha TEXT,
          model TEXT, started REAL, seconds REAL, status TEXT, http INTEGER, response_model TEXT,
          provider_id TEXT, input_tokens INTEGER, output_tokens INTEGER, response TEXT,
          verdict TEXT, issue TEXT, version TEXT)""")
        self.db.execute("CREATE TABLE IF NOT EXISTS inputs (sha TEXT PRIMARY KEY, data BLOB NOT NULL)")
        self.db.commit()
        self.http = httpx.Client(
            timeout=timeout, follow_redirects=False, transport=httpx.HTTPTransport(retries=0)
        )

    def close(self):
        self.http.close()
        self.db.close()

    def rows(self, run=None):
        with self.lock:
            sql = "SELECT * FROM calls" + (" WHERE run=?" if run else "") + " ORDER BY id"
            return [dict(x) for x in self.db.execute(sql, (run,) if run else ())]

    def mark(self, row, passed, issue=""):
        with self.lock, self.db:
            self.db.execute(
                "UPDATE calls SET verdict=?,issue=? WHERE id=?",
                ("pass" if passed else "reject", issue[:300], row),
            )

    def call(self, ctx, messages, turn=1, limit=256, **extra):
        payload = dict(
            model=self.config.name,
            messages=messages,
            temperature=0,
            max_tokens=limit,
            stream=False,
            enable_thinking=False,
            response_format={"type": "json_object"},
        )
        payload.update(extra)
        raw = encode(payload)
        if payload["model"] != self.config.name or self.config.key in raw:
            raise ModelError("模型或请求范围无效")
        sha = digest(raw)
        for attempt in range(1, 7):
            self.capacity.acquire()
            try:
                while (delay := self.cooldown - monotonic()) > 0:
                    sleep(min(delay, 1))
                row, state, result, code = self._attempt(ctx, turn, attempt, payload, raw, sha)
            finally:
                self.capacity.release()
            if state == "ok":
                return row, result
            if code in (408, 429, 500, 502, 503, 504, 520, 524, None) and attempt < 6:
                sleep(min(30, 2 ** (attempt - 1)) + random.uniform(0.1, 0.8))
                continue
            if state in ("invalid_json", "truncated"):
                return row, {}
            raise ModelError(f"模型调用 #{row} 失败 {state}")

    def _attempt(self, ctx, turn, attempt, payload, raw, sha):
        start = monotonic()
        with self.lock, self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO inputs VALUES (?,?)", (sha, zlib.compress(raw.encode()))
            )
            row = self.db.execute(
                """INSERT INTO calls
                    (run,scene,agent,stage,decision,turn,attempt,skill,skill_sha,context_sha,model,
                     started,status,version) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    ctx["run"],
                    ctx["scene"],
                    ctx["agent"],
                    ctx["stage"],
                    ctx["decision"],
                    turn,
                    attempt,
                    ctx.get("skill"),
                    ctx.get("skill_sha"),
                    sha,
                    self.config.name,
                    time(),
                    "pending",
                    ctx.get("version", ""),
                ),
            ).lastrowid
        code = info = result_model = req = prompt = output = None
        result = None
        state = "invalid_response"
        try:
            r = self.http.post(
                self.config.url, json=payload, headers={"Authorization": "Bearer " + self.config.key}
            )
            code = r.status_code
            if code == 200:
                data = r.json()
                result_model = str(data.get("model", ""))[:120]
                req = str(data.get("id", ""))[:140]
                usage = data.get("usage") or {}
                prompt, output = usage.get("prompt_tokens"), usage.get("completion_tokens")
                choice = data["choices"][0]
                content = choice["message"].get("content") or ""
                state = "truncated" if choice.get("finish_reason") == "length" else "invalid_json"
                if self.config.key in content + result_model + req:
                    result_model = req = None
                    state = "unexpected_echo"
                else:
                    info = content[:6000]
                    if state != "truncated":
                        result = json_object(content)
                        state = "ok" if result_model == self.config.name else "MODEL_MISMATCH"
            else:
                state = "HTTP_" + str(code)
                if code == 429:
                    after = r.headers.get("retry-after", "")
                    delay = min(90, int(after)) if after.isdigit() else min(30, 2**attempt)
                    self.cooldown = max(self.cooldown, monotonic() + delay)
        except httpx.HTTPError as exc:
            state = type(exc).__name__
        except (TypeError, KeyError, ValueError, IndexError, AttributeError):
            pass
        with self.lock, self.db:
            self.db.execute(
                """UPDATE calls SET seconds=?,status=?,http=?,response_model=?,
                    provider_id=?,input_tokens=?,output_tokens=?,response=?,verdict=? WHERE id=?""",
                (
                    round(monotonic() - start, 3),
                    state,
                    code,
                    result_model,
                    req,
                    prompt,
                    output,
                    info,
                    "pending" if state == "ok" else "reject",
                    row,
                ),
            )
        return row, state, result, code


def probe():
    client = Client(BASE / "runs")
    try:
        ctx = dict(
            run="probe-" + uuid.uuid4().hex[:10],
            scene="S16",
            agent="Supervisor",
            stage="connectivity",
            decision="format",
        )
        row, obj = client.call(
            ctx,
            [
                {
                    "role": "user",
                    "content": "仅输出一个JSON对象，含 ready 布尔值 true 和 action 字符串 WAIT。",
                }
            ],
            limit=128,
        )
        ok = obj.get("ready") is True and obj.get("action") == "WAIT"
        client.mark(row, ok)
        print("probe", ok)
    except ModelError as exc:
        print(str(exc))
    finally:
        for r in client.rows(ctx["run"]):
            print(
                {
                    k: r[k]
                    for k in (
                        "id",
                        "status",
                        "seconds",
                        "http",
                        "response_model",
                        "input_tokens",
                        "output_tokens",
                        "verdict",
                    )
                }
            )
        client.close()


if __name__ == "__main__":
    probe()
