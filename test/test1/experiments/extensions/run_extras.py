"""Optional mapped comparisons. Retain their own trial IDs and denominators."""
import argparse
import concurrent.futures
import gzip
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

EXT=Path(__file__).resolve().parent
sys.path.insert(0,str(EXT.parent))
from common import WORK, HERE, BUDGET, SCENES, digest, write, bundle, load, sha, canonical
from candidates import compiler, order_subset, resolve
from baseline import baseline
from recipes import compile_recipes


def one_piece():
    root=WORK/"single"
    if (root/"policy.json").exists():return
    src=root/"S08"
    manifest=load(SCENES/"S08/scene.json")
    for name in ("process.py","task-spec.json","scene.json",manifest["model"]):
        (src/name).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(SCENES/"S08"/name,src/name)
    for tree in ("device","contracts"):
        shutil.copytree(SCENES/"S08"/tree,src/tree,dirs_exist_ok=True)
    source=src/"process.py"
    body=order_subset(src/"task-spec.json",source.read_text(encoding="utf8"),"S08",1)
    source.write_text(body,encoding="utf8",newline="\n")
    compiler().build(root,"S08",root)
    task=load(bundle(root,"S08"))["process"]["task"]
    write(root/"policy.json",{"phases":compile_recipes("S08","O",task,{"M01":1})})


def plan(name,v,method,rep):
    sid="S08" if name=="single" else name
    params=dict(scene=sid,budget=BUDGET[sid],variant=v,method=method,work=str(WORK))
    if name=="single":
        params.update(folder=str(WORK/"single"/"S08"),digest=digest(bundle(WORK/"single","S08")))
        if method.startswith("B"):
            path=WORK/"single/policy.json"
            params.update(policy=str(path),policyDigest=digest(path),backend=str(HERE/"actors.py"),python=sys.executable)
    elif method=="ST":
        params.update(resolve(sid,"V2","M0"))
    else:
        params.update(resolve(sid,v,"B2"))
        params.update(baseline(sid,v))
    if method=="B3-core":params["backend"]=str(EXT/"skiros.py")
    if method=="ST":params["st"]=str(EXT/("sort.st" if sid=="S01" else "indexed.st"))
    return params


def run(batch,jobs,workers):
    root=WORK/"runs"/batch
    root.mkdir(parents=True,exist_ok=True)
    exe=WORK/"bin/extras.mjs"
    lock={"exe":digest(exe),"base":digest(WORK/"freeze.json"),
          "source":{f.name:digest(f) for f in EXT.iterdir() if f.is_file() and f.suffix in [".ts",".st",".mjs",".py"]}}
    if (root/"lock.json").exists() and load(root/"lock.json")!=lock:raise RuntimeError("Use a fresh extensions batch")
    write(root/"lock.json",lock)
    def replay(j):
        name,v,m,rep=j
        p=plan(*j)
        tag=f"{name}-{v}.{m}.{rep}"
        sink=root/(tag+".json.gz")
        card=root/(tag+".job.json")
        meta=root/(tag+".receipt.json")
        if meta.exists() and load(meta)["sha256"]==digest(sink):return
        if "rejection" in p:
            if rep!=1:return
            report=dict(scene=p["scene"],variant=v,method=m,ticks=0,status="rejected",**p["rejection"])
            sink.write_bytes(gzip.compress(canonical(report).encode(),mtime=0))
        else:
            write(card,dict(**p,sink=str(sink)))
            env={**os.environ,"AC1_SKIROS":str(WORK/"skiros")}
            run=subprocess.run(["node",str(exe),str(card)],cwd=HERE,env=env,encoding="utf8",
                               errors="replace",capture_output=True,timeout=1200)
            if run.returncode:raise RuntimeError(run.stderr[-840:])
            report=json.loads(run.stdout.strip().splitlines()[-1])
        write(meta,dict(**report,input=sha(canonical(p).encode()),sha256=digest(sink)))
        print(tag,report["status"],report["ticks"],str(report.get("error",""))[:170],flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        list(executor.map(replay,jobs))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--probe",action="store_true")
    parser.add_argument("--batch",default="extra")
    parser.add_argument("--workers",type=int,default=2)
    args=parser.parse_args()
    one_piece()
    tasks=[]
    for n in range(1,2 if args.probe else 4):
        for scene in ["S08","S03"]:
            for v in (["O"] if args.probe else ["O","V1","V2","V3","D1","D2","D3","D4","F1","F2"]):
                tasks.append((scene,v,"B3-core",n))
        for v in (["O"] if args.probe else ["O","D4","F2"]):tasks.append(("single",v,"ST",n))
        for v in (["V2"] if args.probe else ["V2","F1","F2"]):tasks.append(("S01",v,"ST",n))
        if not args.probe:
            for m in ("B1","B2","M0","M"):tasks.append(("single","O",m,n))
    run(args.batch,tasks,args.workers)
