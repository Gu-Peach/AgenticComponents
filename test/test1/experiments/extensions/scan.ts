import {compile} from "@plc/interpreter";
import {diagnostics} from "@plc/checker";
import {readFileSync} from "node:fs";

export class ScanChannel {
  image:any;
  cycles=0;
  edges:any[]=[];
  signals:any={};
  lists:any;
  previous="";
  constructor(readonly scene:string,readonly task:any,readonly subjects:Map<string,number>,readonly job:any){
    const code=readFileSync(job.st,"utf8");
    const errors=diagnostics(code).filter((x:any)=>x.severity!=="warning");
    if(errors.length)throw Error(JSON.stringify(errors));
    this.image=compile(code);
    const material=task.pallets[0]?.items??[];
    this.lists=[[],material.filter((x:any)=>x.category==="A"),material.filter((x:any)=>x.category==="B")];
  }
  tick(complete:string[],halt=false){
    const inputs=[0,0,0];
    for(const token of complete){
      const [lane,index]=token.split(".").map(Number);
      inputs[lane]=index;
    }
    const p=this.image;
    p.setInput("LastDone",inputs[0]);
    p.setInput("HaltAll",halt);
    if(this.scene==="S08")p.setInput("SkipWeld",this.job.variant==="D4");
    else{
      p.setInput("DoneGray",inputs[1]);
      p.setInput("DoneBrown",inputs[2]);
      p.setInput("GrayQuantity",this.lists[1].length);
      p.setInput("BrownQuantity",this.lists[2].length);
    }
    p.scan(1/60);this.cycles++;
    const current=[p.get("RequestMain"),p.get("RequestGray")||0,p.get("RequestBrown")||0];
    if(typeof current[0]!=="number"||typeof p.get("Finished")!=="boolean")
      throw Error("Missing ST output: "+JSON.stringify(p.memory).slice(0,450));
    if(JSON.stringify(current)!==this.previous){
      this.edges.push([this.cycles-1,inputs,current,halt]);
      this.previous=JSON.stringify(current);
    }
    const active=current.flatMap((k:number,lane:number)=>k?[this.map(lane,k)]:[]);
    return {active,finished:p.get("Finished")};
  }
  // Mapping from a pair (output port, request number) to the same commissioned skill arguments.
  map(lane:number,k:number):any{
    const id={uid:lane+"."+k,lane,phase:0};
    const skill=(name:string,device:string,behavior:string,args:any={},fields?:any)=>({
      ...id,name,device,behavior,arguments:args,payload:fields?{binding:device+"."+behavior,fields}:undefined});
    if(this.scene==="S08"){
      const job=this.task.jobs[0], material=job.material;
      if(k===1)return skill("load_fixture","H1","carry_material",{}, {material,source:job.input,target:"T1.slot1",grasp:"handle"});
      if(k===3)return skill("weld_and_retreat","R1","process_material",{},
          {material,station:"T1.slot1",tool:"torch",process:"weld"});
      if(k===5)return skill("unload_fixture","H1","carry_material",{},
          {material,source:"T1.slot1",target:job.target,grasp:"handle"});
      if(k===2||k===4)return skill(k===2?"index_to_robot":"index_to_operator","T1","rotate_to_station",
          {angleTag:{value:k===2?180:0,unit:"°"}});
    }else{
      if(lane===0)return skill(k===1?"mainline_to_work":"mainline_to_exit","C2","transport_to_position",
           {subject_id:this.subjects.get(this.task.pallets[0].id),target:k===1?"scene.sorting":"C2.exit"});
      const arm=lane===1?"R1":"R2",belt=lane===1?"C4":"C3";
      const item=this.lists[lane][Math.floor((k-1)/5)],subject_id=this.subjects.get(item.material);
      switch((k-1)%5){
        case 0:return skill(arm+"_pick_place",arm,"pick_and_place",{},
          {material:item.material,source:item.source,target:belt+".entry"});
        case 1:return skill(arm+"_retreat",arm,"move_to_pose",{},{target:arm+".home"});
        case 2:return skill(belt+"_transport",belt,"transport_to_exit",{subject_id});
        case 3:return skill(belt+"_release",belt,"release_material",{subject_id});
        case 4:return skill(belt+"_stop",belt,"stop_conveying");
      }
    }
    throw Error("Unexpected PLC request number");
  }
}
