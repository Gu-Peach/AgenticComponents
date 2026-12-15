/** Event-driven adapter to the actual SMACH and py_trees controllers.
 *
 * Each framework runs the hand-written program in Python. Only changes in the
 * active leaf set cross the process boundary. Arbitration, IO, precondition
 * polling, cancellation and timeouts still execute on every 1/60 s frame.
 */
import { spawn } from "node:child_process";
import { createInterface } from "node:readline";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { ResourceArbiter } from "@/runtime/scheduler/ResourceArbiter";
import { faultSource } from "./faults";
import { baselineGate } from "./handguard";

type Row=Record<string,any>;

class Channel {
  child:any;
  reader:any;
  stderr="";
  pending=false;
  closed:Promise<any>;
  constructor(job:Row){
    if(createHash("sha256").update(readFileSync(job.policy)).digest("hex")!==job.policyDigest)
      throw Error("Baseline input hash mismatch");
    this.child=spawn(job.python,["-B","-X","utf8",job.backend,job.method,job.policy],
      {windowsHide:true,stdio:["pipe","pipe","pipe"]});
    this.closed=new Promise((resolve,reject)=>{
      this.child.once("error",reject);
      this.child.once("close",resolve);
    });
    this.child.stderr.on("data",(x:any)=>{this.stderr=(this.stderr+x.toString()).slice(-1200);});
    this.child.stdin.on("error",()=>{});
    this.reader=createInterface({input:this.child.stdout,crlfDelay:Infinity})[Symbol.asyncIterator]();
  }
  async tick(complete:string[]){
    this.child.stdin.write(JSON.stringify({complete})+"\n");
    const answer=await this.reader.next();
    if(answer.done)throw Error("Framework pipe closed: "+this.stderr);
    return JSON.parse(answer.value);
  }
  async close(){
    this.child.stdin.end('{"close":true}\n');
    const code=await this.closed;
    if(code!==0)throw Error("Controller exit "+code+": "+this.stderr);
  }
}

