"""Transform individual inputs from the frozen parent; never execute process.py.

CLI generation and the two compiler processes use the same sources. The caller
keeps the originals in .work/apps. Matching is by exact step ID, not text offsets.
"""
from __future__ import annotations

import argparse
import ast
import copy
import difflib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from common import FOCUS, HERE, SCENES, SEEDS, SNAP, WORK, bundle, canonical, digest, load, sha, write

PACK = WORK / "cases"
RENAME = dict(S01="R1_pick_place", S03="head_to_tail_handoff", S05="machine_workpiece",
              S06="inbound_rail_to_dock", S08="index_to_robot", S14="unload_MC2")
MOVE = dict(S01=("C4_release","C4_transport"), S03=("place_head_down","head_to_tail_handoff"),
            S05=("machine_workpiece","load_machine"), S06=("load_inbound_lift","infeed_to_exit"),
            S14=("unload_MC2","machine_MC2"))
OMIT = dict(S03="deliver_bottle", S05="machine_workpiece", S08="weld_and_retreat", S14="deliver_MC1")
NUM = {("S01","V2"):12,("S03","V2"):2,("S06","V2"):1,("S06","V3"):3,
       ("S08","V2"):2,("S14","V2"):4}
CONFIG = {("S01","V3"):("C4","speed_mps",.20,.18),("S03","V3"):("C2","speed_mps",.15,.12),
          ("S05","V2"):("MC1","cycle_time_s",2,3),("S14","V3"):("MC1","cycle_time_s",20,22)}
EDITS = {
    ("S01","D1"):("R1_pick_place", "material=gray.material, ", ""),
    ("S01","D2"):("R1_pick_place", "payload('R1.pick_and_place'", "payload('R2.pick_and_place'"),
    ("S03","D1"):("head_to_tail_handoff", "receiver=R2,", ""),
    ("S03","D2"):("head_to_tail_handoff", "receiver_grasp='tail'", "receiver_grasp='head'"),
    ("S05","D1"):("machine_workpiece", ", subject_id=subject_id(item.material)", ""),
    ("S05","D2"):("load_machine", "target=MC1.work", "target='MC1.absent'"),
    ("S06","D1"):("inbound_lift_to_dock","quantity(0.54, 'm')","quantity(0.54, 's')"),
    ("S06","D2"):("store_material","target=job.slot","target='STORE.slot99'"),
    ("S08","D1"):("index_to_robot","180, '°'","180, 'rad'"),
    ("S08","D2"):("weld_and_retreat","tool='torch'","tool='absent'"),
    ("S08","D3"):("index_to_robot","180, '°'","0, '°'"),
    ("S14","D1"):("machine_MC2", ", subject_id=subject_id(job.material)", ""),
    ("S14","D2"):("load_MC2","target=job.station","target='MC2.absent'"),
}


def once(text, old, new):
    if text.count(old)!=1:
        raise ValueError("Ambiguous or missing edit token: " + old)
    return text.replace(old,new,1)


def span(text,name):
    matches=[n for n in ast.walk(ast.parse(text)) if isinstance(n,ast.Call) and
             isinstance(n.func,ast.Name) and n.func.id=="invoke" and n.args[0].value==name]
    if len(matches)!=1:
        raise ValueError("Expected one static invocation of " + name)
    n=matches[0]
    return n.lineno-1,n.end_lineno


def edit_step(text,name,fn):
    start,end=span(text,name)
    lines=text.splitlines(keepends=True)
    return "".join(lines[:start])+fn("".join(lines[start:end]))+"".join(lines[end:])


