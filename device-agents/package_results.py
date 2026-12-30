"""Bundle only whitelisted Python sources, scene descriptors and exported evidence."""

import argparse
import os
import re
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from twin.run import WORLDS
from twin.scene import BASE, SCENES, read


def gather():
    files = {BASE / n for n in ("README.md", "方案.md", "requirements.txt", ".gitignore")}
    files.update(BASE.glob("*.py"))
    whitelist = {
        "twin": {".py"},
        "supervisor": {".md"},
        "skills": {".md", ".json"},
        "tests": {".md", ".py", ".json"},
        "protocols": {".md", ".json"},
        "results": {".md", ".json", ".csv", ".zip"},
    }
    for folder, allow in whitelist.items():
        files.update(f for f in (BASE / folder).rglob("*") if f.is_file() and f.suffix in allow)
    for sid in WORLDS:
        root = SCENES / sid
        scene = read(root / "scene.json")
        files.update((root / "scene.json", root / scene["goal"], root / scene["process"]))
        for rel in scene["devices"]:
            f = root / rel
            files.add(f)
            files.add((f.parent / read(f)["contract_ref"]).resolve())
    return sorted(files)


def check(name, body):
    bad = re.search(rb"(?:sk-[A-Za-z0-9_-]{15,}|LLM_API_KEY\s*=\s*\S|Bearer [a-zA-Z0-9_-]{15,})", body)
    path = Path(name)
    if (
        path.is_absolute()
        or ".." in path.parts
        or ".env" in path.parts
        or any(p in path.parts for p in (".venv", "runs", ".git"))
        or path.suffix in (".glb", ".sqlite", ".pem", ".key")
        or bad
    ):
        raise ValueError("非发布文件 " + name)
    if path.suffix == ".zip":
        with ZipFile(BytesIO(body)) as nested:
            for sub in nested.namelist():
                check(sub, nested.read(sub))


def package(batch):
    folder = BASE / "runs" / "distribution"
    folder.mkdir(exist_ok=True, parents=True)
    outfile = folder / ("device-agents-" + batch + ".zip")
    docs = (
        """# 设备 Agent 实验包

先看 [最新报告](device-agents/results/"""
        + batch
        + """/验收报告.md) 和 [运行说明](device-agents/README.md)。解压后保留两个相邻目录。apps 只含场景描述、设备契约、订单及任务书。无需启动 Node 或三维工作台。

进入 device-agents 目录，用 Python 3.10 或更高版本安装 requirements.txt 中的依赖。以下三种检查都不发起模型请求。

```powershell
python -B -X utf8 verify_export.py """
        + batch
        + """
python -B -X utf8 -m unittest discover -s tests
python -B -X utf8 -m twin.run S16 --offline --mode summary
```

要启动新的真实模型批次，需要单独提供本地模型配置，会产生大量请求。包内无凭据、数据库、Python 环境或 GLB。方案中指向完整仓库实现的参考链接在单独使用此包时可能不可用。按原始 HTTP 输入重新审核需要原工作目录本地台账。
"""
    )
    with ZipFile(outfile, "w", compression=ZIP_DEFLATED, compresslevel=7) as z:
        z.writestr("阅读入口.md", docs)
        for f in gather():
            name = f.resolve().relative_to(BASE.parent).as_posix()
            data = f.read_bytes()
            check(name, data)
            z.writestr(name, data)
    with TemporaryDirectory(dir=folder) as tmp, ZipFile(outfile) as z:
        if z.testzip() is not None:
            raise ValueError("ZIP integrity")
        z.extractall(tmp)
        root = Path(tmp) / "device-agents"
        env = {
            k: v for k, v in os.environ.items() if not k.startswith(("LLM_", "LANGCHAIN_", "LANGSMITH_"))
        }
        for args in (
            ["verify_export.py", batch],
            ["-m", "unittest", "discover", "-s", "tests"],
            ["-m", "twin.run", "S16", "--offline", "--mode", "summary"],
        ):
            subprocess.run([sys.executable, "-B", "-X", "utf8", *args], cwd=root, env=env, check=True)
        print(outfile, len(z.namelist()), outfile.stat().st_size)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("batch")
    package(p.parse_args().batch)
