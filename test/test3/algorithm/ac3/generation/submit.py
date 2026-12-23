"""Deterministic lowering of a model submission and immutable first-attempt records."""
from __future__ import annotations

import ast
import textwrap
import time
from collections import Counter

from ac3.core import sha, read, write, require
from .catalog import extract, tree_from_answer, map_actions
from .prompts import generation_messages
from .tree import emit, assign_ids
from .model import ask

GROUPS = ("B0","B1","B3","M","A1","A2")   # B2 pairs B1's exact first submission with R1


def model_input(x, method):
    head, _, cat, loops = extract(x)
    return generation_messages(x,head,cat,loops,method)


def body_source(x, head, answer):
    text=answer["body"]
    require(isinstance(text,str) and text.strip(), "Missing control body")
    # Every method receives the identical production declaration. No executable Python.
    header=emit(x.scene,head,dict(kind="seq",id="header_only",children=[])).splitlines()[0]
    return header+"\n"+textwrap.indent(textwrap.dedent(text.strip("\n")).rstrip(),"    ")+"\n"


def store_plan(x, folder, body, head):
    code=emit(x.scene,head,body)
    require(code==emit(x.scene,head,body), "Non-deterministic source emitter")
    bindings=map_actions(x,body)
    for name,value in zip(("actions","bindings","trace-map"),bindings):
        write(folder/(name+".json"),value)
    write(folder/"tree.json",body)
    write(folder/"production.json",head)
    return code


def generate(x, method, trial, folder, *, allow_model=False):
    start=time.monotonic()
    require(method in GROUPS, "Unknown generation method")
    key=sha(x.raw())
    file=folder/"initial.json"
    if file.exists():
        record=read(file)
        require((record["input"],record["method"],record["trial"])==(key,method,trial),
                "Inputs have changed for previously generated program")
        if record.get("source"):
            require(sha(folder/"process.py")==record["source"],"Changed first submission")
        return record
    result=dict(case=x.id,method=method,trial=trial,input=key,calls=0,tokens=0)
    if x.blocked:
        result.update(status="blocked",reasons=x.blocked)
    else:
        head,default,catalog,loops=extract(x)
        if method in ("M","A1","A2","B0"):
            write(folder/"candidates.json",catalog)
        if method=="B0":
            code=store_plan(x,folder,assign_ids(default),head)
        else:
            require(allow_model, "Real-model methods need explicit --online")
            messages=generation_messages(x,head,catalog,loops,method)
            tag=f"{x.id}/{method}/{trial}/initial"
            rec=ask(tag,messages,folder/"model",limit=32768)
            result.update(calls=len(list((folder/"model").glob("attempt-*.json"))),
                          tokens=rec["usage"].get("total_tokens",0), request=rec["n"],
                          model=rec["model"],prompt=rec["digest"],model_seconds=rec["seconds"])
            try:
                answer=rec["parsed"]
                if method in ("B1","A2"):
                    code=body_source(x,head,answer)
                else:
                    tree=tree_from_answer(x,answer,catalog,loops,method)
                    code=store_plan(x,folder,tree,head)
            except (SyntaxError, IndexError, TypeError, KeyError, ValueError, AttributeError, RecursionError) as e:
                result.update(status="invalid_output",error=f"{type(e).__name__}: {e}"[:450])
                code=None
        if code:
            write(folder/"process.py",code)
            result.update(status="generated",source=sha(code))
    result["seconds"]=round(time.monotonic()-start,4)
    write(file,result)
    return result
