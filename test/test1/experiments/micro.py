"""Table-driven source and protocol checks for control constructs missing from S01-S18."""
from __future__ import annotations

import os
import shutil
import subprocess
import textwrap

from candidates import compiler
from common import HERE, SCENES, WORK, bundle, load, write


def samples():
    for count in (0,1,10000,10001):
        yield "repeat-"+str(count), f"with repeat('loop', count={count}):\n    delay('pause', milliseconds(0))",(
            {"status":"succeeded","bodies":count} if count<=10000 else "rejected")
    yield "zero-invalid-body", "with repeat('loop',count=0):\n    invoke('unknown', Rogue, 'undefined')","rejected"
    yield "empty-selection", ("with repeat('loop',over=select(task.jobs,material='none'),bind='it',limit=4):\n"
                              "    delay('pause',milliseconds(0))"),"rejected"
    yield "over-collection", ("with repeat('loop',over=task.jobs,bind='it',limit=1):\n"
                               "    delay('pause',milliseconds(0))"),"rejected"
    for name,quantity,tick in (("zero","milliseconds(0)",0), ("fraction","milliseconds(1)",1),
                               ("one","seconds(0.016666666666666666)",1), ("two","milliseconds(17)",2),
                               ("200ms","milliseconds(200)",12)):
        yield "delay-"+name, "delay('d',"+quantity+")",{"status":"succeeded","at":tick}
    yield "explicit-failure","fail('reject','planned')",{"status":"failed","code":"planned"}
    for mode in ("ordered","exclusive"):
        for a,b in [(True,True),(False,True),(False,False)]:
            code=f"""with branch('choice',mode='{mode}',timeout=seconds(1)):
    with case({a}):
        delay('first',milliseconds(0))
    with case({b}):
        delay('second',milliseconds(0))
    with otherwise():
        delay('fallback',milliseconds(0))"""
            want=({"status":"failed"} if a and b and mode=="exclusive" else
                  {"status":"succeeded","selected":"first" if a else "second" if b else "fallback"})
            yield f"branch-{mode}-{int(a)}{int(b)}",code,want


def main():
    target=WORK/"micro"
    root=target/"src"
    shutil.copytree(SCENES/"S08",root/"S08",dirs_exist_ok=True,ignore=shutil.ignore_patterns(".generated"))
    main_source=(SCENES/"S08/process.py").read_text(encoding="utf8")
    opening=main_source.split("    with repeat(")[0]
    rows=[]
    build=compiler().build
    for name,text,expected in samples():
        (root/"S08/process.py").write_text(opening+textwrap.indent(text,"    ")+"\n",encoding="utf8")
        row=dict(id=name,program=text,expected=expected)
        try:
            build(root,"S08",target/"compiled")
            row.update(stage="accepted",root=load(bundle(target/"compiled","S08"))["process"]["body"])
        except (SyntaxError,ValueError) as exc:
            row.update(stage="rejected",diagnostic=str(exc))
        rows.append(row)
    write(target/"source.json",rows)
    subprocess.run(["node",str(HERE/"build.mjs"),"micro"],check=True)
    subprocess.run(["node",str(WORK/"bin/micro.mjs"),str(target/"source.json"),str(target/"results.json")],check=True)
    out=load(target/"results.json")
    if any(not q["pass"] for q in out):raise SystemExit("Review nonconforming micro cases")


if __name__=="__main__":main()
