/**
 * Experiment-only pre-dispatch obligations. These rules do not read candidate IDs,
 * mutated process bodies, expected outcomes or the independent offline scorer.
 */
import {worldOf} from "./trace";
type Row=Record<string,any>;

export function permission(goal:Row, subjectIds:Map<string,number>, task:Row) {
  const req=(kind:string)=>goal.all.find((a:Row)=>a.kind===kind);
  const who = new Map([...subjectIds].map(([k,v])=>[String(v),k]));
  const issued=new Map<string,Row>();
  const completed=new Map<string,number>();
  const operations=req("required_operations");
  const machining=req("processed_and_returned");
  const stored=req("stored_before_retrieved");
  const alternating=req("alternating_machine_deliveries");
  const departure=req("all_pallets_empty_and_exited");
  const inverted=req("all_delivered_once")?.required_transport_pose;
  const checks:Row[]=[];
  function before(input:Row){
    for(const receipt of input.feedback){
      if(receipt.status!=="succeeded")continue;
      const a=issued.get(receipt.requestId);
      if(a && a.device===receipt.device && a.activationId===receipt.activationId && a.runId===receipt.runId)
        completed.set(a.requestId,input.frame.tick);
    }
  }
  function after(_input:Row,effects:Row[]){
    for(const e of effects)if(e.kind==="submit")issued.set(e.request.requestId,e.request);
  }
  const resolve=(r:Row)=>who.get(String(r.arguments?.subject_id)) ?? r.payload?.fields?.material ?? r.subjectId;
  function validate(c:Row){
    const r=c.request, w=worldOf(c.observations);
    const f=r.payload?.fields??{}, id=resolve(r);
    function requireProof(code:string,value:boolean,subject=id){
      checks.push({tick:c.tick,device:r.device,request:r.requestId,subject,rule:code,passed:!!value});
      if(!value)throw Error("OBLIGATION "+code+" "+subject+" before "+r.device+"."+r.behavior);
    }
    function success(record:Row,material:string,device:string,behavior:string){
      const old=issued.get(record.request);
      return !!old && old.behavior===behavior && old.device===device &&
          resolve(old)===material && completed.has(record.request) && completed.get(record.request)!<=c.tick &&
          record.tick<=c.tick && old.runId===r.runId;
    }
    if(operations && r.behavior==="carry_material"){
      const job=task.jobs.find((x:Row)=>x.material===id);
      const required=job?.recipe!=null ? [job.recipe] : Object.keys(operations.recipes);
      for(const recipe of required) {
        const policy=operations.recipes[recipe];
        if(!policy || f.source!==policy.point)continue;
        const history=w.operations.filter((x:Row)=>x.material===id&&x.recipe===recipe);
        requireProof("recipe:"+recipe,history.length===1 && history.every((x:Row)=>
          success(x,id,policy.station,"process_material") && x.station===policy.point &&
          x.robot===policy.station && x.tool===policy.tool && x.process===policy.interface &&
          x.dwellTicks>0) && w.tableMaterial===id);
      }
    }
    if(departure && r.device===departure.line && r.behavior==="transport_to_position" &&
       r.arguments.target===r.device+".exit"){
      const pallet=task.pallets.find((p:Row)=>p.id===id);
      if(!pallet)requireProof("carrier-order",false);
      for(const item of pallet.items){
        const rec=w.receipts.filter((x:Row)=>x.kind==="material_delivered" && x.subjectId===item.material);
        const target=req("category_deliveries").items.find((x:Row)=>x.material===item.material);
        const actual=w.deliveries[item.material];
        requireProof("carrier-empty",rec.length===1 && target && actual?.handler===target.handler &&
          actual.target===target.target,item.material);
      }
    }
    if(machining && r.behavior==="transport_to_position" && r.arguments.target===r.device+".exit"){
      for(const item of machining.items){
        const ops=w.machining.operations.filter((x:Row)=>x.material===item.material);
        requireProof("processed-and-returned",ops.length===1 &&
            success(ops[0],item.material,machining.machine,"machine_material") &&
            w.machining.slots[item.slot]===item.material,item.material);
      }
    }
    if(inverted && (r.behavior==="place_held_material" ||
         (r.device===inverted.device && r.behavior==="release_material"))){
      const ts=w.transfers.filter((x:Row)=>x.material===id);
      requireProof("receiver-owns",ts.length===1 && ts[0].from!==ts[0].to &&
        (r.behavior==="place_held_material"?ts[0].to===r.device && w.arms[r.device].held===id:
         w.placed.includes(id) && w.exitReady===true));
    }
    if(stored && ["accept_material","release_material"].includes(r.behavior)){
      const item=stored.items.find((x:Row)=>x.material===id);
      if(f.target?.startsWith("STORE."))requireProof("correct-inbound-slot",item?.slot===f.target);
      if(f.source?.startsWith("STORE."))requireProof("stored-before-retrieved",item?.slot===f.source &&
          w.inventory.occupancy[f.source]===id &&
          w.inventory.events.filter((x:Row)=>x.kind==="stored"&&x.slot===f.source&&x.material===id).length===1);
    }
    if(alternating && (f.source?.endsWith(".chuck") || r.behavior==="release_material")){
      const job=task.jobs.find((x:Row)=>x.material===id);
      const h=w.records.filter((x:Row)=>x.behavior==="machine_material"&&x.material===id);
      requireProof("lathe-operation",!!job && h.length===1 && h[0].device===job.machine &&
        success(h[0],id,job.machine,"machine_material"));
    }
    return true;
  }
  return {validate,checks,before,after};
}

