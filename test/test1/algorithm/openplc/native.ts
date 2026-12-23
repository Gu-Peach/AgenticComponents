import {installCorrelation,installRelease,checkIdentity} from "../workbench/guard"
import {worldOf} from "../workbench/trace"

/** Only online control consumes obligations. The independent judge opens the original task. */
export function native(program:any,compiled:any,ir:any,enable:boolean) {
  const issued=new Map<string,any>(), successes=new Map<string,number>()
  const reverse=new Map([...compiled.subjectIds].map(([id,k]:any)=>[String(k),id]))
  const mismatches:any[]=[], checks:any[]=[]
  const trigger=ir.trigger, fields=ir.verify_after_count
  if(!["unload_after_operation/1","exit_after_deliveries/1"].includes(ir.template)
    ||ir.phase!=="before_submit"||ir.count_exact!==1||ir.unknown!=="block")throw Error("unsupported obligations")
  const gate={
    before(inbox:any){
      for(const r of inbox.feedback)if(r.status==="succeeded"){
        const req=issued.get(r.requestId)
        if(req&&checkIdentity(req,r))successes.set(req.requestId,inbox.frame.tick)
      }
    },
    after(_inbox:any,effects:any[]){
      for(const e of effects)if(e.kind==="submit")issued.set(e.request.requestId,e.request)
    },
    checks,
    validate(c:any){
      const r=c.request, w=worldOf(c.observations)
      if(r.behavior!==trigger.behavior)return true
      const id=reverse.get(String(r.arguments.subject_id))??r.payload?.fields?.material??r.subjectId
      function check(rule:string,subject:string,passed:boolean){
        checks.push({tick:c.tick,device:r.device,request:r.requestId,subject,rule,passed:!!passed})
        if(!passed)throw Error("OBLIGATION "+rule+" "+subject+" before "+r.device+"."+r.behavior)
      }
      if(ir.template==="unload_after_operation/1"&&r.payload.fields.source===trigger.source){
        const recipe=ir.count_filter.recipe
        const ops=w.operations.filter((o:any)=>o.material===id&&o.recipe===recipe)
        check('recipe:'+recipe,id,ir.subjects.includes(id)&&w.tableMaterial===id&&ops.length===ir.count_exact&&
          ops.every((o:any)=>{
            const old=issued.get(o.request)
            return old?.device===fields.robot && old.runId===r.runId && old.behavior==="process_material" &&
              old.payload?.fields.material===id && successes.has(o.request) && successes.get(o.request)!<=c.tick &&
              o.tick<=c.tick&&o.robot===fields.robot&&o.station===fields.station&&o.tool===fields.tool&&
              o.process===fields.process&&(!fields.positive_dwell||o.dwellTicks>0)
          }))
      }else if(ir.template==="exit_after_deliveries/1"&&r.device===trigger.device&&r.arguments.target===trigger.target){
        if(!ir.pallets[id])check("carrier-order",id,false)
        for(const item of ir.pallets[id]){
          const rec=w.receipts.filter((x:any)=>x.kind===ir.event&&x.subjectId===item.material)
          const delivery=w.deliveries[item.material]
          check("carrier-empty",item.material,rec.length===ir.count_exact&&delivery?.handler===item.handler&&delivery.target===item.target)
        }
      }
      return true
    }
  }
  installCorrelation(program.scheduler,true,mismatches)
  if(enable)installRelease(program.process,gate)
  return {before:gate.before,after:gate.after,mismatches,guards:enable?checks:undefined}
}
