"""Drive the original Python frameworks with a table of hand-specified completion tokens.

These probes concern framework sequencing and arbitration handover, not physical correctness.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from common import HERE, WORK, write


def test_sequences():
    # Table columns: successful leaves from the previous decision and expected next leaves.
    return [
        ("serial",[[["load","index","weld","unload"]]],[
            ([],["load"]),([],["load"]),(["load"],["index"]),(["index"],["weld"]),
            (["weld"],["unload"]),(["unload"],[])]),
        ("fork",[[["feed"]],[["left","left2"],["right"]],[["leave"]]],[
            ([],["feed"]),(["feed"],["left","right"]),(["right"],["left"]),([],["left"]),
            (["left"],["left2"]),(["left2"],["leave"]),(["leave"],[])]),
        ("simultaneous",[[["x"],["y"],["z"]],[["join"]]],[
            ([],["x","y","z"]),(["z","x","y"],["join"]),(["join"],[])]),
        ("priority",[[["loadA","outA"],["loadB","outB"]]],[
            ([],["loadA","loadB"]),(["loadB","loadA"],["outA","outB"]),(["outA"],["outB"]),(["outB"],[])]),
        ("cancel-active",[[["drill"],["carry"]]],[
            ([],["drill","carry"]),([],["drill","carry"])])
    ]


def test(entry, method):
    title, recipe, states=entry
    file=WORK/"micro"/(title+".plan.json")
    phases=[[[dict(phase=i,lane=j,uid=name,name=name) for name in chain]
              for j,chain in enumerate(lanes)] for i,lanes in enumerate(recipe)]
    write(file,dict(phases=phases))
    script=HERE/"actors.py"
    child=subprocess.Popen([sys.executable,"-B","-X","utf8",str(script),method,str(file)],
                           stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                           encoding="utf8",text=True)
    rows=[]
    try:
        for completed,want in states:
            print(json.dumps({"complete":completed}),file=child.stdin,flush=True)
            line=child.stdout.readline()
            if not line:raise RuntimeError(child.stderr.read()[-700:])
            msg=json.loads(line)
            got=[i["uid"] for i in msg["active"]]
            rows.append(dict(complete=completed,expected=want,actual=got,finished=msg["finished"],
                             ok=want==got and msg["finished"]==(not want)))
    finally:
        _,err=child.communicate('{"close":true}\n',timeout=30)
        if child.returncode:raise RuntimeError(err[-700:])
    return dict(test=title,method=method,checks=rows,ok=all(x["ok"] for x in rows))


if __name__=="__main__":
    observations=[test(s,m) for s in test_sequences() for m in ("B1","B2")]
    write(WORK/"micro"/"open-loop.json",observations)
    print("Open-loop control streams",len(observations),"frames",sum(len(x["checks"]) for x in observations))
    if not all(x["ok"] for x in observations):raise SystemExit("Control mismatch")
