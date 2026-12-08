"""两阶段共用的 JSON 存取约定。指纹用于比对请求或结果内容，原子替换用于发布已写完的产物。"""
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile


def fingerprint(value):
    """将键排序后按 UTF-8 序列化并计算 SHA-256，使字典的插入顺序不影响比较。"""
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def save(path, data):
    """在目标目录创建临时文件，完整写入合法 JSON 后替换目标文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
        json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")
    Path(f.name).replace(path)
