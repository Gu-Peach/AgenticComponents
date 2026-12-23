/** Independent, explicit checks in the two strengthened baseline adapters. */
import { worldOf } from "./trace";
type Row=Record<string,any>;
export function baselineGate(goal:Row,task:Row,subjects:Map<string,number>){
  const rules=Object.fromEntries(goal.all.map((x:Row)=>[x.kind,x]));
  const inverse=new Map([...subjects].map(([m,i])=>[i,m]));
  const rows:Row[]=[];
  function check(c:Row,log:Map<string,Row>){
    const w=worldOf(c.observations);
    const req=c.request;
    const f=req.payload?.fields??{};
    const m=f.material??inverse.get(req.arguments.subject_id);
    const name=req.behavior;
    function ensure(subject:string,ok:boolean,rule:string){
      rows.push({tick:c.tick,device:req.device,request:req.requestId,subject,rule,passed:!!ok});
      if(!ok)throw Error("HAND_GUARD "+rule+" "+subject+" before "+req.device+"."+name);
    }
    function receipt(items:Row[],subject:string,device:string,skill:string){
      const matches=items.filter(x=>x.material===subject);
      const prior=matches.length===1?log.get(matches[0].request):null;
      return prior && prior.state==="succeeded" && prior.request.device===device &&
             prior.request.behavior===skill && (prior.request.payload?.fields?.material??
              inverse.get(prior.request.arguments.subject_id))===subject && matches[0].tick<=c.tick ? matches[0]:null;
    }
    if(rules.required_operations && f.source==="T1.slot1" && name==="carry_material"){
      const op=receipt(w.operations,m,"R1","process_material");
      ensure(m,!!op&&op.recipe==="welding"&&op.station==="T1.slot1"&&op.tool==="torch"&&
        op.process==="weld"&&op.dwellTicks>0&&op.robot==="R1"&&w.tableMaterial===m,"recipe:welding");
    }
    if(rules.processed_and_returned && req.arguments.target==="C3.exit"){
      for(const {material,slot} of rules.processed_and_returned.items)
        ensure(material,!!receipt(w.machining.operations,material,"MC1","machine_material") &&
          w.machining.slots[slot]===material,"processed-and-returned");
    }
    if(rules.all_pallets_empty_and_exited && req.arguments.target==="C2.exit"){
      const pallet=task.pallets.find((p:Row)=>p.id===m);
      for(const item of pallet.items){
        const id=item.material;
        const dest=rules.category_deliveries.items.find((x:Row)=>x.material===id);
        ensure(id,w.receipts.filter((x:Row)=>x.kind==="material_delivered"&&x.subjectId===id).length===1&&
          w.deliveries[id]?.handler===dest.handler&&w.deliveries[id].target===dest.target,"carrier-empty");
      }
    }
    if(rules.stored_before_retrieved){
      const slot=rules.stored_before_retrieved.items.find((x:Row)=>x.material===m)?.slot;
      if(req.device==="L1"&&name==="release_material")ensure(m,f.target===slot,"correct-inbound-slot");
      if(req.device==="L2"&&name==="accept_material")ensure(m,slot===f.source && w.inventory.occupancy[slot]===m &&
        w.inventory.events.filter((x:Row)=>x.kind==="stored"&&x.material===m&&x.slot===slot).length===1,
        "stored-before-retrieved");
    }
    if(rules.all_delivered_once?.required_transport_pose && (name==="place_held_material"||name==="release_material")){
      const transferred=w.transfers.filter((x:Row)=>x.material===m && x.from==="R1" && x.to==="R2").length===1;
      ensure(m,transferred&&(name==="place_held_material"?w.arms.R2.held===m:w.placed.includes(m)&&w.exitReady),"receiver-owns");
    }
    if(rules.alternating_machine_deliveries&&(f.source?.endsWith(".chuck")||name==="release_material")){
      const target=task.jobs.find((j:Row)=>j.material===m).machine;
      ensure(m,!!receipt(w.records.filter((x:Row)=>x.behavior==="machine_material" && x.device===target),
        m,target,"machine_material"),"lathe-operation");
    }
  }
  return {check,rows};
}
