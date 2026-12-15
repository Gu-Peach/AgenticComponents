// This bundle uses the exact external port implementation. The bundler only exports its two internal classes.
import {ExternalPort, Channel} from "../external";
import {connect as native} from "../controllers";
import {faultSource} from "../faults";
import {worldOf} from "../trace";
import {ScanChannel} from "./scan";

export async function connect(context:any){
  const {job,compiled,program}=context;
  if(!["ST","B3-core"].includes(job.method))return native(context);
  const st=job.method==="ST";
  const channel:any=st?new ScanChannel(job.scene,compiled.task,compiled.subjectIds,job):new Channel(job);
  const port:any=new ExternalPort(program.process,channel,null,compiled.subjectIds);
  const fault=faultSource(job.scene,job.variant,program);
  program.scheduler=port;
  let counts:any;
  if(!st){
    channel.tick=async (complete:string[])=>{
      const frame=program.visualSnapshot();
      const seen=worldOf(frame.observations)??{};
      const slots=Object.fromEntries(port.active.map((a:any)=>[a.row.uid,
        {device:a.request.device,requestId:a.request.requestId,state:a.state}]));
      const world=Object.fromEntries(["arms","transfers","placed","operations","rotations"].map(k=>[k,seen[k]]));
      channel.child.stdin.write(JSON.stringify({complete,slots,world})+"\n");
      const answer=await channel.reader.next();
      if(answer.done)throw Error("Core exited: "+channel.stderr);
      const value=JSON.parse(answer.value);
      counts=value.checks;
      return value;
    };
  }
  let last="",scans=0;
  return {
    sync:async ()=>{
      if(port.currentStatus!=="running"||port.cancelRequested)return;
      // One scan per simulated tick. Keep only transitions in the archive.
      port.syncNeeded=true;
      await port.sync();
      scans++;
      const updates=port.controlUpdates;
      const sig=JSON.stringify(updates.at(-1).slice(1));
      if(sig===last)updates.pop();
      last=sig;
    },
    before:fault.before,observe:fault.observe,
    after(){
      if(st && !["running","finalizing","succeeded"].includes(port.currentStatus) && !channel.halted){
        channel.tick([],true);
        channel.halted=true;
      }
    },
    close:()=>st?null:channel.close(),
    summary:()=>({framework:st?"Open-Industry ST interpreter":"SkiROS2 core (offline)",
        scans,checks:counts,steps:channel.edges,halted:channel.halted,transitions:port.controlUpdates,
        injection:fault.result(),mismatches:port.mismatch}),
  };
}
