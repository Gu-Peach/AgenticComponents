"""Ledger checks for multi-station, bulk and assembly scenes, isolated from the control methods."""
from __future__ import annotations

from collections import Counter
from itertools import chain
from math import dist

from oracle import ids, once, same_set, select


def check_assembly(sid,rules,expected,w,rows,order,calls,check,unit,limits,data):
    if sid=="S09":
        layers=rules["ordered_assembly"]["layers"]
        seq=[(x.get("material"),x.get("target"),x["device"]) for x in rows
             if x["behavior"] in ("carry_material","pick_and_place") and x.get("target","").startswith("Bench.")]
        check("order",seq==[(x["material"],x["target"],x["handler"]) for x in layers])
        for x in layers:
            unit(x["material"],seq.count((x["material"],x["target"],x["handler"]))==1)
        tool=rules["tool_cycle"]
        gear=once(w["operations"],material=tool["material"],tool=tool["tool"],interface=tool["interface"])
        grab=once(rows,device=tool["robot"],behavior="grip",material=tool["tool"])
        release=once(rows,device=tool["robot"],behavior="release",material=tool["tool"],target=tool["rack"])
        output=rules["assembly_delivered"]
        done=select(rows,material=output["material"],target=output["target"])
        check("tool-cycle",grab and gear and release and w["toolParked"] and gear["dwellTicks"]>0 and
              grab["tick"]<gear["tick"]<release["tick"] and len(done)==1 and release["tick"]<done[0]["tick"])
        check("concurrent-supply",w["overlapTicks"]>0)
        check("assembly",w["assembled"] and len(done)==output["count"])
        return len(done),output["count"]
    if sid in ("S11","S12"):
        recipe=rules["complete_assemblies"]
        deliveries=select(rows,behavior="release_material",station=recipe["receiver"])
        check("membership",same_set(chain.from_iterable(r["members"] for r in deliveries),expected))
        for group in recipe["sets"]:
            result=once(deliveries,members=group)
            off=once(rows,device=recipe["handler"],station=recipe["unload_station"],members=group)
            valid=bool(result and off and off["tick"]<=result["started"])
            installs=recipe.get("installation") or [
                dict(actor=recipe["operator"],part=i,station=recipe["assembly_station"]) for i in range(len(group))]
            times=[]
            for i,x in enumerate(installs):
                m=group[x["part"]]
                add=once(rows,material=m,device=x["actor"],station=x["station"])
                valid &= bool(add and off and add["sector"]==off["sector"] and add["tick"]<off["tick"])
                if add:times.append(add["tick"])
                if "feeds" in recipe:
                    feed=once(recipe["feeds"],part=x["part"])
                    arrival=once(rows,material=m,source=feed["source"],station=x["pickup"])
                    valid &= bool(add and arrival and arrival["tick"]<=add["started"] and add["members"]==group[:i+1])
            valid &= times==sorted(times)
            for op in recipe["operations"]:
                weld=once(rows,behavior="process_material",station=op["station"],device=op["robot"],
                          material=group[op["part"]],tool=op["tool"],point=op["point"])
                valid &= bool(off and weld and times and times[-1]<=weld["started"] and weld["dwellTicks"]>0 and
                              weld["tick"]<=off["started"] and off["sector"]==weld["sector"])
            unit(group[0],valid,members=group,release=result and result["tick"])
        all_agents=rules["overlapping_stations"]["participants"]
        simultaneous=sum(t for key,t in w["overlap"].items() if set(key.split("+"))==set(all_agents))
        check("all-stations-overlap",simultaneous>0)
        check("fixture-clear",not any(w["occupancy"]))
        check("sets",len(deliveries)==len(recipe["sets"])==w["deliveredCount"])
        return len(deliveries),len(recipe["sets"])
    if sid=="S13":
        g=rules["loaded_rows_departed"]
        pushes=[x for x in rows if x["device"]=="Push" and x.get("members")]
        check("rows",[x["members"] for x in pushes]==g["rows"] and w["loadedRows"]==len(g["rows"]) and
              w["loaded"]==expected)
        for i,members in enumerate(g["rows"]):
            row=once(pushes,members=members)
            unit("row"+str(i+1),row and len(row["positions"])==len(members) and row["simultaneousPushTicks"]>0,
                 members=members)
        dock=once(rows,target=g["dock"],subject=g["carrier"])
        out=once(rows,subject=g["carrier"],target=g["exit"],behavior="release_material",members=expected)
        check("schedule",w["overlapTicks"]>0 and out and dock and pushes and
              dock["tick"]<=pushes[0]["started"]<pushes[-1]["tick"]<=out["started"])
        check("exit",w["delivered"] and not w["docked"] and out)
        return int(bool(out)),1
    if sid=="S15":
        g=rules["welded_assembly_delivered"]
        members=[g["root"],g["member"]]
        join=once(rows,device=g["loader"],target=g["station"],members=members)
        out=once(rows,target=g["receiver"],behavior="release_material",members=members)
        check("assembly",join and out and w["joined"] and w["delivered"])
        work=[]
        for op in g["operations"]:
            x=once(rows,device=op["robot"],behavior="process_material",tool=op["tool"],point=op["point"],
                   material=g["member"],target=g["station"])
            unit(op["point"],join and out and x and join["tick"]<=x["started"]<x["dwellStart"]<=
                 x["dwellEnd"]<=x["tick"]<=out["started"],robot=op["robot"])
            if x:work.append(x)
        check("welding-overlap",len(work)==2 and max(x["dwellStart"] for x in work)<=min(x["dwellEnd"] for x in work))
        arms=data.get("armSamples",[])
        if arms:
            departure=once(rows,behavior="transport_to_position",target=g["receiver"])
            at=once(arms,tick=departure["started"]) if departure else None
            check("home-at-departure",at and len(at["arms"])==3 and all(not arm["holding"] and
                  max(map(abs,arm["qdot"]))<=.01 and dist(arm["q"],arms[0]["arms"][robot]["q"])<=.001
                  for robot,arm in at["arms"].items()))
        else:limits.append("home-sample-required")
        return int(bool(out)),1
    if sid=="S16":
        spec=rules["wrapped_pallets_delivered"]
        arrivals=data.get("arrivals",[])
        if not arrivals:limits.append("requires-arrival-samples")
        check("delivery",w["delivered"]==spec["pallets"] and w["dispensed"]==len(spec["pallets"]) and w["stoppedAtGate"])
        check("groups",w["groupCount"]==spec["box_count"]//spec["boxes_per_pick"]+spec["sheet_count"])
        end=[x for x in calls if x.get("arguments",{}).get("target")==spec["receiver"]]
        check("exit-requests",len(end)==len(spec["pallets"]))
        wraps=[x["arguments"]["angleTag"]["value"] for x in select(calls,device="Wrap",behavior="rotate_to_station")]
        check("wrap-commands",wraps==[180,0]*len(spec["pallets"]))
        for n,p in enumerate(order["pallets"]):
            pid=p["id"]
            present=once(arrivals,id=pid)
            positions=dict(present["members"]) if present else {}
            per_layer=spec["boxes_per_layer"]
            expected_members=ids(p["items"])
            grouping=[]
            sheet=[]
            for j in range(spec["layers"]):
                start=j*(per_layer+spec["sheets_between_layers"])
                layer=expected_members[start:start+per_layer]
                grouping.append([positions[m][1] for m in layer if m in positions])
                if j<spec["layers"]-1:
                    spacer=expected_members[start+per_layer]
                    if spacer in positions:sheet.append(positions[spacer][1])
            levels=bool(len(sheet)==spec["layers"]-1 and
                        all(len(ys)==per_layer and max(ys)-min(ys)<.003 for ys in grouping) and
                        all(max(grouping[i])<h<min(grouping[i+1]) for i,h in enumerate(sheet)))
            same=bool(present and same_set([m for m,_ in present["members"]],expected_members+[pid]))
            film=bool(present and present.get("film",{}).get("active"))
            if present and "film" not in present:limits.append("film-not-sampled")
            # A missing boundary sample cannot be upgraded to a complete delivery.
            unit(pid,same and levels and film and n<len(end) and end[n]["tick"]<present["t"],
                 members=len(positions)-1 if present else 0,levels=levels,film=film,arrival=present and present["t"])
        return len(w["delivered"]),len(spec["pallets"])
    if sid=="S17":
        cuts=rules["three_contours_per_sheet"]
        sets=rules["sorted_groups_delivered"]
        scrap=rules["skeletons_removed"]
        items=list(chain.from_iterable(sets["groups"].values()))
        check("identities",same_set(w["delivered"],items) and same_set(ids(w["contours"],"part"),items) and
              same_set(ids(w["deposits"]),items))
        for i,s in enumerate(cuts["sheets"]):
            members=[group[i] for group in sets["groups"].values()]
            contours=select(w["contours"],sheet=s)
            ok=bool(once(rows,behavior="machine_material",target=cuts["station"],material=s,members=members))
            ok &= same_set(ids(contours,"part"),members) and all(len(q["points"])>=4 and
                     dist(q["points"][0],q["points"][-1])<=.003 for q in contours)
            ok &= bool(once(rows,behavior="release_material",material=s,target=scrap["receiver"]))
            unit(s,ok,parts=members)
        for group,members in sets["groups"].items():
            exchange=select(w["handoffs"],group=group)
            carried=select(rows,behavior="transport_group",members=members)
            released=once(rows,target=sets["receiver"],members=members,behavior="release_material")
            ok=bool(len(members)==sets["size"] and carried and released and
                [k["phase"] for k in exchange]==["pickup","dropoff"] and
                all(k["members"]==members for k in exchange) and
                all(once(w["deposits"],material=m,bin="Bin"+group[-1]) for m in members))
            unit(group,ok,members=members,release=released and released["tick"])
        check("scrap",same_set(w["scrap"],cuts["sheets"]))
        return len(w["delivered"]),len(items)
    if sid=="S18":
        g=rules["loaded_pallets_parked"]
        robots=rules["alternating_parallel_picks"]["robots"]
        check("captures",same_set(ids(w["captures"],"id"),expected))
        check("alternating",all(x["robot"]==robots[i%len(robots)] for i,x in enumerate(w["captures"])))
        check("parallel",w["overlapTicks"]>0)
        check("parked",same_set(w["parked"],ids(g["pallets"],"id")))
        for p in g["pallets"]:
            departure=once(rows,target=p["target"],subject=p["id"],members=p["items"])
            state=w["pallets"].get(p["id"],{})
            ok=bool(departure and state.get("stage")=="parked" and state.get("items")==p["items"] and
                    all(once(w["captures"],id=x,robot=p["robot"]) for x in p["items"]))
            unit(p["id"],ok,target=p["target"],members=p["items"])
        return len(w["parked"]),len(g["pallets"])
    raise ValueError("No independent evidence mapping for "+sid)