// Deliberately separate from hand-written baseline preconditions. Applies after common interlocks.
export function installRelease(process:Row,gate:ReturnType<typeof permission>){
  const key="test1/release-required-history";
  process.providers.register(key,{evaluate:gate.validate});
  for(const [name,b] of process.actions)
    process.actions.set(name,{...b,authorization:[...b.authorization,key]});
}

export function checkIdentity(request:Row, feedback:Row){
  return request.runId===feedback.runId && request.requestId===feedback.requestId &&
    request.device===feedback.device && request.activationId===feedback.activationId &&
    (feedback.subjectId==null||feedback.subjectId===request.subjectId) &&
    (feedback.payload?.fields?.material==null ||
      feedback.payload.fields.material===request.payload?.fields?.material);
}

export function installCorrelation(scheduler:Row, enabled:boolean, log:Row[]){
  const book=scheduler.requests;
  const ingest=book.ingest.bind(book);
  // A2 is the same scheduler/driver ABI, with matching reduced to the active device slot.
  book.ingest=(rows:Row[])=>{
    for(const f of rows){
      if(f.status!=="succeeded"){ingest([f]);continue;}
      const pending=[...book.records.values()].find((v:Row)=>v.request.device===f.device &&
        !v.stopped && !v.outcome && v.accepted);
      const expected=pending?.request;
      if(!expected){
        // A completed duplicate with no active consumer cannot start a successor.
        if(enabled)ingest([f]);
        continue;
      }
      const matching=checkIdentity(expected,f);
      if(!matching){
        const old=book.get(f.requestId);
        const replay=!!(old?.outcome==="succeeded" && checkIdentity(old.request,f));
        log.push({tick:scheduler.tick,device:f.device,expected:expected.requestId,received:f.requestId,
            expectedSubject:expected.subjectId,receivedSubject:f.subjectId,disposition:enabled?(replay?"discard-stale":"reject"):"by-device"});
        if(enabled && replay)continue;
        if(enabled)throw Error("MISMATCH "+f.device+" expected "+expected.requestId+" at "+expected.activationId);
      }
      if(enabled)ingest([f]);
      else ingest([{...f,runId:expected.runId,activationId:expected.activationId,requestId:expected.requestId}]);
    }
  };
}
