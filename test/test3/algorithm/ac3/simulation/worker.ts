/** One model-independent validation run. No reference bundle, online repair or identity remapping. */
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { gzipSync } from "node:zlib";
import { join } from "node:path";
import { sceneBundleSchema } from "@/contracts/scene-package";
import { compileSceneRuntime } from "@/domain/runtime/compileSceneRuntime";
import { assembleSceneRuntime } from "@/runtime/assembly/SceneRuntimeAssembler";
import { attachTrace, worldOf } from "../../../../test1/algorithm/workbench/trace";
import { faultSource } from "../../../../test1/algorithm/workbench/faults";

const sha = (x: any) => createHash("sha256").update(x).digest("hex");
const read = (f: string) => JSON.parse(readFileSync(f,"utf8").replace(/^\uFEFF/,""));
const job = read(process.argv[2]);
const {scene, folder, condition, budget} = job;
const result: any = {scene, variant:"O", condition, stage:"integrity", ticks:0};
let program: any, log: any;
const started = performance.now();
function check(ok: unknown, why: string) {
  if (!ok) throw Error(why);
}

try {
  const raw = readFileSync(join(folder, ".generated/scene.bundle.json"));
  check(sha(raw) === job.bundle, "Bundle changed");
  const bundle = sceneBundleSchema.parse(JSON.parse(raw.toString("utf8")));
  check(bundle.id === scene, "Scene mismatch");
  const goal = read(join(folder,"task-spec.json"));
  for (const [name,digest] of Object.entries(bundle.source_hashes)) {
    check(sha(readFileSync(join(folder,name))) === digest, "Source changed "+name);
  }
  const data = readFileSync(join(folder,read(join(folder,"scene.json")).model));
  check(sha(data)===bundle.model_sha256, "Wrong GLB");
  const bodyHash = () => sha(JSON.stringify(bundle.process));
  result.program = bodyHash();
  result.source = bundle.source_hashes["process.py"];
  result.goal = bundle.source_hashes["task-spec.json"];
  result.sites = job.targets.map((t:any) => {
    const dev = bundle.devices.find((d:any)=>d.instance_id===t.controller);
    const site = t.sorting ? bundle.sorting_station?.position_m : dev?.locations[t.reference]?.position;
    check(JSON.stringify(site)===JSON.stringify(t.position_m), "Wrong point "+t.reference);
    return {device:t.controller, ref:t.sorting?"scene.sorting":t.reference, position:site};
  });
  if (condition.parameter) {
    const d = bundle.devices.find((v:any)=>v.instance_id===condition.device);
    const value = d?.parameters[condition.parameter];
    check(value===condition.value,"Parameter overlay missing");
    result.parameter={device:condition.device,key:condition.parameter,value};
  }
  result.centers = {};
  for (const t of job.targets) {
    const dev:any=bundle.devices.find((d:any)=>d.instance_id===t.payload);
    const {bounds,world_position:p}=dev.geometry;
    result.centers[t.payload]=t.kind==="handoff" ? [0,0,0] :
      p.map((v:number,i:number)=>(bounds.min[i]+bounds.max[i])*0.5-v);
  }
  result.stage="prepare";
  const compiled:any=compileSceneRuntime(bundle,data.buffer.slice(data.byteOffset,data.byteOffset+data.byteLength),goal,"validation");
  // External feed assignment from frozen inventory, independent of submitted DSL.
  if(job.feeds.length) {
    const cfg=compiled.layerPackaging;
    check(cfg && cfg.plans.length===job.feeds.length,"Packaging layout");
    cfg.bufferOrder="by_group";
    cfg.plans.forEach((plan:any,i:number)=>{
      check(plan.groups.length===job.feeds[i].length, "Grip count");
      plan.groups.forEach((g:any,j:number)=>{g.source=job.feeds[i][j];});
    });
    result.feeds=cfg.plans.map((p:any)=>p.groups.map((g:any)=>g.source));
  }
  if(job.height != null){
    const heights = Array.from(compiled.warehouse.materials.values(), (m:any)=>m.size[1]);
    check(heights.length && heights.every(v=>Math.abs(v-job.height)<1e-6),"Warehouse height mismatch");
    result.heights=heights;
  }
  result.stage="assembly";
  const assembled:any = await assembleSceneRuntime("trial","fixed",compiled,{conditionMode:"expression"});
  program=assembled.program;
  check(result.program===bodyHash(),"Program modified during preparation");
  result.stage="runtime";
  const adapter=faultSource(scene, condition.fault || "O", program);
  log=attachTrace(program,scene,adapter);
  let intervention:any;
  const positions:any[]=[];
  program.start();
  while(program.needsStep() && result.ticks<budget) {
    program.advance(1/60);
    result.ticks++;
    log.capture();
    if(program.feedback.some((f:any)=>f.status==="succeeded") && result.sites.length) {
      const snap=program.visualSnapshot();
      const obs=snap.observations.samples;
      const poses:any={};
      for(const [id,b] of Object.entries<any>(obs["world/state"]?.value?.bodies || {})){
        if(b.active && id.endsWith("/body") && b.pose) poses[id.split("/")[0]]={p:b.pose.position,q:b.pose.rotation};
      }
      positions.push({tick:snap.tick, requests:program.feedback.filter((f:any)=>f.status==="succeeded")
        .map((f:any)=>f.requestId),poses});
    }
    if (condition.trigger && !intervention && program.needsStep()){
      const snap=program.visualSnapshot();
      const w=worldOf(snap.observations);
      const match = condition.trigger==="receiver_holds" ? !!w?.arms?.R2?.held :
        condition.trigger==="processing" ? w?.phase?.R1==="process" :
        condition.trigger==="index_loaded" ? w?.phase?.T1==="index" && w?.measuredAngleDeg>=45 && w?.measuredAngleDeg<170 && !!w?.tableMaterial :
        condition.trigger==="mainline_running" ? program.signals.snapshot(snap.tick).samples["trial/C2/runningTag"]?.value===true : false;
      if(match){
        intervention={tick:snap.tick,kind:condition.trigger,held:w.arms?.R2?.held??w.tableMaterial,
                      angle:w.measuredAngleDeg,receiptCount:w.receipts?.length};
        program.stop();
      }
    }
  }
  const limit=program.needsStep();
  if(limit) {
    program.stop();
    for(let i=0; program.needsStep() && i<program.process.deadlines.stop+2; i++)
      program.advance(1/60);
  }
  const s=program.snapshot();
  Object.assign(result,{stage:"finished",status:limit?"budget":s.status,stoppedAs:s.status,
    error:s.error,resources:s.process.resources,activations:s.process.activations,
    stepper:program.stepper.snapshot(),positions, ...log.final(s),
    control:{injection:intervention??adapter.result()},
    programAfter:bodyHash()});
  if(assembled.packagingEvidence) result.packaging=assembled.packagingEvidence();
  check(result.program===result.programAfter,"Runtime changed the program");
} catch(e:any){
  result.status="error";
  result.error=String(e?.message || e);
  result.detail=e?.stack?.split("\n").slice(1,5).map((s:string)=>s.split(/[\\/]/).at(-1));
} finally {
  if(program) {
    try {
      if(program.needsStep()){
        program.stop();
        for(let i=0; program.needsStep() && i<1200; i++) program.advance(1/60);
      }
      if(program.stepper.snapshot().status==="attention_required") program.discard();
      else program.dispose();
    } catch(e:any) {result.cleanup=String(e.message);}
  }
  result.seconds=(performance.now()-started)/1000;
  writeFileSync(job.sink,gzipSync(Buffer.from(JSON.stringify(result)), {level:6}));
  console.log(JSON.stringify({status:result.status,ticks:result.ticks,error:result.error}));
}
