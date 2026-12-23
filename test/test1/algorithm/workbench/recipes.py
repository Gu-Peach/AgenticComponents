"""Hand-authored process recipes for both baseline frameworks.

These builders consume the published *order data* and numeric device subjects.
No ProcessNode, compiled calls, transition trace, oracle or scheduling result is read.
The same reusable actions and explicit mutants are supplied to the two renderers.
"""
from __future__ import annotations

from itertools import chain


def act(name, device, behavior, fields=None, **arguments):
    row=dict(name=name,device=device,behavior=behavior,arguments=arguments)
    if fields is not None:
        row["payload"]=dict(binding=device+"."+behavior,fields=fields)
    return row


def home(name, arm):
    return act(name,arm,"move_to_pose",{"target":arm+".home"})


def carry(name, arm, m, origin, target, **kw):
    return act(name,arm,"pick_and_place",dict(material=m,source=origin,target=target,**kw))


def movement(name,device,coordinate,lift=False):
    args={"move_to_level" if lift else "position_m":dict(value=coordinate,unit="m")}
    return act(name,device,"lift_to_level" if lift else "move_to_position",**args)


def index(name,degrees):
    return act(name,"T1","rotate_to_station",angleTag={"value":degrees,"unit":"°"})


def compile_recipes(scene,variant,task,subjects):
    phases=[]
    def phase(*branches):
        phases.append([list(rows) for rows in branches if rows])
    def part(name,device,behavior,m,**kwargs):
        return act(name,device,behavior,subject_id=subjects[m],**kwargs)
    def present(name,dev,m,target):
        return part(name,dev,"transport_to_position",m,target=target)
    def release(name,dev,m):
        return part(name,dev,"release_material",m)
    def stop(name,dev):
        return act(name,dev,"stop_conveying")
    jobs=task["jobs"]
    if scene=="S01":
        for pallet in task["pallets"]:
            phase([present("mainline_to_work","C2",pallet["id"],"scene.sorting")])
            lanes=[]
            for color,arm,belt in [("A","R1","C4"),("B","R2","C3")]:
                lane=[]
                for item in pallet["items"]:
                    if item["category"]!=color:continue
                    m=item["material"]
                    lane.extend([carry(arm+"_pick_place",arm,m,item["source"],belt+".entry"),
                                 home(arm+"_retreat",arm),part(belt+"_transport",belt,"transport_to_exit",m),
                                 release(belt+"_release",belt,m),stop(belt+"_stop",belt)])
                lanes.append(lane)
            phase(*lanes)
            phase([present("mainline_to_exit","C2",pallet["id"],"C2.exit")])
    elif scene=="S03":
        lane=[]
        for job in jobs:
            m=job["material"]
            lane.extend([
                present("upright_transport","C1",m,"C1.exit"), stop("stop_infeed","C1"),
                act("head_to_tail_handoff","R1","pick_and_handoff",dict(material=m,source="C1.exit",
                    target="R1.handoff",receiver="R2",giver_grasp="head",receiver_grasp="tail")),
                home("giver_home","R1"),
                act("place_head_down","R2","place_held_material",dict(material=m,target="C2.entry",grasp="tail")),
                home("receiver_home","R2"),present("inverted_transport","C2",m,"C2.exit"),
                release("deliver_bottle","C2",m),stop("stop_outfeed","C2")])
        phase(lane)
    elif scene=="S05":
        for pallet in task["pallets"]:
            p=pallet["id"]
            lane=[present("index_to_station","C3",p,"C3.station")]
            for item in pallet["items"]:
                m=item["material"]
                lane.extend([carry("load_machine","R1",m,item["source"],"MC1.work"),home("clear_machine","R1"),
                             part("machine_workpiece","MC1","machine_material",m),
                             carry("return_to_slot","R1",m,"MC1.work",item["source"]),home("return_home","R1")])
            if variant=="V3":lane.append({"name":"dwell_before_departure","delay_ms":200})
            lane.extend([present("index_to_exit","C3",p,"C3.exit"),release("release_finished_pallet","C3",p),
                         stop("stop_mainline","C3")])
            phase(lane)
    elif scene=="S06":
        lane=[]
        for job in jobs:
            m=job["material"]
            lane.extend([part("infeed_to_exit","C1","transport_to_exit",m),stop("infeed_stop","C1"),
                         movement("inbound_rail_to_dock","T1",-0.01753839),
                         movement("inbound_lift_to_dock","L1",0.54,True),
                         act("load_inbound_lift","L1","accept_material",dict(material=m,source="C1.exit")),
                         movement("inbound_rail_to_slot","T1",job["in_slot_position"]),
                         movement("inbound_lift_to_slot","L1",job["in_slot_height"],True),
                         act("store_material","L1","release_material",dict(material=m,target=job["slot"]))])
        for job in jobs:
            m=job["material"]
            lane.extend([movement("outbound_rail_to_slot","T2",job["out_slot_position"]),
                         movement("outbound_lift_to_slot","L2",job["out_slot_height"],True),
                         act("retrieve_material","L2","accept_material",dict(material=m,source=job["slot"])),
                         movement("outbound_rail_to_dock","T2",-2.01368335),
                         movement("outbound_lift_to_dock","L2",.54,True),
                         act("unload_outbound_lift","L2","release_material",dict(material=m,target="C2.entry")),
                         part("outfeed_to_exit","C2","transport_to_exit",m),
                         release("outfeed_release","C2",m),stop("outfeed_stop","C2")])
        phase(lane)
    elif scene=="S08":
        lane=[]
        for job in jobs:
            m=job["material"]
            lane.append(act("load_fixture","H1","carry_material",dict(material=m,source=job["input"],
                                                                     target="T1.slot1",grasp="handle")))
            if variant=="V3":lane.append(index("index_mid",30))
            lane.extend([index("index_to_robot",90 if variant=="V3" else 180),
                         act("weld_and_retreat","R1","process_material",
                             dict(material=m,station="T1.slot1",tool="torch",process="weld")),
                         index("index_to_operator",0),
                         act("unload_fixture","H1","carry_material",dict(material=m,source="T1.slot1",
                                                                       target=job["target"],grasp="handle"))])
        phase(lane)
    elif scene=="S14":
        lanes=[[present("present_blank","C1",j["material"],"C1.pick") for j in jobs]]
        for machine in ["MC2","MC1"]:
            lane=[]
            for j in jobs:
                if j["machine"]!=machine:continue
                m=j["material"]
                lane.extend([carry("load_"+machine,"R1",m,"C1.pick",j["station"],grasp="grip"),
                             part("machine_"+machine,machine,"machine_material",m),
                             carry("unload_"+machine,"R1",m,j["station"],"C2.place",grasp="grip"),
                             present("convey_"+machine,"C2",m,"C2.exit"),release("deliver_"+machine,"C2",m)])
            lanes.append(lane)
        phase(*lanes)
        phase([home("park_arm","R1")])
    else:raise ValueError(scene)
    mutate(scene,variant,phases)
    for i,group in enumerate(phases):
        for j,lane in enumerate(group):
            for k,action in enumerate(lane):
                action.update(uid=f"{i}.{j}.{k}",phase=i,lane=j)
    return phases