def order_subset(path, source, sid, n):
    goal=load(path)
    expected=goal["expected"]
    ids=expected["material_ids"][:n]
    expected.update(material_count=n,material_ids=ids)
    if sid=="S01":
        source=once(source,"count=3","count=1")
        expected.update(pallet_ids=["P01"],pallet_count=1)
    else:
        jobs=next(k.value for k in ast.walk(ast.parse(source)) if isinstance(k,ast.keyword) and k.arg=="jobs")
        lines=source.splitlines(keepends=True)
        del lines[jobs.elts[n].lineno-1:jobs.elts[-1].end_lineno]
        source="".join(lines)
    for req in goal["all"]:
        if "items" in req:
            req["items"]=[x for x in req["items"] if x["material"] in ids]
        if sid=="S01" and req["kind"]=="all_pallets_empty_and_exited":
            req["ids"]=["P01"]
    goal["description"]=f"独立子订单 {sid}，取原订单前 {n} 件，执行原有工艺与交付约束。"
    write(path,goal)
    return source


def mutate(folder,sid,v):
    src=folder/"process.py"
    body=src.read_text(encoding="utf-8-sig")
    old=body
    pair=sid,v
    if v=="V1":
        label=RENAME[sid]
        body=once(body,repr(label),repr(label+"_renamed"))
    elif pair in NUM:
        body=order_subset(folder/"task-spec.json",body,sid,NUM[pair])
    elif pair in CONFIG:
        dev,key,expected,new=CONFIG[pair]
        f=folder/"device"/(dev+".json")
        device=load(f)
        if device["parameters"][key]!=expected:
            raise ValueError("Configuration baseline drift")
        device["parameters"][key]=new
        write(f,device)
    elif pair==("S05","V3"):
        body=edit_step(body,"index_to_exit",lambda s: " "*(len(s)-len(s.lstrip()))+
                       "delay('dwell_before_departure', milliseconds(200))\n"+s)
    elif pair==("S08","V3"):
        f=folder/"device/T1.json"
        device=load(f)
        device["model"]["indexing_policy"].update(process_deg=90,stations_deg=[0,30,90])
        write(f,device)
        body=edit_step(body,"index_to_robot",lambda s:
                       s.replace("index_to_robot","index_mid").replace("180,","30,")+s.replace("180,","90,"))
    elif pair in EDITS:
        name,before,after=EDITS[pair]
        body=edit_step(body,name,lambda s:once(s,before,after))
    elif v=="D3":
        name,other=MOVE[sid]
        i,j=span(body,name)
        k,_=span(body,other)
        if k>=i:raise ValueError("Changed parent ordering")
        lines=body.splitlines(keepends=True)
        body="".join(lines[:k]+lines[i:j]+lines[k:i]+lines[j:])
    elif v=="D4" and sid=="S01":
        lines=body.splitlines(keepends=True)
        start=next(i for i,t in enumerate(lines) if "with repeat('brown_items'" in t)
        end,_=span(body,"mainline_to_exit")
        body=once("".join(lines[:start]+lines[end:]),"par('sort_pallet', join='all')","seq('sort_pallet')")
    elif v=="D4" and sid=="S06":
        # Mutate only the target of the first inbound job, not its outbound reference or physical height.
        for k in range(1,5):
            field=f"'slot': 'STORE.slot{k}'"
            body=once(body,field,field+f", 'put_slot': 'STORE.slot{max(k,2)}'")
        body=once(body,"target=job.slot","target=job.put_slot")
    elif v=="D4":
        body=edit_step(body,OMIT[sid],lambda s:"")
    else:
        raise ValueError(pair)
    if body!=old:
        ast.parse(body)
        src.write_text(body,encoding="utf8",newline="\n")


