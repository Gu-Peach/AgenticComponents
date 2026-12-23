/** Open loop only. Reuse the frozen scheduler, truth evaluator and active V4 gate. */
import {ProcessScheduler} from '@/runtime/scheduler/ProcessScheduler'
import {ConditionProviders} from '@/runtime/signals/ConditionProviders'
import {evaluateCondition} from '@/runtime/signals/ConditionEvaluator'
import {native} from '../native'
import fs from 'node:fs'
const input=JSON.parse(fs.readFileSync(process.argv[2],'utf8'))
const output:any={}
for(const sc of input.micro){
  const p=sc.plan
  function from(i:number):any{
    const x=p.nodes[i]
    const n:any={id:x.name,kind:x.kind}
    if(x.request){
      const r=x.request
      n.device={kind:"ref",name:r.device};n.behavior=r.behavior
      n.arguments=Object.fromEntries(Object.entries(r.arguments).map(([k,v])=>[k,{kind:"literal",value:v}]))
      if(r.payload)n.payload={kind:"literal",value:r.payload}
    }else n.children=x.children.map(from)
    return n
  }
  const providers=new ConditionProviders()
  const proc:any={root:from(1),scope:{},actions:new Map(),providers,readers:{},
                  deadlines:p.deadlines,iterationGates:{},finalization:[]}
  let row:any
  for(const item of p.nodes.slice(1)){
    const r=item.request
    if(!r)continue
    const d=r.device
    providers.register(d+".ready",{evaluate:()=>{
      if(d==="C2")return true
      const yes=row.ready[d]
      return yes===-1?undefined:!!yes
    }})
    providers.register(d+".motion",{evaluate:()=>row.lost!==d})
    providers.register(d+".stopped",{evaluate:()=>row.still.includes(d)})
    proc.actions.set(item.action,{device:d,behavior:r.behavior,preconditions:[d+".ready"],sustaining:[d+".motion"],
       authorization:[],completion:[],release:[],stopped:[d+".stopped"],validateArguments(){},resources:()=>item.resources})
  }
  const scheduler:any=new ProcessScheduler("fixed",proc)
  const control=native({process:proc,scheduler},{subjectIds:new Map(Object.entries(p.subjectIds))},sc.rules,true)
  const trace:any[]=[]
  const assigned=new Map<string,any>()
  const world={receipts:[],deliveries:{}} as any
  for(row of sc.frames){
    const tick=row.tick
    if(row.cancel)scheduler.cancel()
    for(const ev of row.events){
      world.receipts.push(ev);world.deliveries[ev.subjectId]={handler:ev.handler,target:ev.target}
    }
    const feedback=row.feedback.map((f:any)=>{
      const r=assigned.get(f.device)
      if(!r)throw Error("receipt without request "+sc.name+" "+f.device+" "+tick)
      return {...r,status:f.status,...(f.wrong?{subjectId:"wrong-part"}:{})}
    })
    row.incoming=feedback
    const observations={tick,runId:"fixed",samples:{"world/state":{value:world}}}
    const data={frame:{runId:"fixed",tick},feedback,observations}
    control.before(data)
    const effects=scheduler.advance(data)
    control.after(data,effects)
    for(const e of effects)if(e.kind==="submit")assigned.set(e.request.device,e.request)
    const owners=Object.entries(scheduler.resources.snapshot()).filter(([k])=>k.startsWith("device/")).map(([k])=>k.slice(7)).sort()
    trace.push({tick,status:scheduler.currentStatus,effects:effects.map((e:any)=>[e.kind,e.request.device,+e.request.requestId]),owners,
        checks:control.guards.filter((c:any)=>c.tick===tick).map((c:any)=>[c.subject,c.passed])})
  }
  output[sc.name]={trace,feedback:sc.frames.map((x:any)=>x.incoming)}
}
output.truth=input.truth.map((v:any)=>v.keys.map((key:string)=>{
  const rule=input.roots[key]
  const out=evaluateCondition(rule,{frame:{tick:0}} as any,(binding:any)=>{
    const name=Object.entries(rule.bindings).find(([k,b])=>b===binding)![0]
    const value=v.values[name]
    return {value,quality:value==null?"unknown":"good",sampledTick:0,source:"fixture"} as any
  })
  return out.value===null?-1:Number(out.value)
}))
output.proofs=input.proofs.map((o:any)=>{
  const proc:any={providers:new ConditionProviders(),actions:new Map()}
  const control=native({process:proc,scheduler:{requests:{ingest(){}}}},{subjectIds:new Map()},input.weld,true)
  const weld={device:"R1",behavior:"process_material",activationId:"fixed/w/1",requestId:"3",runId:"fixed",
              subjectId:"M01",payload:{fields:{material:"M01"}}}
  control.after({},[{kind:"submit",request:weld}])
  if(o.ack)control.before({feedback:[{...weld,status:"succeeded"}],frame:{tick:12}})
  const request={runId:"fixed",device:"H1",requestId:"5",behavior:"carry_material",
                 arguments:{},payload:{fields:{material:"M01",source:"T1.slot1"}}}
  try{proc.providers.evaluate("test1/release-required-history",{tick:13,request,observations:{samples:{
      "indexing/state":{value:{operations:o.events,tableMaterial:o.held}}}}} as any)}
  catch(e:any){if(!e.message.includes('OBLIGATION'))throw e}
  return control.guards[0].passed
})
fs.writeFileSync(process.argv[3],JSON.stringify(output))
