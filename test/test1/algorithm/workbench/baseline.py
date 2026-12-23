"""Offline checks written for the two external controllers, using the common published device API."""
from __future__ import annotations

import os
import sys
import subprocess
from itertools import chain

from common import FOCUS, HERE, WORK, bundle, canonical, digest, load, sha, write
from recipes import compile_recipes


def validate(phases, devices):
    locations={loc for d in devices.values() for loc in d.get("locations",{})}
    for row in chain.from_iterable(chain.from_iterable(phases)):
        if "delay_ms" in row:continue
        machine=devices[row["device"]]
        specs=machine["contract"]["transport_behaviors"]
        target=next(s for s in specs if s["behavior_id"]==row["behavior"])
        args=row["arguments"]
        fields=target["arguments_schema"]
        def enforce(cond,reason,stage="binding"):
            if not cond:raise ValueError(stage,row["name"]+": "+reason)
        for name,field in fields.items():
            enforce(name in args or not field.get("required"),"required "+name,"shape")
            if name not in args:continue
            if field.get("unit","1")!="1":
                enforce(isinstance(args[name],dict) and type(args[name]["value"]) in (float,int),
                        "numeric quantity "+name,"shape")
                enforce(args[name]["unit"]==field["unit"],"unit "+name)
            if field["type"]=="integer":
                enforce(type(args[name])==int,"integer "+name,"shape")
        enforce(set(args)<=set(fields),"unexpected argument","shape")
        if not row.get("payload"):continue
        label=row["payload"]["binding"]
        params=row["payload"]["fields"]
        enforce(label==row["device"]+"."+row["behavior"],"wrong instance payload binding")
        shape=machine["command_payloads"][label]
        missing=set(shape["fields"])-set(params)
        enforce(not missing,"missing "+",".join(sorted(missing)),"shape")
        enforce(set(params)<=set(shape["fields"])|set(shape.get("optional_fields",{})),"unknown field","shape")
        for key,kind in shape["fields"].items():
            val=params[key]
            if kind=="location_ref":enforce(val in locations,"unknown endpoint "+val)
            elif kind=="material_ref":enforce(val in devices,"unknown workpiece "+val)
            elif kind=="robot_ref":enforce(val in devices and devices[val]["contract"]["device_type"]=="robot_arm",
                                           "invalid receiver "+val)
            elif kind in ("process_interface_ref","tool_interface_ref"):
                owner=devices[params["material"]] if kind=="process_interface_ref" else machine
                enforce(sum(1 for x in owner["contract"]["interfaces"] if x.get("interface_id")==val)==1,
                        "unknown interface "+val)
        if "receiver_grasp" in params:
            enforce(params["receiver_grasp"]!=params["giver_grasp"],"grasp frames coincide")


def render(case):
    sid,v=case.split("-")
    folder=(WORK/"cases"/case/"full/41" if v.startswith("V") else WORK/"41")
    physical=load(bundle(folder,sid))
    task=physical["process"]["task"]
    devices={x["instance_id"]:x for x in physical["devices"]}
    subjects=sorted([i["material"] for i in task["jobs"]] +
                    [x["material"] for p in task["pallets"] for x in p["items"]])
    subjects+=sorted(x["id"] for x in task["pallets"])
    phases=compile_recipes(sid,v,task,{m:i+1 for i,m in enumerate(subjects)})
    policy={"phases":phases,"task_sha":sha(canonical(task).encode())}
    try:
        validate(phases,devices)
    except ValueError as error:
        if len(error.args)!=2:raise
        policy["rejection"]=dict(stage=error.args[0],error=error.args[1])
    return policy


def baseline(sid,v):
    item=WORK/"external"/f"{sid}-{v}.json"
    policy=load(item)
    if "rejection" in policy:
        return dict(rejection=policy["rejection"],build="external-typed")
    return dict(policy=str(item),policyDigest=digest(item),python=sys.executable,
                backend=str(HERE/"actors.py"))


if __name__=="__main__":
    if len(sys.argv)>1:
        for key in load(WORK/"cases/cards.json"):
            write(WORK/("baseline-"+sys.argv[1])/(key+".json"),render(key))
    else:
        for seed in ("41","73"):
            subprocess.run([sys.executable,"-B","-X","utf8",str(__file__),seed],
                           env={**os.environ,"PYTHONHASHSEED":seed},check=True)
        checks={}
        for key in load(WORK/"cases/cards.json"):
            a,b=(WORK/("baseline-"+s)/(key+".json") for s in ("41","73"))
            if digest(a)!=digest(b):raise ValueError("Baseline preparation drift "+key)
            policy=load(a)
            write(WORK/"external"/a.name,policy)
            if policy.get("rejection"):print(key,policy["rejection"])
            checks[key]={"41":digest(a),"73":digest(b),"rejection":policy.get("rejection")}
        write(WORK/"external/build.json",checks)
