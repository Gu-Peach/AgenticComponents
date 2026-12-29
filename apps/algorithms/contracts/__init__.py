"""All persistent platform artefacts are UTF-8 JSON, with hashes over canonical bytes."""

from pathlib import Path
import hashlib
import json
import re
from typing import Any

APPS = Path(__file__).resolve().parents[2]
PUBLIC = APPS / "public"
VERSIONS = {
    "planner": "ac-web-planning/1",
    "generator": "ac-web-codegen/1",
    "schema": "ac-job/1",
    "rules": "workcells/1",
}
HASH = re.compile(r"[0-9a-f]{64}")


def encode(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode()


def digest(value: Any) -> str:
    return hashlib.sha256(value if isinstance(value, bytes) else encode(value)).hexdigest()


def read(path: Path):
    return json.loads(path.read_bytes())


def save(path: Path, value):
    path.parent.mkdir(exist_ok=True, parents=True)
    temp = path.with_suffix(path.suffix + ".new")
    temp.write_bytes(value if isinstance(value, bytes) else encode(value))
    temp.replace(path)


class Issue(ValueError):
    def __init__(self, code, message, **details):
        self.code = code
        self.details = details
        super().__init__(message)


def require(condition, code, message, **details):
    if not condition:
        raise Issue(code, message, **details)


def contained(folder: Path, name: str):
    path = (folder / name).resolve()
    require(folder.resolve() in path.parents, "PATH", "资源不在场景目录内")
    return path


def validate_order_count(value):
    require(type(value) is int and 1 <= value <= 10000, "QUANTITY", "数量必须是 1 至 10000 的整数")
    return value
