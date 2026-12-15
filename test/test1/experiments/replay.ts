/**
 * One fresh Jolt world in one Node process. Uses the same preparation, drivers, observation
 * registry, commit order and fixed time step as the workbench. No browser storage is read.
 */
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync, renameSync, existsSync } from "node:fs";
import { join } from "node:path";
import { gzipSync } from "node:zlib";
import { sceneBundleSchema } from "@/contracts/scene-package";
import { compileSceneRuntime } from "@/domain/runtime/compileSceneRuntime";
import { assembleSceneRuntime } from "@/runtime/assembly/SceneRuntimeAssembler";
import { connect } from "./controllers";
import { attachTrace } from "./trace";

const read = (p: string) => JSON.parse(readFileSync(p, "utf8").replace(/^\uFEFF/,""));
const hash = (data: any) => createHash("sha256").update(data).digest("hex");
const job = read(process.argv[2]);
const { work, scene, method, variant, budget, sink } = job;
const result: any = {scene, variant, method, budget, stage:"integrity", ticks:0};
let program: any, intervention: any, log: any;
try {
  const frozen = join(work,"apps/public/scene",scene);
  const folder = job.folder || join(work,"41",scene);
  const source = (name: string) => existsSync(join(folder,name)) ? join(folder,name) : join(job.sourceDir || frozen,name);
  const bundleFile = join(folder,".generated/scene.bundle.json");
  const raw = readFileSync(bundleFile);
  result.bundle = hash(raw);
  if (job.digest && job.digest !== result.bundle) throw Error("Trial build hash changed");
  const bundle = sceneBundleSchema.parse(JSON.parse(raw.toString("utf8")));
  if (bundle.id !== scene) throw Error("Package identity mismatch");
  const goal = read(source("task-spec.json"));
  for (const [name,sha] of Object.entries(bundle.source_hashes)) {
    if (hash(readFileSync(source(name))) !== sha) throw Error("Stale package source " + name);
  }
  const data = readFileSync(source(read(source("scene.json")).model));
  if (hash(data) !== bundle.model_sha256) throw Error("Stale GLB");
  result.stage="prepare";
  const compiled = compileSceneRuntime(bundle,
    data.buffer.slice(data.byteOffset,data.byteOffset+data.byteLength) as ArrayBuffer,goal,"validation");
  result.stage="assembly";
  ({program}=await assembleSceneRuntime("trial","fixed",compiled,{conditionMode:"expression"}));
  result.stage="connect";
  intervention=await connect({program,compiled,goal,job});
  log=attachTrace(program,scene,intervention);
  result.stage="runtime";
  let iteration=0;
  program.start();
  while(program.needsStep() && iteration<budget) {
    if (intervention.sync) await intervention.sync();
    program.advance(1/60);
    iteration++;
    log.capture();
  }
  const atLimit=program.needsStep();
  if(atLimit) {
    result.limitAt = program.visualSnapshot().tick;
    result.limitState = program.scheduler.snapshot().activations.slice(-6);
    program.stop();
    for(let i=0;program.needsStep()&&i<program.process.deadlines.stop+2;i++){
      program.advance(1/60); log.capture();
    }
  }
  const s = program.snapshot();
  result.stage = "finished";
  Object.assign(result,{
    status:atLimit?"budget":s.status, stoppedAs:s.status, ticks:s.tick, error:s.error,
    deadlines:program.process.deadlines, stepper:program.stepper.snapshot(),
    resources:s.process.resources,
    conditions:s.conditions && {mode:s.conditions.mode,comparisons:s.conditions.comparisons,
                               mismatches:s.conditions.mismatches},
    activations:s.process.activations, ...log.final(s), control:intervention.summary?.(),
  });
} catch(e:any) {
  result.status="error";
  result.error=String(e?.message || e);
  result.detail=e?.stack?.split("\n").slice(1,4).map((s:string)=>s.split(/[\\/]/).at(-1));
  if (log && program) {
    try {Object.assign(result, log.final(program.snapshot()));} catch {}
  }
} finally {
  try {await intervention?.close?.();} catch(e:any) {result.closeError=String(e.message);}
  if(program){
    try {if(program.stepper.snapshot().status==="attention_required")program.discard();else program.dispose();}
    catch(e:any){result.cleanup=String(e.message);}
  }
}
const encoded=Buffer.from(JSON.stringify(result));
writeFileSync(sink+".tmp",gzipSync(encoded,{level:6}));
renameSync(sink+".tmp",sink);
console.log(JSON.stringify({status:result.status,stage:result.stage,ticks:result.ticks,
   error:result.error,digest:hash(encoded),bytes:encoded.length}));
