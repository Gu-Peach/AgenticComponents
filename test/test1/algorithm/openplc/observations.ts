
/** Physical observation readers for sorting. The only mutable state here is
 * a receipt-stream cursor. The ST consumer owns counters, leases and authorization. */
export function sortingInputs(program:any,compiled:any,plan:any,ports:any,registry:any,symbol:any){
  const robots=[...compiled.robots.keys()].sort()
  const conveyors=[...compiled.devices.values()].filter((d:any)=>d.contract.device_type==="conveyor")
      .map((d:any)=>d.instance_id).sort()
  if(robots.length!==2||conveyors.length!==4)throw Error("unexpected physical cell layout "+[robots,conveyors])
  const forms=new Map<string,any[]>()
  for(const [action,slots] of Object.entries(ports.condition_inputs)){
    forms.set(action,Object.entries(slots as any).map(([name,slot]:any)=>{
      const {reader,condition}=registry.get(slot.rule)
      return {...slot,name,binding:condition.bindings[name],reader,
        early:slot.phases.some((p:string)=>p==="preconditions"||p==="authorization"),
        ongoing:slot.phases.some((p:string)=>p==="sustaining"||p==="completion"||p==="release")}
    }))
  }
  let consumed=0
  const double=Buffer.alloc(8)
  function pack(rx:any,offset:number,slot:any,m:any){
    const v=m?.value,ok=m?.quality==="good"
    if(slot.kind==="boolean")rx[offset]=ok&&typeof v==="boolean"?+v:-1
    else if(slot.kind==="string"){
      // A valid mode outside the frozen equality vocabulary is different, not missing.
      const id=ok&&typeof v==="string"?symbol(v):null
      rx[offset]=id==null?-1:id<0?32767:id
    }
    else if(slot.kind==="number"){
      if(!ok||!Number.isFinite(v)){rx[offset]=-1;return}
      rx[offset]=1
      double.writeDoubleBE(v===0?0:v)
      // Exact monotone binary64 encoding. Quality is an independent leading word.
      for(let j=0;j<4;j++){
        const mask=v<0?65535:j===0?32768:0
        rx[offset+1+j]=(double.readUInt16BE(2*j)^mask)-32768
      }
    }else throw Error("unbound scalar type")
  }
  return (rx:Int32Array,frame:any,observations:any,slots:any[])=>{
    const cell=observations.samples["world/state"],w=cell?.value
    rx[6]=+(!!w&&cell.quality==="good"&&cell.runId===frame.runId&&cell.sampledTick<=frame.tick&&frame.tick-cell.sampledTick<=1)
    if(rx[6]){
      if(w.receipts.length<consumed||w.receipts.length-consumed>2)throw Error("physical receipt cursor invalid")
      rx[96]=w.receipts.length-consumed
      for(let i=0;i<rx[96];i++){
        const r=w.receipts[consumed++],d=w.deliveries[r.subjectId]
        rx.set([r.sequence,r.kind==="material_delivered"?1:r.kind==="carrier_departed"?2:0,
           r.runId===frame.runId?rx[4]:0,symbol(r.subjectId),symbol(d?.handler),symbol(d?.target)],97+i*6)
      }
      robots.forEach((id,i)=>rx[109+i]=+!!w.robotClear[id])
      conveyors.forEach((id,i)=>{
        const s=frame.samples["trial/"+id+"/runningTag"]
        rx[111+i]=s?.quality==="good"?+(s.value===false):-1
      })
    }
    for(let lane=0;lane<2;lane++){
      const h=slots[lane]
      if(!h)continue
      const n=plan.nodes[h.node],r=h.request,base=40+28*lane
      const context:any={request:r,tick:frame.tick,frame,observations,nodeId:n.name,activationId:r.activationId,
          scope:{...program.process.scope,...n.variables,arguments:r.arguments,payload:r.payload},
          owns:()=>{throw Error("unmapped authorization")}}
      rx[base]=h.node
      const keys=plan.actions[n.action].stopped
      rx[base+1]=+keys.every((k:string)=>program.process.providers.evaluate(k,{...context,phase:"stopped"})===true)
      for(const s of forms.get(n.action)!){
        if(!(h.issued?s.ongoing:s.early))continue
        const i=base+s.offset
        const read=(c:any)=>{
          try{return s.reader(s.binding,c)}
          catch(e:any){if(e.message==="unmapped authorization")throw e;return undefined}
        }
        if(s.split_success){
          // Evaluate both physical alternatives, without sending a completion decision.
          pack(rx,i,s,read({...context,requestState:{}}))
          pack(rx,i+1,s,read({...context,requestState:{outcome:"succeeded"}}))
        }else if(s.split_lease){
          // Factor out acceptance and ownership. Only the support/receipt term is sampled.
          pack(rx,i,s,read({...context,owns:()=>true,requestState:{accepted:true}}))
        }else pack(rx,i,s,read(context))
      }
    }
  }
}
