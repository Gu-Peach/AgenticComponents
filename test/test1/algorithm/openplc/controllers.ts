import {ConditionProviders} from "@/runtime/signals/ConditionProviders"
import {evaluate,UNKNOWN} from "@/runtime/scheduler/expressions"
import {writeFileSync,readFileSync} from "node:fs"
import {join} from "node:path"
import {gzipSync} from "node:zlib"
import {faultSource} from "../workbench/faults"
import {native} from "./native"
import {external} from "./bridge"

const records = new WeakMap<any,Map<string,any>>()
const proto:any=ConditionProviders.prototype
const register=proto.registerExpression
proto.registerExpression=function(condition:any,reader:any,legacy:any) {
  if(!records.has(this))records.set(this,new Map())
  records.get(this)!.set(condition.key,{condition,reader})
  return register.call(this,condition,reader,legacy)
}
const phases=["preconditions","authorization","sustaining","completion","release","stopped"]

/** Partial evaluation is restricted to frozen data and the lexical bindings of bounded repeats.
 * The PLC executes the tree, including branch activation, repeat boundaries and joins. */
function extract({program,compiled,job}:any){
  const proc=program.process, index=compiled.indexedProcessing
  const conds=records.get(proc.providers)!
  const nodes:any[]=[null], actions:any={}, rules:any={}
  if(Object.keys(proc.iterationGates).length)throw Error("unsupported iteration gate")
  const val=(e:any,scope:any)=>{
    const v=evaluate(e,{scope} as any,proc.readers)
    if(v===UNKNOWN)throw Error("live expression requires an ST input")
    return v
  }
  function walk(n:any,scope:any,parent:number,lane:number,parallel:boolean,round:number):number{
    const id=nodes.length
    const row:any={id,name:n.id,kind:n.kind,parent,lane,round,children:[]}
    nodes.push(row)
    if(n.kind==="seq"||n.kind==="par"){
      if(n.kind==="par"&&(parallel||n.children.length!==2))throw Error("requires two disjoint lanes")
      row.children=n.children.map((c:any,i:number)=>walk(c,scope,id,n.kind==="par"?i+1:lane,parallel||n.kind==="par",round))
    }else if(n.kind==="repeat"){
      const items=val(n.over,scope), bound=val(n.limit,scope)
      if(!Array.isArray(items)||!items.length||items.length>bound||bound>10000)throw Error("unbounded collection")
      row.bind=n.bind
      row.children=items.map((item:any,i:number)=>walk(n.body,{...scope,[n.bind]:item},id,lane,parallel,i+1))
    }else if(n.kind==="invoke"){
      const device=n.device.name, behavior=n.behavior, key=device+"."+behavior
      const b=proc.actions.get(key)
      const args=Object.fromEntries(Object.entries(n.arguments).map(([k,e])=>[k,val(e,scope)]))
      const payload=n.payload?val(n.payload,scope):undefined
      b.validateArguments(args,payload)
      const subject=args.material??args.subject_id??payload?.fields?.material
      const request={device,behavior,subjectId:subject==null?undefined:String(subject),arguments:args,payload}
      row.request=request
      row.action=key
      row.variables=Object.fromEntries(Object.entries(scope).filter(([k])=>!Object.hasOwn(proc.scope,k)))
      row.material=payload?.fields?.material??[...compiled.subjectIds].find(([,num]:any)=>num===args.subject_id)?.[0]??row.variables.job?.material
      const resources=index?["device/"+index.human,"device/"+index.table,"device/"+index.robot,
          "location/"+index.slot,"subject/"+row.material]:
          b.resources({request,scope:{...scope,arguments:args,payload}},args)
      row.resources=[...new Set(["device/"+device,...resources])].sort()
      actions[key]=Object.fromEntries(phases.map(p=>[p,b[p]]))
      for(const phase of phases)for(const k of b[phase]){
        const cond=conds.get(k)?.condition
        if(!cond&&phase!=="stopped")throw Error("unmapped "+k)
        if(cond)rules[k]=cond
      }
    }else throw Error("unsupported "+n.kind)
    return id
  }
  walk(proc.root,proc.scope,0,1,false,0)
  const indexed=index&&{human:index.human,table:index.table,robot:index.robot,
    slot:index.slot,indexing:index.indexing,tolerance:compiled.devices.get(index.table).parameters.angle_tolerance_deg,
    jobs:index.jobs}
  const data={schema:'acv4-bound-tree/1',nodes,actions,rules,deadlines:proc.deadlines,indexed,
    subjectIds:Object.fromEntries(compiled.subjectIds)}
  writeFileSync(join(job.pack,"plan.json"),JSON.stringify(data,null,2)+"\n")
  console.log("extracted",nodes.length-1,"nodes",Object.keys(rules).length,"condition roots")
}
export async function connect(args:any) {
  if(args.job.inspect)return extract(args)
  const {program,compiled,job}=args
  const read=(name:string)=>JSON.parse(readFileSync(join(job.pack,name),"utf8"))
  const rules=read("obligations.json")
  const faults=faultSource(job.scene,job.variant,program)
  const busy:any[]=[], motion:any[]=[], cell:any[]=[]
  const steps=Buffer.alloc((job.budget+2000)*4)
  let previousCell="",stepStart=0n,nSteps=0
  const ctl:any=job.backend==="N"?native(program,compiled,rules,job.method!=="M-A3"):
    job.backend==="P"?external(program,compiled,job,read("plan.json"),read("ports.json"),rules,records.get(program.process.providers)):null
  if(!ctl)throw Error("unknown backend")
  let prev="",previous=""
  return {
    before(inbox:any,record:any){
      if(!stepStart)stepStart=process.hrtime.bigint()
      const seen=faults.before(inbox,record)
      ctl.before?.(seen)
      return seen
    },
    after:ctl.after,
    observe(v:any,feedback:any[],record:any){
      if(stepStart){
        const ns=Number(process.hrtime.bigint()-stepStart)
        steps.writeUInt32LE(ns,4*nSteps++)
        stepStart=0n
      }
      const f=program.signals.snapshot(v.tick).samples
      if(job.scene==="S01"){
        const flags=["R1","R2"].map(x=>f["trial/"+x+"/busy"]?.value===true?1:0)
        if(prev!==flags.join("")){busy.push([v.tick,...flags]);prev=flags.join("")}
      }else{
        const w=v.observations.samples["indexing/state"]?.value
        if(w){
          const facts=[w.active,w.holding,w.tableMaterial,w.retained,w.humanHome,w.robotHome,w.onSource,
            w.stopped,w.operations.length,w.delivered.length,v.observations.samples["indexing/state"].quality]
          const sig=JSON.stringify(facts)
          if(sig!==previousCell){cell.push([v.tick,...facts]);previousCell=sig}
        }
        const angle=w?.measuredAngleDeg
        if(w&&previous!==String(angle)){motion.push([v.tick,angle,w.tableMaterial]);previous=String(angle)}
      }
      faults.observe(v,feedback,record)
    },
    summary:()=>({injection:faults.result(),guards:ctl.guards,mismatches:ctl.mismatches,busy,motion,cell,...ctl.summary?.()}),
    close:async()=>{
      await ctl.close?.()
      writeFileSync(join(job.sink,"..","steps.gz"),gzipSync(steps.subarray(0,4*nSteps),{level:4}))
    }
  }
}
