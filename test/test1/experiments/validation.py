"""Re-run the baseline on specific later inputs or evaluate M on all non-paired orders."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path

import run
from common import APPS, FOCUS, IDS, HERE, WORK, SNAP, digest, load, write


def compare_scene_build():
    # Blank output root, frozen geometry, identical experiment code. Only two workbench modules change.
    stage=WORK/"current-S16"
    modules=["src/domain/runtime/compileLayerPackaging.ts","src/runtime/assembly/LayerPackagingRuntime.ts"]
    delta={}
    for path in modules:
        delta[path]={"snapshot":digest(SNAP/path),"workingCopy":digest(APPS/path)}
    if (stage/"versions.json").exists():
        if load(stage/"versions.json")!=delta:raise RuntimeError("Use a fresh comparison for changed sources")
    else:
        shutil.copytree(SNAP/"src",stage/"apps/src")
        for file in modules:shutil.copyfile(APPS/file,stage/"apps"/file)
        write(stage/"versions.json",delta)
    subprocess.run(["node",str(HERE/"build.mjs"),"replay2"],
                   env={**os.environ,"AC1_WORK":str(stage)},check=True)
    shutil.copyfile(stage/"bin/replay2.mjs",WORK/"bin/drift16.mjs")


def options(batch,scenes,method,binary,workers):
    return argparse.Namespace(batch=batch,workers=workers,bundle=binary,scenes=scenes,methods=method,
                              cases=["O"],repetitions=[1,2,3])


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("kind",choices=("drift","whole","restore"))
    parser.add_argument("--workers",type=int,default=3)
    opt=parser.parse_args()
    if opt.kind=="drift":
        compare_scene_build()
        run.launch(options("followup",["S16"],["M0"],"drift16",opt.workers))
    if opt.kind=="whole":
        # The deep case matrix is still restricted to six scenes. This extension checks the
        # unmodified remaining orders with the same M gate (no invented rules).
        run.FOCUS=tuple(IDS)
        run.launch(options("completeM",[s for s in IDS if s not in FOCUS],["M"],"replay2",opt.workers))
    if opt.kind=="restore":
        job=options("post",FOCUS,["M","M0","B1","B2"],"replay2",opt.workers)
        job.repetitions=[1]
        run.launch(job)
