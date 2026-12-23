"""One job = one process and a new physical world. Writes only into AC1_WORK.
Repeated invocations resume completed jobs with matching binaries and input hashes.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import gzip
import json
import random
import subprocess
import time

from common import BUDGET, FOCUS, HERE, IDS, WORK, canonical, digest, load, sha, write

VALID = ("O", "V1", "V2", "V3")
NEGATIVE = ("D1", "D2", "D3", "D4")
INJECT = ("F1", "F2")
FULL = VALID + NEGATIVE + INJECT
SCOPE = {**{name: FULL for name in ("B1", "B2", "M0", "M")},
         "M-A1": VALID + ("D1", "D2"), "M-A2": VALID + ("F1",),
         "M-A3": VALID + ("D4",), "B1+": FULL, "B2+": FULL}
ORDER = ["S02","S16","S17","S11","S18","S01","S12","S04","S10","S14","S05","S03",
         "S15","S06","S09","S07","S13","S08"]


def cli():
    a=argparse.ArgumentParser()
    a.add_argument("--batch",required=True)
    a.add_argument("--scenes",nargs="+",default=IDS,choices=IDS)
    a.add_argument("--methods",nargs="+",default=["M0"],choices=list(SCOPE))
    a.add_argument("--cases",nargs="+",default=["O"],choices=FULL)
    a.add_argument("--repetitions",nargs="+",default=[1,2,3],type=int)
    a.add_argument("--workers",type=int,default=4)
    a.add_argument("--bundle",default="replay")
    return a.parse_args()


def launch(args):
    if not args.batch.replace("-","").replace("_","").isalnum():
        raise ValueError("Invalid batch")
    folder=WORK/"runs"/args.batch
    folder.mkdir(parents=True,exist_ok=True)
    freeze=load(WORK/"freeze.json")
    binary=WORK/"bin"/(args.bundle+".mjs")
    clock=time.monotonic()
    binary_hash=digest(binary)
    mark=folder/"lock.json"
    sources=["actors.py","baseline.py","binding.py","candidates.py","common.py","freeze.py","recipes.py",
             "oracle.py","assemblies.py","protocol.json","run.py","test_oracle.py","build.mjs"]
    sources.extend(p.name for p in sorted(HERE.glob("*.ts")) if p.name in {
        "replay.ts","trace.ts","external.ts","guard.ts","handguard.ts","controllers.ts","faults.ts"})
    lock=dict(executable=binary_hash,freeze=digest(WORK/"freeze.json"),
              sources={f:digest(HERE.parents[1]/"dataset/workbench"/f if f=="protocol.json" else HERE/f) for f in sources},
              matrix=digest(WORK/"cases/reviewed.json"),cards=digest(WORK/"cases/cards.json"),
              bindings=digest(WORK/"cases/build-41.json"),external=digest(WORK/"external/build.json"),
              shuffle=20261214)
    if mark.exists() and load(mark)!=lock:
        raise ValueError("Controller or scene lock changed. Start a new named batch.")
    write(mark,lock)
    jobs=[]
    for rep in args.repetitions:
        for sid in ORDER:
            if sid not in args.scenes:continue
            for method in args.methods:
                for variant in args.cases:
                    if variant not in SCOPE[method]:continue
                    if sid not in FOCUS and (method not in ("M0","M") or variant!="O"):continue
                    name=f"{sid}-{variant}.{method}.{rep}"
                    d=dict(work=str(WORK),scene=sid,method=method,variant=variant,
                           budget=BUDGET[sid],digest=freeze["builds"][sid]["41"])
                    if variant!="O" or method!="M0":
                        from candidates import resolve
                        d.update(resolve(sid,variant,method))
                    if method.startswith("B"):
                        from baseline import baseline
                        d.update(baseline(sid,variant))
                    if "rejection" not in d or rep==1:jobs.append((name,d))
    random.Random(lock["shuffle"]).shuffle(jobs)
    print("Starting",args.batch,len(jobs),"trials with",args.workers,"workers",flush=True)

    def run(pair):
        name,plan=pair
        signature=sha(canonical(plan).encode())
        sink=folder/(name+".json.gz")
        card=folder/(name+".job.json")
        receipt=folder/(name+".receipt.json")
        if receipt.exists():
            r=load(receipt)
            if r.get("input")==signature and r["sha256"]==digest(sink):
                return name,"cached",r.get("ticks")
            raise ValueError("Existing result does not match "+name)
        start=time.monotonic()
        if plan.get("rejection"):
            raw=dict(scene=plan["scene"],variant=plan["variant"],method=plan["method"],
                     ticks=0,stage=plan["rejection"]["stage"],status="rejected",
                     error=plan["rejection"]["error"],build=plan.get("build"))
            sink.write_bytes(gzip.compress(canonical(raw).encode(),mtime=0))
            meta=dict(status="rejected",ticks=0,stage=raw["stage"])
        else:
            write(card,dict(**plan,sink=str(sink)))
            p=subprocess.run(["node",str(binary),str(card)],cwd=HERE,
                             capture_output=True,encoding="utf8",errors="replace",timeout=3600)
            if p.returncode!=0 or not sink.is_file():
                raise RuntimeError(name+" worker failed "+p.stderr[-1000:]+" "+p.stdout[-400:])
            meta=json.loads(p.stdout.strip().splitlines()[-1])
            if sha(gzip.decompress(sink.read_bytes()))!=meta["digest"]:
                raise ValueError("Report checksum failed: "+name)
        write(receipt,dict(**meta,sha256=digest(sink),input=signature,wall_s=round(time.monotonic()-start,3)))
        return name,meta["status"],meta.get("ticks")

    failures=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures={pool.submit(run,j):j[0] for j in jobs}
        for i,f in enumerate(concurrent.futures.as_completed(futures),1):
            try:
                n,status,ticks=f.result()
                print(i,n,status,ticks,round(time.monotonic()-clock,2),flush=True)
            except Exception as exc:
                failures.append((futures[f],str(exc)))
                print(failures[-1],flush=True)
    if failures:
        write(folder/"infra-errors.json",failures)
        raise SystemExit("One or more workers did not produce a report")


if __name__=="__main__":
    launch(cli())