def generate():
    PACK.mkdir(parents=True,exist_ok=True)
    matrix=load(HERE.parents[1]/"dataset/workbench/实验用例矩阵.json")
    cards={}
    for scene in matrix["scenes"]:
        sid=scene["id"]
        source=SCENES/sid
        for item in scene["candidates"]:
            case=item["case_id"]
            v=case.split("-")[-1]
            data=dict(item)
            data["patches"]={}
            data["goal"]=digest(source/"task-spec.json")
            if v not in ("O","F1","F2"):
                folder=PACK/case/"src"/sid
                folder.mkdir(parents=True,exist_ok=True)
                manifest=load(source/"scene.json")
                # Only isolated case copies are edited. Never follow scene symlinks.
                for name in ["scene.json","task-spec.json","process.py",manifest["model"]]:
                    file=folder/name
                    file.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(source/name,file)
                for sub in ("contracts","device"):
                    shutil.copytree(source/sub,folder/sub,dirs_exist_ok=True)
                mutate(folder,sid,v)
                data["goal"]=digest(folder/"task-spec.json")
                if v.startswith("D") and data["goal"]!=digest(source/"task-spec.json"):
                    raise RuntimeError("Task drift "+case)
                for file in [folder/"process.py",folder/"task-spec.json",*sorted((folder/"device").glob("*.json"))]:
                    name=file.relative_to(folder).as_posix()
                    if digest(source/name)==digest(file):continue
                    left=(source/name).read_text(encoding="utf-8-sig")
                    right=file.read_text(encoding="utf-8-sig")
                    data["patches"][name]={"sha256":digest(file),"diff":"".join(difflib.unified_diff(
                        left.splitlines(True),right.splitlines(True),"O/"+name,case+"/"+name,n=2))}
                if not data["patches"]:raise RuntimeError("No intervention "+case)
            cards[case]=data
    if len(cards)!=60:raise RuntimeError("Expected sixty cases")
    write(PACK/"cards.json",cards)
    write(PACK/"reviewed.json",matrix)


def compiler():
    spec=importlib.util.spec_from_file_location("catalog",SNAP/"scripts/build-scene-catalog.py")
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def compile_all(seed):
    from binding import without_domain_binding
    mod=compiler()
    full=mod.validate_inputs
    weak=without_domain_binding(SNAP)
    builds={}
    for case in load(PACK/"cards.json"):
        sid,v=case.split("-")
        if v in ("F1","F2"):continue
        for profile in ("full","typed"):
            if v=="O" and profile=="full":continue
            if profile=="typed" and v not in ("O","V1","V2","V3","D1","D2"):continue
            mod.validate_inputs=full if profile=="full" else weak
            root=SCENES if v=="O" else PACK/case/"src"
            out=PACK/case/profile/seed
            key=case+"."+profile
            source=(root/sid/"process.py").read_text(encoding="utf-8-sig")
            stage="syntax"
            try:
                mod.SceneParser(source,"process.py").compile()
                stage="binding"
                mod.build(root,sid,out)
                f=bundle(out,sid)
                builds[key]=dict(sha256=digest(f),process=sha(canonical(load(f)["process"]).encode()))
            except (ValueError,SyntaxError) as exc:
                if str(exc) in ("Payload fields differ","Behavior arguments differ"):
                    stage="shape"
                builds[key]=dict(rejection={"stage":stage,"error":str(exc)})
    write(PACK/("build-"+seed+".json"),builds)


def resolve(sid,v,method):
    case=sid+"-"+v
    base=load(WORK/"freeze.json")["builds"][sid][SEEDS[0]]
    external=method.startswith("B")
    if (v in ("O","F1","F2") and method!="M-A1") or (external and v.startswith("D")):
        return {"digest":base}
    profile="typed" if method=="M-A1" else "full"
    item=load(PACK/"build-41.json")[case+"."+profile]
    if "rejection" in item:
        return dict(rejection=item["rejection"],build=profile)
    return dict(folder=str(PACK/case/profile/"41"/sid),sourceDir=str((SCENES if v=="O" else PACK/case/"src")/sid),
                digest=item["sha256"],build=profile)


if __name__=="__main__":
    if len(sys.argv)>1:
        compile_all(sys.argv[1])
    else:
        generate()
        for seed in SEEDS:
            subprocess.run([sys.executable,"-B","-X","utf8",str(Path(__file__).resolve()),seed],
                           env={**os.environ,"PYTHONHASHSEED":seed},check=True)
        a,b=[load(PACK/("build-"+seed+".json")) for seed in SEEDS]
        if canonical(a)!=canonical(b):
            raise RuntimeError("Non-repeatable candidate compilation")
        print("Paired compiler outcomes",len(a),"accepted",sum("sha256" in v for v in a.values()))
