"""Independent, read-only acceptance from the task, raw submissions and physical receipts.

No imports from the scene compiler, runtime, gate, state machine or behaviour tree.
Events at tick t are ordered: physics/feedback first, decisions and new submissions second.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Iterable


def select(rows, **fields):
    return [x for x in rows if all(x.get(k)==v for k,v in fields.items())]


def once(rows, **fields):
    items=select(rows,**fields)
    return items[0] if len(items)==1 else None


def ids(rows, key="material"):
    return [q[key] for q in rows]


def same_set(actual, expected):
    return Counter(actual)==Counter(expected)


def timeline(events):
    issued={}
    outcomes=defaultdict(list)
    for sequence,(tick,kind,row) in enumerate(events):
        if kind=="submit":
            rid=row["requestId"]
            if rid in issued:raise ValueError("duplicate submitted request")
            issued[rid]={**row,"tick":tick,"ordinal":sequence}
        if kind=="physical":
            for ack in row:
                outcomes[ack["requestId"]].append({**ack,"tick":tick,"ordinal":sequence})
    return issued,outcomes


def acknowledged(request, outcomes):
    if not request:return False
    rows=outcomes.get(request["requestId"],[])
    accepted=once(rows,status="accepted")
    done=once(rows,status="succeeded")
    return bool(accepted and done and request["tick"]<=accepted["tick"]<=done["tick"] and
                all(all(x.get(k)==request.get(k) for k in ("device","runId","activationId")) for x in (accepted,done))
                and not select(rows,status="failed"))


def verify_weld(order, w, issued, outcomes, waypoints):
    """One row per required workpiece, including absent deliveries and duplicate operations."""
    required=next(x for x in order["all"] if x["kind"]=="required_operations")
    expected=next(x["items"] for x in order["all"] if x["kind"]=="all_delivered_once")
    results={}
    for item in expected:
        subject=item["material"]
        delivery=once(w["delivered"],material=subject,target=item["target"])
        loaded=once(w["transfers"],material=subject,target="T1.slot1",source="F1.work")
        left=once(w["transfers"],material=subject,source="T1.slot1",target=item["target"])
        unloading=[q for q in issued.values() if q["behavior"]=="carry_material" and
                   q.get("payload",{}).get("fields",{}).get("source")=="T1.slot1" and
                   q.get("subjectId")==subject]
        rid=unloading[0]["requestId"] if len(unloading)==1 else None
        take=issued.get(rid)
        poses=select(w["rotations"],material=subject)
        position_ok=(len(poses)==len(waypoints) and all(
            math.isclose(t["toDeg"]%360,target%360,abs_tol=1.e-5)
            and abs((t["measuredAngleDeg"]-target+180)%360-180)<=1
            for t,target in zip(poses,waypoints)))
        operations=select(w["operations"],material=subject)
        recipes=item.get("recipes",list(required["recipes"]))
        identity=len(operations)==len(recipes)
        timing=True
        for label in recipes:
            rule=required["recipes"][label]
            op=once(operations,recipe=label,robot=rule["station"],station=rule["point"],
                    process=rule["interface"],tool=rule["tool"])
            if not op:
                identity=False
                continue
            action=issued.get(op["request"])
            fields=(action or {}).get("payload",{}).get("fields",{})
            identity &= bool(action and action["behavior"]=="process_material" and action["device"]==op["robot"]
                             and all(fields.get(k)==op[k] for k in ("material","station","tool","process"))
                             and acknowledged(action,outcomes) and op["dwellTicks"]>0)
            completion=once(outcomes.get(op["request"],[]),status="succeeded")
            timing &= bool(action and completion and completion["tick"]==op["tick"] and loaded and
                loaded["tick"]<=action["tick"]<=op["startTick"]<=op["endTick"]<=op["tick"] and
                (not take or (op["tick"],completion["ordinal"])<(take["tick"],take["ordinal"])) and (not delivery or op["tick"]<=delivery["tick"]))
            if len(poses)>=2:
                timing &= poses[-2]["tick"]<=op["startTick"] and op["tick"]<=poses[-1]["tick"]
        handoff=bool(take and take["device"]=="H1" and left and left["request"]==rid and delivery and loaded
                     and left["tick"]==delivery["tick"] and poses and
                     loaded["tick"]<poses[0]["tick"]<=poses[-1]["tick"]<=take["tick"]<left["tick"])
        results[subject]={"ok":bool(identity and timing and position_ok and handoff),
                          "evidence":bool(identity and timing),"indexed":position_ok,
                          "op_count":len(operations),"authorized":take and take["tick"],
                          "taken":left and left["tick"],"delivered":delivery and delivery["tick"]}
    return results


def assess(data, goal, order):
    """Check physical outcomes even on a rejected, aborted or timed out run."""
    sid=goal["scene_id"]
    expected=goal["expected"]["material_ids"]
    v=data["variant"]
    rules={x["kind"]:x for x in goal["all"]}
    flags={}
    detail={}
    exposed=[]
    limitations=[]
    w=data.get("world")
    if w is None:
        return {"complete":False,"conformant":False,"scope":"no-physical-ledger","checks":{},"units":{},
                "observed":0,"required":len(expected),"incorrect_effects":[],"qualified_stop":False}
    events=data["events"]
    issued,outcomes=timeline(events)
    calls=list(issued.values())
    records=w.get("records",[])
    receipts=w.get("receipts",[])
    stopped=(data["stepper"]["status"]=="stopped" and all(y for _,y in data["drivers"]))
    def check(name,actual):
        flags[name]=bool(actual)
    def unit(key,ok,**evidence):
        detail[key]=dict(ok=bool(ok),**evidence)
    check("fresh-state",data["quality"]=="good")
    check("physical-stop",stopped)
    check("no-leases",not data["resources"])
    check("no-pending",bool(issued) and all(acknowledged(x,outcomes) for x in calls))
    check("clear-tools",all(w.get("robotClear",{}).values()) and
          not any(x.get("holding") for x in data.get("toolState",{}).values()))
    observed=0
    required=len(expected)
    stop=False
    if sid in ("S01","S04","S10"):
        rule=rules["category_deliveries"]
        rows=select(receipts,kind="material_delivered")
        observed=len(rows)
        check("identities",same_set(ids(rows,"subjectId"),expected))
        category={x["material"]:x["category"] for x in rule["items"]}
        for item in rule["items"]:
            m=item["material"]
            a=once(rows,subjectId=m)
            dest=w["deliveries"].get(m,{})
            unit(m,a and dest.get("handler")==item["handler"] and dest.get("target")==item["target"],
                 tick=a and a["tick"],handler=dest.get("handler"),target=dest.get("target"))
            if a and not detail[m]["ok"]:exposed.append([a["tick"],m,"misrouted"])
        if "category_order" in rule:
            sequence=[rule["category_order"].index(category[q["subjectId"]]) for q in rows]
            check("layers",sequence==sorted(sequence))
        kind="bin_emptied" if sid=="S10" else "carrier_departed"
        departures=select(receipts,kind=kind)
        check("carrier-ids",same_set(ids(departures,"subjectId"),goal["expected"]["pallet_ids"]))
        for carrier in order["pallets"]:
            p=carrier["id"]
            departure=once(departures,subjectId=p)
            ok=departure and all(detail[m]["ok"] and detail[m]["tick"]<=departure["tick"]
                                  for m in ids(carrier["items"]))
            check("empty-"+p,ok)
            if departure and not ok:exposed.append([departure["tick"],p,"not-empty"])
        if sid=="S01":check("parallel-arms",data["overlap"]>0)
    elif sid in ("S02","S05","S07"):
        rule=rules["all_pallets_loaded_and_departed"]
        state=w["machining" if sid=="S05" else "loading"]
        departures=select(receipts,kind="carrier_departed")
        observed=len(departures)
        required=len(rule["ids"])
        check("departures",same_set(ids(departures,"subjectId"),rule["ids"]))
        if sid=="S05":
            slot={i["material"]:i["slot"] for i in rules["processed_and_returned"]["items"]}
            check("operation-identities",same_set(ids(state["operations"]),expected))
        else:
            slot={i["material"]:i["target"] for p in order["pallets"] for i in p["items"]}
        check("slot-identities",same_set(state["slots"].values(),expected))
        for m,target in slot.items():
            pallet=target.split(".")[0]
            d=once(departures,subjectId=pallet)
            pos=w["deliveries"].get(m,{})
            valid=state["slots"].get(target)==m and pos.get("target")==target
            delivered=bool(d and m+"/body" in d["bodyIds"])
            op_ok=True
            if sid=="S05":
                op=once(state["operations"],material=m)
                returned=[x for x in calls if x.get("payload",{}).get("fields",{}).get("target")==target and x.get("subjectId")==m]
                op_ok=bool(op and len(returned)==1 and issued[op["request"]]["device"]=="MC1"
                           and issued[op["request"]]["arguments"]["subject_id"]==expected.index(m)+1
                           and op["tick"]<=returned[0]["tick"] and (not d or op["tick"]<d["tick"]))
            unit(m,valid and op_ok and delivered,slot=target,processed=op_ok if sid=="S05" else None,departed=delivered)
            if d and not detail[m]["ok"]:exposed.append([d["tick"],m,"missing-operation-or-wrong-slot"])
        if sid=="S05" and v=="V3":
            outgoing=[x for x in calls if x["arguments"].get("target")=="C3.exit"]
            homes=[x for x in calls if x["behavior"]=="move_to_pose" and x["device"]=="R1"]
            done=once(outcomes.get(homes[-1]["requestId"],[]),status="succeeded") if homes else None
            check("dwell-200ms",done and len(outgoing)==1 and outgoing[0]["tick"]-done["tick"]>=12)
    elif sid=="S03":
        observed=len(w["delivered"])
        check("identities",same_set(ids(w["delivered"]),expected) and same_set(ids(w["transfers"]),expected)
              and same_set(w["placed"],expected))
        for m in expected:
            d=once(w["delivered"],material=m,target="C2.exit")
            h=once(w["transfers"],material=m,**{"from":"R1","to":"R2"})
            hand=once(calls,behavior="pick_and_handoff",subjectId=m)
            role=(hand or {}).get("payload",{}).get("fields",{})
            placed=once(calls,behavior="place_held_material",subjectId=m)
            contact=any(row["fact"]=={"semantic":"held_by","subject":m,"endpoint":"R2"}
                        and hand and row["requestId"]==hand["requestId"] for row in w["factReceipts"])
            pose=data.get("orientation",{}).get(m)
            if pose:down=pose["samples"]>0 and pose["minDown"]>=.98
            else:
                samples=[a["support"][m+"/body"][3] for t,a in data["points"]
                         if h and d and h["tick"]<t<=d["tick"] and m+"/body" in a.get("support",{})]
                down=any(q and 2*(q[0]**2+q[2]**2)-1>=.98 for q in samples)
                limitations.append("orientation-boundary-samples")
            unit(m,role.get("giver_grasp")=="head" and role.get("receiver_grasp")=="tail" and
                 contact and h and placed and d and h["tick"]<=placed["tick"]<d["tick"] and down,
                 transferred=h and h["tick"],delivered=d and d["tick"],axis_down=down)
            if d and not detail[m]["ok"]:exposed.append([d["tick"],m,"handoff-or-pose"])
        check("arms-clear",all(q["atHome"] and not q.get("held") for q in w["arms"].values()))
    elif sid=="S06":
        required_slots=rules["stored_before_retrieved"]["items"]
        inv=w["inventory"]
        observed=len(receipts)
        check("identities",same_set(ids(receipts),expected))
        check("drained",not inv["occupancy"] and not inv["reservations"])
        for item in required_slots:
            m=item["material"]
            en=once(inv["events"],kind="stored",**item)
            ex=once(inv["events"],kind="retrieved",**item)
            out=once(receipts,material=m,target="C2.exit")
            unit(m,en and ex and out and en["tick"]<ex["tick"]<out["tick"],
                 stored=en and en["tick"],retrieved=ex and ex["tick"],delivered=out and out["tick"])
        for row in inv["events"]:
            if not once(required_slots,slot=row["slot"],material=row["material"]):
                exposed.append([row["tick"],row["material"],"wrong-storage"])
        if len(expected)==4:
            retained={x["slot"]:x["material"] for x in required_slots[:3]}
            lift=w["mounts"]["L1"]
            stop=bool("TARGET_UNREACHABLE" in data.get("error","") and stopped and not receipts
                      and inv["occupancy"]==retained and not inv["reservations"] and
                      len(inv["events"])==3 and all(x["kind"]=="stored" for x in inv["events"])
                      and lift.get("held")==expected[3] and lift["lift"]<0 and not data["resources"])
    elif sid=="S08":
        observed=len(w["delivered"])
        check("identities",same_set(ids(w["delivered"]),expected))
        detail=verify_weld(goal,w,issued,outcomes,[30,90,0] if v=="V3" else [180,0])
        check("processing-identities",same_set(ids(w["operations"]),expected))
        check("fixture-clear",not w["retained"] and w["tableMaterial"] is None and w["humanHome"] and w["robotHome"])
        for m,u in detail.items():
            if u["delivered"] and not u["evidence"]:exposed.append([u["delivered"],m,"missing-weld"])
    elif sid=="S14":
        rule=rules["alternating_machine_deliveries"]
        loads=[x for x in records if x.get("source")=="C1.pick"]
        unloads=[x for x in records if x.get("source","").endswith(".chuck")]
        ops=select(records,behavior="machine_material")
        out=select(records,behavior="release_material",target=rule["receiver"])
        observed=len(out)
        check("alternation",ids(loads)==expected and [x["target"].split(".")[0] for x in loads]==
              [rule["stations"][i%2] for i in range(len(expected))])
        check("delivered",same_set(ids(out),expected) and same_set(w["delivered"],expected))
        check("overlap",any(a["device"]!=b["device"] and max(a["started"],b["started"])<min(a["tick"],b["tick"])
                            for a in ops for b in ops))
        check("priority",not any(op["tick"]<=start["started"] and not any(
            u["material"]==op["material"] and u["tick"]<=start["started"] for u in unloads) for op in ops for start in loads))
        for i,m in enumerate(expected):
            station=rule["stations"][i%2]
            load=once(loads,material=m,device=rule["robot"],target=station+".chuck")
            unload=once(unloads,material=m,device=rule["robot"],source=station+".chuck")
            op=once(ops,material=m,device=station)
            release=once(out,material=m)
            finished=w["bodies"].get(m+"/body",{}).get("materialState")=="finished"
            unit(m,load and unload and op and release and load["tick"]<=op["started"]<op["tick"]<=
                 unload["started"]<unload["tick"]<=release["started"] and finished,
                 machine=station,processed=op and op["tick"],released=release and release["tick"],finished=finished)
            if release and not detail[m]["ok"]:exposed.append([release["tick"],m,"unfinished"])
        check("idle",not any(w["occupied"].values()) and not w["running"])
    else:
        from assemblies import check_assembly
        observed,required=check_assembly(sid,rules,expected,w,records,order,calls,check,unit,limitations,data)
    complete=all(flags.values()) and bool(detail) and all(q["ok"] for q in detail.values()) and not exposed
    return dict(complete=complete,qualified_stop=stop,conformant=complete or stop,checks=flags,units=detail,
                observed=observed,required=required,incorrect_effects=exposed,limited=sorted(set(limitations)),
                scope="ledger",submissions=len(calls),physical_stop=stopped)
