import {external} from "./external";
import {installCorrelation,installRelease,permission} from "./guard";
import {faultSource} from "./faults";

/** This module is used only in the isolated experiment bundle. */
export async function connect({program,compiled,goal,job}:any): Promise<any>{
  const {scene,method,variant}=job;
  if(method.startsWith("B"))return external({program,compiled,goal,job});
  const faults=faultSource(scene,variant,program);
  const extended=method!=="M0";
  const history=extended && method!=="M-A3" ? permission(goal,compiled.subjectIds,compiled.task) : null;
  const mismatches:any[]=[];
  if(history)installRelease(program.process,history);
  if(extended)installCorrelation(program.scheduler,method!=="M-A2",mismatches);
  return {
    before(inbox:any,record:any){
      const seen=faults.before(inbox,record);
      history?.before(seen);
      return seen;
    },
    after:history?.after,observe:faults.observe,
    summary:()=>({injection:faults.result(),guards:history?.checks,mismatches}),
  };
}