class ExternalPort {
  readonly resources=new ResourceArbiter();
  tick=-1;
  currentStatus="running";
  error?: string;
  cancelRequested=false;
  endAt=0;
  active:Row[]=[];
  all:Row[]=[];
  requests=new Map<string,Row>();
  nextRequest=0;
  syncNeeded=true;
  completed:string[]=[];
  inbox:any;
  stopSince=-1;
  frames=0;
  controlUpdates:any[]=[];
  mismatch:Row[]=[];
  held:any;
  constructor(readonly process:Row, readonly channel:Channel, readonly plus:any,
              readonly materials:Map<string,number>){
    if(Object.keys(process.iterationGates||{}).length)throw Error("Unsupported iteration gate on external adapter");
  }
  async sync(){
    if(this.currentStatus!=="running"||this.cancelRequested||!this.syncNeeded)return;
    const {active,finished}=await this.channel.tick(this.completed);
    this.controlUpdates.push([this.tick+1,this.completed,active.map((s:Row)=>s.uid),finished]);
    this.completed=[];
    this.syncNeeded=false;
    if(finished){
      if(this.active.some(a=>a.state!=="succeeded")||active.length)throw Error("Premature framework terminal");
      this.active=[];
      this.currentStatus="finalizing";this.endAt=this.tick+1;return;
    }
    if(!active.length)throw Error("No enabled framework state");
    const next=active.map((row:Row)=>{
      const existing=this.active.find(k=>k.row.uid===row.uid);
      if(existing)return existing;
      const a:Row={id:"fixed/"+row.name+"/"+(this.all.length+1),node:row.name,row,
        state:"pending",started:this.tick+1,blockedBy:[]};
      this.all.push(a);
      if(row.delay_ms!=null)return a;
      const binding=this.process.actions.get(row.device+"."+row.behavior);
      if(!binding)throw Error("Unregistered skill "+row.device+"."+row.behavior);
      const args=row.arguments,payload=row.payload;
      const subject=args.subject_id??args.material??payload?.fields.material;
      a.binding=binding;
      a.request=Object.freeze({runId:"fixed",activationId:a.id,requestId:String(++this.nextRequest),
        device:row.device,behavior:row.behavior,subjectId:subject===undefined?undefined:String(subject),
        arguments:args,payload});
      a.scope={...this.process.scope,arguments:args,payload};
      return a;
    });
    if(this.active.some(a=>a.state!=="succeeded" && !next.includes(a)))throw Error("Framework abandoned active leaf");
    this.active=next;
  }
  cancel(){this.cancelRequested=true;}
  nodeForActivation(id:string){return this.all.find(a=>a.id===id)?.node;}
  private subject(a:Row){
    if(a?.request?.payload?.fields?.material)return a.request.payload.fields.material;
    return [...this.materials].find(([,i])=>i===a?.request?.arguments.subject_id)?.[0];
  }
  private context(a?:Row,phase?:string){
    const request=a?.request;
    return {nodeId:a?.node,activationId:a?.id,request,frame:this.inbox.frame,
      observations:this.inbox.observations,tick:this.tick,scope:a?.scope??this.process.scope,phase,
      requestState:request?{accepted:!!a?.accepted,outcome:a?.outcome,stopped:!!a?.stopped}:undefined,
      owns:(key:string)=>!!a&&this.resources.owns(a.id,key),
      successfulPredecessor:(node:string)=>{
        const last=this.all.findLast(x=>x.state==="succeeded" && x.node===node &&
          this.subject(x)===this.subject(a!));
        return last?{activationId:last.id,requestId:last.request.requestId}:undefined;
      }};
  }
  private ready(a:Row,k:string,phase:string){
    const evidence=this.context(a,phase);
    const failed=a.binding[k].filter((id:string)=>this.process.providers.evaluate(id,evidence)!==true);
    if(failed.length)a.blockedBy.push(...failed);
    return !failed.length;
  }
  private receive(f:Row){
    const fromSlot=this.active.find(a=>a.sent!==undefined&&a.accepted&&!a.outcome&&a.request?.device===f.device);
    const a=this.requests.get(f.requestId);
    if(f.runId!=="fixed"||!a)return;
    const req=a.request;
    if(f.status==="succeeded"&&fromSlot&&fromSlot!==a){
      this.mismatch.push({tick:this.tick,device:f.device,received:f.requestId,expected:fromSlot.request.requestId,
                          disposition:"discard-stale"});
      return;
    }
    if(req.activationId!==f.activationId||req.device!==f.device||
      (f.subjectId!=null&&req.subjectId!==f.subjectId)||
      (f.payload?.fields?.material!=null&&f.payload.fields.material!==req.payload?.fields?.material)){
      this.mismatch.push({tick:this.tick,device:f.device,received:f.requestId,expected:req.requestId,disposition:"reject"});
      throw Error("MISMATCH "+f.device+" expected "+req.requestId+" at "+a.node);
    }
    if(f.status==="stopped")a.stopped=true;
    if(f.status==="accepted")a.accepted=true;
    if(f.status==="failed"||f.status==="succeeded"){
      if(f.status==="succeeded"&&!a.accepted)throw Error("Completion before acceptance");
      if(a.outcome&&a.outcome!==f.status)throw Error("Conflicting device outcomes");
      a.outcome=f.status;a.reason=f.reason;
    }
  }
  private timeout(a:Row,stage:string,origin:number){
    if(this.tick-origin>=this.process.deadlines[stage])
      throw Error("Deadline exceeded: "+a.node+" ("+a.state+")");
  }
  private finish(a:Row){
    this.resources.release(a.id);
    a.state="succeeded";
    this.completed.push(a.row.uid);
    this.syncNeeded=true;
  }
  private poll(a:Row,out:Row[]){
    if(a.state==="succeeded")return;
    a.blockedBy=[];
    if(a.row.delay_ms!=null){
      if(this.tick-a.started>=Math.ceil(a.row.delay_ms*60/1000))this.finish(a);
      return;
    }
    const req=a.request;
    if(a.sent===undefined){
      if(!a.validated){
        a.binding.validateArguments(req.arguments,req.payload);
        a.validated=true;
      }
      if(!this.ready(a,"preconditions","precondition")){
        this.resources.release(a.id);a.state="waiting_preconditions";
      }else{
        const keys=["device/"+req.device,...a.binding.resources(this.context(a),req.arguments)];
        if(!this.resources.acquire(a.id,keys)){
          a.state="waiting_resources";
        }else if(!this.ready(a,"authorization","authorization")){
          this.resources.release(a.id);a.state="waiting_authorization";
        }else{
          this.plus?.check(this.context(a),this.requests);
          a.sent=this.tick;a.state="waiting_acceptance";
          this.requests.set(req.requestId,a);
          out.push({kind:"submit",request:req});return;
        }
      }
      this.timeout(a,"preconditions",a.started);return;
    }
    if(a.outcome==="failed")throw Error(a.reason||"Device failure");
    if(!a.accepted){this.timeout(a,"acceptance",a.sent);return;}
    a.state="running";
    if(!this.ready(a,"sustaining","sustaining"))throw Error("Sustaining evidence lost: "+a.node);
    if(a.outcome==="succeeded"){
      a.state="verifying_completion";
      if(this.ready(a,"completion","completion")&&this.ready(a,"release","release")){
        this.finish(a);return;
      }
    }
    this.timeout(a,"execution",a.sent);
  }
  private halt(reason?:string){
    this.error??=reason;
    if(this.stopSince<0)this.stopSince=this.tick;
    this.currentStatus="stopping";
  }
  advance(inbox:Row){
    this.inbox=inbox;
    // A driver can reject a dispatch before physics advances. The stop path then
    // presents the same frame once more. A repeated scan must not reissue a command.
    if(inbox.frame.tick===this.tick)return [];
    if(inbox.frame.tick!==this.tick+1)throw Error("Non-consecutive controller clock");
    this.tick++;
    const out:Row[]=[];
    try{
      for(const f of inbox.feedback)this.receive(f);
      if(this.cancelRequested)this.halt();
      if(this.currentStatus==="running")for(const a of this.active)this.poll(a,out);
      if(this.currentStatus==="finalizing"){
        // All controllers must satisfy the same cell-level final interlock.
        if(this.process.providers.all(this.process.finalization,this.context(undefined,"finalization"))===true)
          this.currentStatus="succeeded";
        else if(this.tick-this.endAt>=this.process.deadlines.finalization)
          throw Error("Independent finalization timed out");
      }
    }catch(e:any){this.halt(String(e.message));}
    if(this.currentStatus==="stopping"){
      let done=true;
      for(const a of this.active){
        if(a.state==="succeeded")continue;
        if(a.sent!==undefined){
          if(!a.cancelled){out.push({kind:"cancel",request:a.request});a.cancelled=true;}
          a.state="stopping";
          if(!a.stopped || !this.ready(a,"stopped","stopped")){done=false;continue;}
        }
        a.state=this.error?"failed":"cancelled";
        this.resources.release(a.id);
      }
      if(done)this.currentStatus=this.error?"failed":"cancelled";
      else if(this.tick-this.stopSince>=this.process.deadlines.stop)this.currentStatus="attention_required";
    }
    return out;
  }
  snapshot(){
    return {runId:"fixed",tick:this.tick,status:this.currentStatus,error:this.error,
      resources:this.resources.snapshot(),activations:this.all.map(a=>({
        id:a.id,node:a.node,state:a.state,requestId:a.request?.requestId,subjectId:a.request?.subjectId,
        blockedBy:a.blockedBy}))};
  }
}

export async function external({program,compiled,goal,job}:any){
  const plus=job.method.endsWith("+")?baselineGate(goal,compiled.task,compiled.subjectIds):null;
  const channel=new Channel(job);
  const port=new ExternalPort(program.process,channel,plus,compiled.subjectIds);
  // No traversal, evaluation, or scheduling of the workbench process tree for B1/B2.
  program.scheduler=port;
  const faults=faultSource(job.scene,job.variant,program);
  return {sync:()=>port.sync(),before:faults.before,observe:faults.observe,
    close:()=>channel.close(),summary:()=>({framework:job.method.startsWith("B1")?"SMACH 3.0.3":"py_trees 2.3.0",
      injection:faults.result(),guards:plus?.rows,mismatches:port.mismatch,transitions:port.controlUpdates})};
}
