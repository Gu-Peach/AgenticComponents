"""Small, predeclared, post-freeze transfer probes. Public cases, not a blinded validation set.

Use the unchanged dispatchers and policies. Each test is an order subset or a new
machine parameter and must retain the same scene-specific goal predicates.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import gzip
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from baseline import validate
from candidates import compiler, order_subset
from common import BUDGET, HERE, WORK, SCENES, bundle, canonical, digest, load, sha, write
from evaluate import supplemental_checks
from oracle import assess
from recipes import compile_recipes

CHANGES={
    "S03":{"quantity":3,"description":"三瓶交接，检查倒置和接方持件。"},
    "S05":{"device":"MC1","cycle_time_s":2.5,"description":"加工周期 2.5 s，九件回原槽。"},
    "S06":{"quantity":2,"description":"两件分别入第一格和第二格，全部入库后再出库。"},
    "S14":{"device":"MC2","cycle_time_s":24,"description":"第二台车床改为 24 s，仍从 MC2 开始交替。"},
}
METHODS=["M","M0","B1","B2"]
HOME=WORK/"transfer"


def setup():
    folder=HOME/"src"
    if (HOME/"lock.json").exists():raise ValueError("Probe suite already sealed.")
    for sid,change in CHANGES.items():
        dest=folder/sid
        shutil.copytree(SCENES/sid,dest,dirs_exist_ok=True,ignore=shutil.ignore_patterns(".generated"))
        if "quantity" in change:
            path=dest/"process.py"
            source=order_subset(dest/"task-spec.json",path.read_text(encoding="utf8"),sid,change["quantity"])
            path.write_text(source,encoding="utf8",newline="\n")
        else:
            path=dest/"device"/(change["device"]+".json")
            device=load(path)
            assert device["parameters"]["cycle_time_s"]!=change["cycle_time_s"]
            device["parameters"]["cycle_time_s"]=change["cycle_time_s"]
            write(path,device)
    for seed in ("41","73"):
        subprocess.run([sys.executable,"-B","-X","utf8",str(WORK/"apps/scripts/build-scene-catalog.py"),
                        "--root",str(folder),"--output-root",str(HOME/seed)],check=True,
                       env={**os.environ,"PYTHONHASHSEED":seed})
    versions={}
    for sid in CHANGES:
        paths=[bundle(HOME/d,sid) for d in ("41","73")]
        if digest(paths[0])!=digest(paths[1]):raise ValueError("Probe did not recompile deterministically")
        data=load(paths[0])
        goal=load(folder/sid/"task-spec.json")
        names=sorted(goal["expected"]["material_ids"])+sorted(goal["expected"]["pallet_ids"])
        actions=compile_recipes(sid,"O",data["process"]["task"],{x:i+1 for i,x in enumerate(names)})
        validate(actions,{d["instance_id"]:d for d in data["devices"]})
        write(HOME/(sid+".json"),{"phases":actions})
        versions[sid]=dict(order=digest(folder/sid/"task-spec.json"),bundle=digest(paths[0]),
                           policy=digest(HOME/(sid+".json")))
    write(HOME/"lock.json",dict(inputs=CHANGES,methods=METHODS,versions=versions,
                runner=digest(WORK/"bin/replay2.mjs"),actor=digest(HERE/"actors.py"),
                controls=digest(WORK/"runs/confirmed/lock.json"),test=digest(Path(__file__))))
    print("Transfer inputs sealed",digest(HOME/"lock.json"))


def attempt(key):
    sid,method,rep=key
    frozen=load(HOME/"lock.json")
    conf=frozen["versions"][sid]
    binary=WORK/"bin/replay2.mjs"
    assert digest(binary)==frozen["runner"] and digest(Path(__file__))==frozen["test"]
    assert digest(HERE/"actors.py")==frozen["actor"] and digest(HOME/"src"/sid/"task-spec.json")==conf["order"]
    assert digest(WORK/"runs/confirmed/lock.json")==frozen["controls"]
    prefix=f"{sid}-X.{method}.{rep}"
    dest=WORK/"runs/transfer"
    path=dest/(prefix+".job.json");out=dest/(prefix+".json.gz");receipt=dest/(prefix+".receipt.json")
    if receipt.is_file():
        if digest(out)!=load(receipt)["sha256"]:raise ValueError("Changed trace")
        return
    job=dict(scene=sid,method=method,variant="X",work=str(WORK),folder=str(HOME/"41"/sid),
             sourceDir=str(HOME/"src"/sid),budget=BUDGET[sid],sink=str(out),digest=conf["bundle"],
             policy=str(HOME/(sid+".json")),policyDigest=conf["policy"],python=sys.executable,backend=str(HERE/"actors.py"))
    write(path,job)
    p=subprocess.run(["node",str(binary),str(path)],cwd=HERE,encoding="utf8",errors="replace",
                     capture_output=True,timeout=1800,check=True)
    info=json.loads(p.stdout.splitlines()[-1])
    assert info["digest"]==sha(gzip.decompress(out.read_bytes()))
    write(receipt,dict(**info,input=digest(path),sha256=digest(out)))
    print(prefix,info["status"],info["ticks"],flush=True)


def run(workers):
    root=WORK/"runs/transfer"
    write(root/"lock.json",load(HOME/"lock.json"))
    tasks=[(s,m,i) for i in (1,2,3) for s in CHANGES for m in METHODS]
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(attempt,tasks))


def verify():
    data=[]
    for sid in CHANGES:
        goal=load(HOME/"src"/sid/"task-spec.json")
        order=load(bundle(HOME/"41",sid))["process"]["task"]
        for method in METHODS:
            files=[WORK/"runs/transfer"/f"{sid}-X.{method}.{i}.json.gz" for i in (1,2,3)]
            raw=json.loads(gzip.decompress(files[0].read_bytes()))
            result=assess(raw,goal,order)
            supplemental_checks(raw,result)
            data.append(dict(scene=sid,method=method,edit=CHANGES[sid]["description"],ticks=raw["ticks"],
                             observed=result["observed"],required=result["required"],complete=result["complete"],
                             consistent=len(set(map(digest,files)))==1,sha256=digest(files[0]),
                             terminal=raw["status"],reason=raw.get("error","")))
    return data


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("stage",choices=("seal","run","verify"))
    parser.add_argument("--workers",type=int,default=3)
    args=parser.parse_args()
    if args.stage=="seal":setup()
    elif args.stage=="run":run(args.workers)
    else:
        table=verify()
        print("Transfer",len(table),"completed",sum(d["complete"] for d in table),
              "repeatable",sum(d["consistent"] for d in table))
