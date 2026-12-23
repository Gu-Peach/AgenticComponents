import {readFileSync,writeFileSync} from "node:fs";
import {bindProcess} from "@/domain/runtime/bindProcess";
import {ProcessScheduler} from "@/runtime/scheduler/ProcessScheduler";
import {ConditionProviders} from "@/runtime/signals/ConditionProviders";
import {installCorrelation,permission} from "./guard";

const rows:any[]=[];
function note(id:string,group:string,expected:any,observed:any){
  rows.push({id,group,expected,observed,pass:JSON.stringify(expected)===JSON.stringify(observed)});
}
const lit=(value:any)=>({kind:"literal",value});
const seconds=(value:number)=>({kind:"seconds",args:[lit(value)],kwargs:{}});
const call=(id:string,device="A")=>({kind:"invoke",id,device:{kind:"ref",name:device},behavior:"act",arguments:{}});
const parallel=(...children:any[])=>({kind:"par",id:"parallel",join:"all",children});
const act=(e:any,status:string)=>({...e.request,status});
const ok=(e:any)=>[act(e,"accepted"),act(e,"succeeded")];
function setup(root:any){
  const providers=new ConditionProviders();
  const facts:any={ready:true,alive:true,reached:true,stopped:true,goal:true};
  for(const id of Object.keys(facts))providers.register(id,{evaluate:()=>facts[id]});
  const process=bindProcess(root,{
    scope:{A:"A",B:"B"},actions:["A","B"].map(device=>({
      device,behavior:"act",preconditions:["ready"],authorization:[],sustaining:["alive"],
      completion:["reached"],stopped:["stopped"],release:[],resources:()=>[],validateArguments:()=>{}
    })),providers,finalization:["goal"],readers:{fact:()=>facts.test},
    deadlines:{stop:3,execution:6,preconditions:4,acceptance:4,finalization:4,collection:4}
  });
  const s:any=new ProcessScheduler("u",process);
  let t=0;
  function step(feedback:any[]=[],clock=t++){
    return s.advance({frame:{runId:"u",tick:clock,revision:0,samples:{}},feedback});
  }
  return {s,step,facts};
}
for(const row of JSON.parse(readFileSync(process.argv[2],"utf8"))){
  if(row.stage==="rejected"){
    note(row.id,"source-to-registry",row.expected,"rejected");continue;
  }
  try{
    const {step,s}=setup(row.root);
    let ticks=0;
    while(s.currentStatus==="running"&&ticks<25000){step();ticks++;}
    const snap=s.snapshot();
    const result:any={status:snap.status};
    if(row.expected.selected)result.selected=snap.activations.find((a:any)=>a.node==="choice")?.selectedChild;
    if(row.expected.at!=null)result.at=snap.tick;
    if(row.expected.bodies!=null)result.bodies=snap.activations.filter((a:any)=>a.node==="pause").length;
    if(row.expected.code)result.code=snap.error;
    note(row.id,"source-to-scheduler",row.expected,result);
  }catch(e:any){note(row.id,"source-to-scheduler",row.expected,{error:e.message});}
}
{
  const {step,s}=setup({kind:"seq",id:"order",children:[call("first"),call("next")]});
  step();const [a]=step();
  const waiting=step([act(a,"accepted")]);
  const complete=step([act(a,"succeeded")]);
  const [b]=step();step(ok(b));
  note("sequence-ack","protocol",[0,0,"2","succeeded"],[waiting.length,complete.length,b.request.requestId,s.currentStatus]);
}
{
  const {step,s}=setup(parallel(call("left"),call("right","B")));
  step();const [a,b]=step();step(ok(a));const pre=s.currentStatus;step(ok(b));
  note("parallel-join","protocol",["running","succeeded"],[pre,s.currentStatus]);
}
{
  const {step,s}=setup(parallel(call("left"),call("right","B")));
  step();const [a,b]=step();step([...ok(a),...ok(b)]);
  note("parallel-same-frame","protocol","succeeded",s.currentStatus);
}
{
  const {step,s}=setup(parallel(call("first"),call("second")));step();
  const a=step(),b=step(ok(a[0]));step(ok(b[0]));
  note("one-device","protocol",[1,1,"succeeded"],[a.length,b.length,s.currentStatus]);
}
{
  const {step,s}=setup(parallel(call("left"),{kind:"fail",id:"bad",code:"X"}));step();
  const e=step();step([act(e[0],"stopped")]);
  note("sibling-failure","protocol",["submit","cancel","failed"],[...e.map((x:any)=>x.kind),s.currentStatus]);
}
for(const mode of ["ordered","exclusive"]){
  const {step,s,facts}=setup({kind:"branch",id:"b",mode,timeout:seconds(1),otherwise:call("other"),
    cases:[{condition:{kind:"fact",args:[lit("f")],kwargs:{}},body:call("first")},
      {condition:lit(true),body:call("second")}]});
  step(); const initial=s.snapshot().activations.length;
  facts.test=false;step();note(mode+"-unknown","protocol",[1,"second"],[initial,s.snapshot().activations[0].selectedChild]);
}
{
  const {step,s}=setup({kind:"branch",id:"b",mode:"exclusive",timeout:seconds(1),
    cases:[{condition:{kind:"fact",args:[lit("f")],kwargs:{}},body:call("active")}],otherwise:call("other")});
  for(let i=0;i<=60;i++)step();
  note("unknown-timeout","protocol",["failed",60],[s.currentStatus,s.snapshot().tick]);
}
{
  const {step,s}=setup(call("a"));const [a]=step();
  const dupe=step([],0);step([{...act(a,"succeeded"),runId:"foreign"}]);const before=s.currentStatus;
  step(ok(a));note("old-run-and-same-frame","protocol",[0,"running","succeeded"],[dupe.length,before,s.currentStatus]);
}
{
  const {step,s}=setup(call("a"));const [a]=step();step([act(a,"accepted")]);s.cancel();
  const out=step([act(a,"succeeded")]);step([act(a,"stopped")]);
  note("cancel-and-complete","protocol",["cancel","cancelled",0],[out[0].kind,s.currentStatus,Object.keys(s.snapshot().resources).length]);
}
{
  const {step,s}=setup(call("a"));step();s.cancel();
  for(let i=0;i<5;i++)step();
  note("missing-stop-confirmation","protocol",["attention_required",1],[s.currentStatus,Object.keys(s.snapshot().resources).length]);
}
for(const strong of [true,false]){
  const {step,s}=setup({kind:"seq",id:"ordered",children:[call("old"),call("live")]});
  const log:any[]=[];installCorrelation(s,strong,log);
  step();const [one]=step();step(ok(one));const [two]=step();
  step([act(two,"accepted")]);step([act(one,"succeeded")]);
  const stale=s.currentStatus;
  if(strong)step([act(two,"succeeded")]);
  note(strong?"discard-stale":"ablation-by-device","identity",
       [strong?"running":"succeeded","succeeded",strong?"discard-stale":"by-device"],
       [stale,s.currentStatus,log[0]?.disposition]);
}
for(const [kind,wants] of [["valid",true],["missing",false],["duplicate",false],["wrong-piece",false],
                           ["future",false],["exempt",true],["duplicate-receipt",true]] as const){
  const spec={station:"R1",tool:"torch",point:"T1.slot1",interface:"weld"};
  const gate=permission({all:[{kind:"required_operations",recipes:kind==="exempt"?{}:{welding:spec}}]},
    new Map(),{jobs:[{material:"M"}]});
  const op={request:"a",material:kind==="wrong-piece"?"N":"M",tick:kind==="future"?8:3,recipe:"welding",
     robot:"R1",tool:"torch",station:"T1.slot1",process:"weld",dwellTicks:2};
  const previous={requestId:"a",runId:"u",device:"R1",activationId:"first",behavior:"process_material",
     arguments:{},subjectId:"M"};
  gate.after({},[{kind:"submit",request:previous}]);
  const fb={...previous,status:"succeeded"};
  gate.before({frame:{tick:3},feedback:kind==="duplicate-receipt"?[fb,fb]:[fb]});
  const request={arguments:{},device:"H1",runId:"u",behavior:"carry_material",payload:{fields:{source:"T1.slot1",material:"M"}}};
  const cell={tableMaterial:"M",operations:kind==="exempt"||kind==="missing"?[]:kind==="duplicate"?[op,op]:[op]};
  let allowed=true;
  try{gate.validate({tick:5,request,observations:{samples:{"indexing/state":{value:cell}}}});}catch{allowed=false;}
  note("permit-"+kind,"obligation",wants,allowed);
}
writeFileSync(process.argv[3],JSON.stringify(rows,null,2)+"\n");
console.log(rows.length,"micro cases",JSON.stringify(rows.filter(x=>!x.pass)));
