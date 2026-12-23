/** Ordered, run-length encoded transitions. State without a new record is unchanged. */
import {createHash} from "node:crypto";

export function worldOf(frame:any):any {
  const obs=frame?.samples;
  return (obs?.["indexing/state"] || obs?.["handoff/state"] || obs?.["world/state"])?.value;
}

export function attachTrace(program:any,scene:string,adapter:any) {
  const events:any[] = [], leases:any[]=[], points:any[]=[];
  const controller=program.scheduler, real=controller.advance.bind(controller);
  const signature=createHash("sha256");
  let firstFault:any;
  const orientation:Record<string,any>={}, arrivals:any[]=[], armSamples:any[]=[];
  let lastLease="", lastStatus="", overlap=0, lastFrame=-1, samples=0, quality="missing";
  const busy:string[]=["trial/R1/busy","trial/R2/busy"];
  function record(t:number,k:string,v:any){
    events.push([t,k,v]);
  }
  controller.advance=(inbox:any)=>{
    const t=inbox.frame.tick;
    if(t<lastFrame) throw Error("Non-monotone input clock");
    lastFrame=t;
    const raw=inbox.feedback;
    if(raw.length)record(t,"physical",raw);
    const seen=adapter.before?.(inbox,record) ?? inbox;
    if(seen.feedback!==raw)record(t,"injected",seen.feedback);
    const effects=real(seen);
    for (const eff of effects)record(t,eff.kind,eff.request);
    if(scene==="S15" && (t===0 || effects.some((e:any)=>e.kind==="submit" && e.request.device==="C2"))){
      armSamples.push({tick:t,arms:Object.fromEntries(Object.entries(inbox.observations.samples)
        .filter(([k])=>k.endsWith("/robot_state")).map(([k,v]:any)=>[k.split("/")[0],v.value]))});
    }
    const st=controller.currentStatus;
    if(!firstFault && controller.error){
      const s=controller.snapshot();
      firstFault={tick:t,source:"controller",reason:controller.error,
        pending:s.activations.filter((a:any)=>a.state!=="succeeded").slice(-8)};
    }
    if(st!==lastStatus){record(t,"state",st);lastStatus=st;}
    const ownership=controller.resources.snapshot();
    const key=JSON.stringify(ownership);
    if(key!==lastLease){leases.push([t,ownership]);lastLease=key;}
    // Preserve the exact order of requests, feedback and leases without a 60 Hz JSON dump.
    signature.update(JSON.stringify([t,raw,seen.feedback===raw?null:seen.feedback,effects,key,st])+"\n");
    adapter.after?.(seen,effects,record);
    return effects;
  };
  return {
    capture(){
      const v=program.visualSnapshot(), t=v.tick;
      samples++;
      if(!firstFault&&program.error)firstFault={tick:t,source:"driver",reason:program.error};
      if(scene==="S01"){
        const f=program.signals.snapshot(t).samples;
        if(f[busy[0]]?.value===true&&f[busy[1]]?.value===true)overlap++;
      }
      if(adapter.observe)adapter.observe(v,program.feedback,record);
      const w=worldOf(v.observations);
      if(!w)return;
      if(scene==="S16" && w.delivered.length>arrivals.length){
        const id=w.delivered.at(-1);
        const members=Object.entries(w.bodies).filter(([k,b]:any)=>b.active&&
          (k===id+"/body"||k.startsWith("M"+id.slice(1)+"_")))
          .map(([k,b]:any)=>[k.split("/")[0],b.pose?.position]);
        arrivals.push({id,t,members,film:w.bodies[id+"Film/body"]});
      }
      if(scene==="S03" && w.active && w.onOutfeed && w.placed.includes(w.active)){
        const q=v.observations.samples["world/state"]?.value?.bodies?.[w.active+"/body"]?.pose?.rotation;
        if(q){
          const alignment=2*(q[0]*q[0]+q[2]*q[2])-1;
          const a=orientation[w.active]??={first:t,last:t,samples:0,minDown:1};
          a.samples++; a.last=t;
          if(alignment<a.minDown){a.minDown=alignment; a.worst=t;}
        }
      }
      const relevant=program.feedback.length||samples===1||!program.needsStep();
      if(relevant && ["S01","S03","S05","S06","S08","S14"].includes(scene)){
        // Physical boundaries, independent of the controller's success state.
        const data:any={};
        for(const key of ["holding","tableMaterial","humanHome","robotHome","running","occupied",
                "robotClear","tools","held","mounts","active","grippers","stations","machine","chuck","onRobot","arms","transferring","onOutfeed","exitReady","retained","measuredAngleDeg","phase"]){
          if(w[key]!==undefined)data[key]=w[key];
        }
        if(w.inventory)data.inventory={occupancy:w.inventory.occupancy,reservations:w.inventory.reservations};
        data.counts=Object.fromEntries(Object.entries(w).filter(([,v])=>Array.isArray(v)).map(([k,v]:any)=>[k,v.length]));
        const bodies=v.observations.samples["world/state"]?.value?.bodies??w.bodies;
        if(bodies){
          const subjects=new Set(program.feedback.flatMap((f:any)=>[f.subjectId,f.payload?.fields?.material]).filter(Boolean));
          data.support=Object.fromEntries(Object.entries(bodies).filter(([id,b]:any)=>b.held||subjects.has(id.split("/")[0]))
            .map(([id,b]:any)=>[id,[b.held,b.supports,b.materialState,b.pose?.rotation]]));
        }
        points.push([t,data]);
      }
    },
    final(s:any) {
      const state=worldOf(s.observations);
      const sample=Object.entries(s.observations.samples).find(([,v]:any)=>v.value===state);
      if(sample)quality=(sample[1] as any).quality;
      const signals=Object.fromEntries(Object.entries(s.signals.samples)
        .filter(([k])=>/\/(busy|runningTag|moving|movingTag|busyTag|stopped|stoppedTag)$/i.test(k))
        .map(([k,v]:any)=>[k,[v.value,v.quality]]));
      return {firstFault,events,leases,points,overlap,steps:samples,frameHash:signature.digest("hex"),
        observationKey:sample?.[0],quality,world:state,auxiliary:sample?.[0]!=="world/state"?s.observations.samples["world/state"]?.value:undefined,
        tailFeedback:program.feedback,signals,orientation,armSamples,arrivals,
        toolState:Object.fromEntries(Object.entries(s.observations.samples).filter(([k])=>k.endsWith("/robot_state"))
          .map(([k,x]:any)=>[k,{holding:x.value?.holding,held:x.value?.held,qdot:x.value?.qdot}])),
        drivers:[...program.drivers.values()].map((d:any)=>[d.id,d.isStopped()])};
    }
  };
}
