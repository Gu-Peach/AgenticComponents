import { Worker } from "node:worker_threads"
import {writeFileSync} from "node:fs"
import {gzipSync} from "node:zlib"
import {randomInt} from "node:crypto"
import {sortingInputs} from "./observations"

const states=["idle","running","finalizing","stopping","succeeded","failed","cancelled","attention_required"]
const outcomes=["","accepted","succeeded","failed","stopped"]
const phases=["","waiting_preconditions","waiting_resources","waiting_authorization","waiting_acceptance","","running"]
const split=(x:number)=>[Math.trunc(x/20000),x%20000]
const angle=(x:number)=>split(Math.round((((x??0)%360+360)%360)*1e6))
const bool=(x:any)=>x===true?1:x===false?0:-1
const valid=(s:any,run:string,tick:number)=>s?.quality==="good"&&s.runId===run&&s.sampledTick<=tick&&tick-s.sampledTick<=1

function socketClient(job:any){
  const shared=new SharedArrayBuffer(176*4)
  const q=new Int32Array(shared)
  const link=new Worker(new URL("../plc/socket.mjs",import.meta.url),{workerData:{shared,port:job.port}})
  const wait=(from:number,to:number)=>{
    if(Atomics.load(q,0)===from)Atomics.wait(q,0,from,5000)
    if(Atomics.load(q,0)!==to)throw Error("PLC channel fault at frame "+q[2])
  }
  wait(0,1)
  const dump=Buffer.alloc((job.budget+2000)*344)
  let frames=0
  return {
    send(rx:Int32Array){
      for(let i=0;i<rx.length;i++)if(rx[i]<-32768||rx[i]>32767)throw Error("IW"+i+" overflow: "+rx[i])
      q.set(rx,8);q[2]=frames
      Atomics.store(q,0,2)
      link.postMessage(1)
      wait(2,3)
      const base=frames*344
      dump.writeUInt32LE(frames,base)
      dump.writeUInt32LE(q[1],base+4)
      for(let i=0;i<168;i++)dump.writeInt16LE(q[i+8],base+8+i*2)
      frames++
      return q.slice(128)
    },
    close:async()=>{
      await link.terminate()
      writeFileSync(job.wire,gzipSync(dump.subarray(0,frames*344),{level:4}))
    }
  }
}

function indexedInputs(rx:any,frame:any,obs:any,slots:any,plan:any,symbol:any){
  const base=obs.samples["indexing/state"],cfg=plan.indexed
  const w=base?.value
  rx[6]=+valid(base,frame.runId,frame.tick)
  if(!w)return
  const current=slots[0],dev=current?.request.device
  const error=frame.samples["trial/"+dev+"/error"]
  const transfer=w.transfers.at(-1), rotation=w.rotations.at(-1), op=w.operations.at(-1), delivered=w.delivered.at(-1)
  rx.set([current?.node??0,bool(w.stopped[dev]),symbol(w.active),+!!w.holding,symbol(w.tableMaterial),
          bool(w.humanHome),bool(w.robotHome),bool(w.retained),bool(w.onSource),bool(w.stopped[cfg.table]),
          error?.quality==="good"?+!error.value:-1,...angle(w.measuredAngleDeg),
          +(transfer?.request??0),symbol(transfer?.material),symbol(transfer?.source),symbol(transfer?.target),
          +(rotation?.request??0),symbol(rotation?.material),...angle(rotation?.measuredAngleDeg),
          +(op?.request??0),symbol(op?.material),symbol(op?.robot),symbol(op?.recipe),symbol(op?.station),
          symbol(op?.tool),symbol(op?.process),op?.dwellTicks??0,...split(op?.tick??0),
          symbol(delivered?.material),symbol(delivered?.target),...split(delivered?.tick??0),
          w.operations.length,w.delivered.length],40)
}

