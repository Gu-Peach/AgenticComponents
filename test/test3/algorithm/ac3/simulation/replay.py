"""Evidence cache keyed on the entire execution request. Each miss starts a fresh process."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
import gzip
import json
import subprocess
import threading
import time
from ac3.core import ALG, APPS, WORK, read, sha, write, require, env_for_worker
from .compiler import build_worker, compile_at, COMPILER

NOMINAL = {"id": "nominal", "expect": "deliver"}
WORKER = WORK / "bin/worker.mjs"
LOCKS = [threading.Lock() for _ in range(1024)]


def records(path):
    return json.loads(gzip.decompress(Path(path).read_bytes()))


@lru_cache(maxsize=1)
def engine_version():
    if not WORKER.exists():
        build_worker()
    libs = (COMPILER.parent / "lib").glob("*.py")
    return {"engine": sha(WORKER), "compiler": sha({p.name: sha(p) for p in [COMPILER, *libs]}),
            "staging": sha([sha(Path(__file__).with_name(k)) for k in ("compiler.py","layout.py")]),
            "runner": sha(Path(__file__)), "packages": sha(APPS / "package-lock.json")}


def run(f, code, condition=None, *, budget=500000, replicate=0, dry=False):
    condition = condition or NOMINAL
    x = f.inputs
    request = dict(scene=x.scene, input=x.hashes, locations=x.locations, change=x.change,
                   overlay=sha(f.overlay), source=sha(code), goal=sha(f.goal), condition=condition,
                   version=engine_version(), budget=budget, replicate=replicate, dry=dry)
    key = sha(request)
    cache = WORK / "physical" / key[:2] / key
    with LOCKS[int(key[:4], 16) % len(LOCKS)]:
        log = cache / "replay.json.gz"
        receipt = cache / "meta.json"
        if receipt.exists():
            meta = read(receipt)
            require(meta["request"] == request, "Cache signature mismatch")
            if meta.get("evidence"):
                require(log.exists() and sha(log) == meta["evidence"], "Changed replay evidence")
            return meta, log
        start = time.monotonic()
        with TemporaryDirectory(dir=WORK) as scratch:
            tmp = Path(scratch)
            meta = compile_at(f, code, tmp, condition)
            meta.update(key=key, request=request, compile_seconds=time.monotonic() - start)
            if meta["compiled"] and not dry:
                job = dict(scene=x.scene, folder=str(tmp / x.scene), budget=budget,
                           sink=str(tmp / "trace.gz"), condition=condition,
                           **{k: meta[k] for k in ("targets", "bundle", "height", "feeds")})
                write(tmp / "job.json", job)
                child = subprocess.run(["node", str(WORKER), str(tmp / "job.json")], cwd=ALG,
                                       env=env_for_worker(), capture_output=True, timeout=3600)
                if child.returncode:
                    raise RuntimeError(child.stderr.decode("utf-8", errors="replace")[-1500:])
                evidence = records(job["sink"])
                require(evidence["stage"] != "integrity", "Evidence integrity: "+str(evidence.get("error")))
                require(evidence["source"] == meta["source"] and
                        evidence["goal"] == meta["hashes"]["task-spec.json"], "Source mismatch")
                for k in ("stage", "status", "error", "ticks", "seconds", "program", "programAfter"):
                    if k in evidence:
                        meta[k] = evidence[k]
                write(log, Path(job["sink"]).read_bytes())
                meta["evidence"] = sha(log)
            write(receipt, meta)
            return meta, log