def mutate(scene,variant,phases):
    """Mutate one logical rule in the manual programs, independently of the DSL input editor."""
    if variant in ["O","V2","V3","F1","F2"]:return
    edits=0
    for group in phases:
        if scene=="S01" and variant=="D4" and len(group)==2:
            group.pop(); edits+=1
        for lane in group:
            move={"S01":("C4_release","C4_transport"),"S03":("place_head_down","head_to_tail_handoff"),
                  "S05":("machine_workpiece","load_machine"),"S06":("load_inbound_lift","infeed_to_exit"),
                  "S14":("unload_MC2","machine_MC2")}
            if variant=="D3" and scene in move:
                later,early=move[scene]
                for i in reversed([i for i,x in enumerate(lane) if x["name"]==later]):
                    k=max(k for k in range(i) if lane[k]["name"]==early)
                    lane.insert(k,lane.pop(i)); edits+=1
            for a in list(lane):
                name=a["name"]
                f=a.get("payload",{}).get("fields",{})
                args=a.get("arguments",{})
                if variant=="V1" and name=={"S01":"R1_pick_place","S03":"head_to_tail_handoff","S05":"machine_workpiece",
                       "S06":"inbound_rail_to_dock","S08":"index_to_robot","S14":"unload_MC2"}[scene]:
                    a["name"]+="_renamed"
                elif variant=="D1" and name=="R1_pick_place":del f["material"]
                elif variant=="D1" and name=="head_to_tail_handoff":del f["receiver"]
                elif variant=="D1" and name in ("machine_workpiece","machine_MC2"):del args["subject_id"]
                elif variant=="D1" and name=="inbound_lift_to_dock":args["move_to_level"]["unit"]="s"
                elif variant=="D1" and name=="index_to_robot":args["angleTag"]["unit"]="rad"
                elif variant=="D2" and name=="R1_pick_place":a["payload"]["binding"]="R2.pick_and_place"
                elif variant=="D2" and name=="head_to_tail_handoff":f["receiver_grasp"]="head"
                elif variant=="D2" and name=="load_machine":f["target"]="MC1.absent"
                elif variant=="D2" and name=="store_material":f["target"]="STORE.slot99"
                elif variant=="D2" and name=="weld_and_retreat":f["tool"]="absent"
                elif variant=="D2" and name=="load_MC2":f["target"]="MC2.absent"
                elif variant=="D3" and name=="index_to_robot":args["angleTag"]["value"]=0
                elif variant=="D4" and name in ("deliver_bottle","machine_workpiece","weld_and_retreat","deliver_MC1"):
                    lane.remove(a)
                elif variant=="D4" and name=="store_material" and not edits:f["target"]="STORE.slot2"
                else:continue
                edits+=1
    if not edits:raise ValueError("Unapplied baseline edit "+scene+" "+variant)