export function external(program:any,compiled:any,job:any,plan:any,ports:any,rules:any,registry:any){
  const socket=socketClient(job)
  const slots:any[]=[null,null], mismatches:any[]=[], guards:any[]=[], joins:any[]=[], decisions:any[]=[]
  const session=randomInt(1,30000)
  const symbols=new Map(ports.symbols.map((v:any,i:number)=>[v,i]))
  const symbol=(x:any):any=>x==null?0:symbols.get(String(x))??-1
  const runId=program.runId
  const key=(n:number,a:number)=>runId+"/"+plan.nodes[n].name+"/"+a
  const request=(n:number,a:number,r:number,cmd:any=plan.nodes[n].request)=>({
    runId,activationId:key(n,a),requestId:String(r),device:cmd.device,behavior:cmd.behavior,
    subjectId:cmd.subjectId,arguments:cmd.arguments,payload:cmd.payload})
  const active=new Map<string,any>(), leases=new Map<string,string>()
  const history:any[]=[], snapshots=new Map<string,any>()
  const sorting=plan.indexed?null:sortingInputs(program,compiled,plan,ports,registry,symbol)
  let status="running",tick=-1,stop=false,error:string|undefined,lastState="",failure:string|undefined
  const mark=(r:any,state:string,blockedBy:string[]=[])=>{
    if(!snapshots.has(r.activationId)){
      const a={id:r.activationId,node:r.activationId.split("/")[1],state,requestId:r.requestId,subjectId:r.subjectId,blockedBy}
      history.push(a);snapshots.set(a.id,a)
    }else Object.assign(snapshots.get(r.activationId),{state,blockedBy})
  }
  const resources={snapshot:()=>Object.fromEntries(leases)}
  const scheduler:any={
    runId,resources,
    get currentStatus(){return status}, get error(){return error},
    snapshot:()=>({runId,tick,status,error,activations:history,resources:resources.snapshot()}),
    cancel(){stop=true},
    advance(inbox:any){
      if(failure)throw Error(failure)
      try{
        const {frame,observations,feedback}=inbox
        if(frame.tick===tick)return []
        if(frame.tick!==tick+1||frame.runId!==runId||observations.runId!==runId||observations.tick!==frame.tick)
          throw Error("non-consecutive observation frame")
        tick=frame.tick
        if(feedback.length>4)throw Error("receipt vector overflow")
        const rx=new Int32Array(120)
        rx[0]=rx[118]=tick%30000+1;rx[1]=rx[119]=Math.floor(tick/30000)
        rx[2]=+stop;rx[3]=+(job.method!=="M-A3");rx[4]=session;rx[5]=feedback.length
        feedback.forEach((r:any,i:number)=>{
          const chunks=r.activationId.split("/")
          rx.set([+r.requestId,+chunks.at(-1),symbol(chunks.slice(1,-1).join("/")),symbol(r.device),
              symbol(r.subjectId),symbol(r.payload?.fields?.material),r.runId===runId?session:0,outcomes.indexOf(r.status)],8+i*8)
        })
        if(plan.indexed)indexedInputs(rx,frame,observations,slots,plan,symbol)
        else sorting!(rx,frame,observations,slots)
        const tx=socket.send(rx)
        if(tx[11]||tx[3]===11||!states[tx[2]])throw Error("PLC image/ledger error "+[tick,tx[3],tx[11]])
        const effects:any[]=[]
        status=states[tx[2]]
        if(tx[5]){
          const received=feedback[tx[5]-1], prior=active.get(received.device)
          mismatches.push({tick,device:received.device,expected:prior?.requestId,received:received.requestId,
              expectedSubject:prior?.subjectId,receivedSubject:received.subjectId,disposition:tx[3]===10?"reject":"discard-stale"})
        }
        if(tx[9])joins.push({tick,instance:tx[9],node:plan.nodes[tx[9]].name})
        if(tx[6]){
          const n=plan.nodes[tx[6]],i=12+(n.lane-1)*18
          const members=rules.pallets?.[n.material]?.map((x:any)=>x.material)??[n.material]
          if(tx[8]<1||tx[8]>members.length||tx[7]===0)throw Error("invalid obligation report")
          for(let j=0;j<tx[8];j++)guards.push({tick,device:n.request.device,request:String(tx[i+8]),
              subject:members[j],rule:rules.pallets?"carrier-empty":"recipe:"+rules.count_filter.recipe,
              passed:j+1<tx[8]||tx[7]===1})
        }
        for(let lane=0;lane<2;lane++){
          const i=12+lane*18, n=tx[i+6],pulse=tx[i+9]
          if(n!==(slots[lane]?.node??0))throw Error("intent changed during sample")
          if(n&&tx[i+8]){
            const entry=plan.nodes[n],command=ports.commands[tx[i+17]]
            const r=request(n,tx[i+7],tx[i+8],command)
            const fields=r.payload?.fields??{}
            const actual=[symbol(r.device),symbol(r.behavior),symbol(r.subjectId),symbol(entry.material),
               symbol(fields.source),symbol(r.arguments.target??fields.target??fields.station),r.arguments.angleTag?.value??-1]
            if(actual.some((v,k)=>v!==tx[i+10+k])||JSON.stringify(command)!==JSON.stringify(entry.request))
              throw Error("PLC command dictionary mismatch")
            if(pulse&1){
              // Decode using the returned device, payload symbol and numeric setpoint.
              r.device=ports.symbols[tx[i+10]];r.behavior=ports.symbols[tx[i+11]]
              if(r.arguments.angleTag)r.arguments={...r.arguments,angleTag:{value:tx[i+16],unit:r.arguments.angleTag.unit}}
              effects.push({kind:"submit",request:r});active.set(r.device,r)
              mark(r,"waiting_acceptance")
            }
            if(pulse&2){effects.push({kind:"cancel",request:r});mark(r,"stopping")}
            if(pulse&12){active.delete(r.device);mark(r,(pulse&4)?"succeeded":tx[3]?"failed":"cancelled")}
            if(tx[i]===n&&tx[i+4]&&!(pulse&2))mark(r,"running")
            if(tx[4]===n&&tx[3]&&!error)mark(r,tx[i]===0?"failed":"stopping",phases[tx[3]]?[phases[tx[3]]]:[])
          }
          const next=tx[i]
          slots[lane]=next?{node:next,request:request(next,tx[i+1],tx[i+2]),issued:!!tx[i+3],accepted:!!tx[i+4]}:null
        }
        // Pure projection of the PLC's active leases, never an admission decision.
        for(const [res,owner] of leases)if(!slots.some(s=>s?.issued&&s.request.activationId===owner))leases.delete(res)
        for(const s of slots)if(s?.issued)for(const name of plan.nodes[s.node].resources){
          const old=leases.get(name)
          if(old&&old!==s.request.activationId)throw Error("conflicting ownership in PLC output")
          leases.set(name,s.request.activationId)
        }
        if(tx[3]&&!error){
          const n=plan.nodes[tx[4]]
          const reason=tx[3]
          error=phases[reason]?"Deadline exceeded: "+n.name+" ("+phases[reason]+")":
              reason===5?"Sustaining evidence lost: "+n.name:
              reason===7?(feedback.find((f:any)=>f.status==="failed")?.reason??"Device action failed"):
              reason===8?"OBLIGATION "+guards.at(-1)?.rule+" "+guards.at(-1)?.subject+" before "+n.action:
              reason===9?"Independent finalization timed out":"Request identity mismatch"
        }
        const state=Array.from(tx.slice(2)).join(",")
        if(state!==lastState){decisions.push([tick,...tx.slice(2)]);lastState=state}
        return effects
      }catch(e:any){failure="PLC tick "+tick+" "+e.message; throw Error(failure)}
    }
  }
  program.scheduler=scheduler
  return {mismatches,guards:job.method==="M-A3"?undefined:guards,close:socket.close,
    summary:()=>({plc:{frames:tick+1,joins,decisions,channelError:failure,session}})}
}
