/** A separate, single-use, event-triggered input shim. It never changes the physical ledger. */
import {worldOf} from "./trace";

const targets:Record<string,[string,string]> = {
  S01:["R1","pick_and_place"], S03:["R1","pick_and_handoff"], S05:["MC1","machine_material"],
  S06:["L1","lift_to_level"], S08:["R1","process_material"], S14:["MC2","machine_material"]
};

export function faultSource(scene:string,variant:string,program:any){
  const active=new Map<string,any>(), success:any[]=[];
  let intervention:any;
  const [device,behavior]=targets[scene]??["",""];
  const matches=(f:any)=>f.device===device && f.behavior===behavior;
  const mark=(tick:number,kind:string,details:any,record:any)=>{
    intervention={tick,kind,...details};
    record(tick,"injection",intervention);
  };
  function before(inbox:any,record:any){
    if(intervention || !variant.startsWith("F"))return inbox;
    const raw=inbox.feedback, t=inbox.frame.tick;
    const w=worldOf(inbox.observations);
    for(const f of raw){
      if(f.status==="accepted")active.set(f.device,{...f,since:t});
      else if(active.get(f.device)?.requestId===f.requestId)active.delete(f.device);
    }
    const current=active.get(scene==="S14"?"MC1":device);
    if(variant==="F1"){
      const done=raw.find((f:any)=>f.status==="succeeded"&&matches(f));
      if(scene==="S01"&&success.length===1 && done) {
        mark(t,"replace-prior",{request:done.requestId,received:success[0].requestId},record);
        return {...inbox,feedback:raw.map((x:any)=>x===done?success[0]:x)};
      }
      if(scene==="S03" && done?.subjectId==="M02"){
        mark(t,"wrong-material",{request:done.requestId,actual:done.subjectId,received:"M01"},record);
        const replaced={...done,subjectId:"M01",payload:{...done.payload,fields:{...done.payload.fields,material:"M01"}}};
        return {...inbox,feedback:raw.map((x:any)=>x===done?replaced:x)};
      }
      if(done)success.push(done);
      let previous=success[0];
      const running=current && t>=current.since+2;
      // In S06 the second lift movement is the first box's loaded elevation; compare the
      // same elevation phase of successive jobs, not two different phases of the first box.
      if(scene==="S06")previous=success[1];
      const valid=scene==="S06"?success.length===3&&w?.mounts.L1.held==="M02":
          scene==="S14"?!!previous:success.length===1;
      if(!["S01","S03"].includes(scene) && running && valid && previous &&
        current.behavior===behavior && current.requestId!==previous.requestId){
        mark(t,"stale-success",{request:current.requestId,device:current.device,received:previous.requestId,
              source:previous.device},record);
        return {...inbox,feedback:[...raw,previous]};
      }
    }else if(variant==="F2" && (scene==="S01"||scene==="S14")){
      const s1=scene==="S01";
      const failed=active.get(s1?"R1":"MC2"),other=active.get(s1?"R2":"MC1");
      const busy=s1 ? inbox.frame.samples["trial/R1/busy"]?.value&&inbox.frame.samples["trial/R2/busy"]?.value :
          w?.running?.includes("MC2")&&w?.running?.includes("MC1")&&w.overlapTicks>0;
      if(failed && other && busy && t>Math.max(failed.since,other.since)){
        mark(t,"branch-failure",{device:failed.device,request:failed.requestId,other:other.requestId,concurrent:true,observedOverlap:s1?undefined:w.overlapTicks},record);
        return {...inbox,feedback:[...raw,{...failed,status:"failed",reason:"injected branch failure "+failed.device}]};
      }
    }
    return inbox;
  }
  function observe(s:any,_feedback:any[],record:any){
    if(variant!=="F2" || intervention || !program.needsStep())return;
    const w=worldOf(s.observations);
    const actor=scene==="S06"?"L1":scene==="S08"?"T1":"R1";
    const current=active.get(actor);
    if(!current||s.tick<=current.since+1)return;
    let evidence;
    if(scene==="S03"&&current.behavior==="pick_and_handoff"&&w?.arms.R1.held)
      evidence={held:w.arms.R1.held};
    if(scene==="S05"&&current.behavior==="pick_and_place"&&s.observations.samples["R1/robot_state"]?.value?.holding)
      evidence={held:current.subjectId};
    if(scene==="S06"&&current.behavior==="accept_material"&&w?.mounts.L1.transferring)
      evidence={transferring:true,subject:current.subjectId};
    if(scene==="S08"&&current.behavior==="rotate_to_station"&&w?.measuredAngleDeg>5 && w.measuredAngleDeg<150)
      evidence={angle:w.measuredAngleDeg,held:w.tableMaterial};
    if(evidence){
      mark(s.tick,"cancel",{device:actor,request:current.requestId,...evidence},record);
      program.stop();
    }
  }
  return {before,observe,result:()=>intervention};
}
