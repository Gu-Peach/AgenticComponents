import { createRequire } from "node:module"
import { fileURLToPath } from "node:url"
import { resolve, join } from "node:path"
import { writeFileSync, readFileSync, mkdirSync } from "node:fs"

const base = fileURLToPath(new URL(".",import.meta.url))
const ex = resolve(base,"../workbench")
const work = join(base, ".work")
const packages = resolve(base, "../../../../apps/node_modules")
const { build } = createRequire(resolve(base, "../../../../apps/package.json"))("esbuild")
mkdirSync(work,{recursive:true})
const out = join(work, "runner.mjs")
const result = await build({
  absWorkingDir: base, entryPoints:[join(ex,"replay.ts")],outfile:out,
  bundle:true,platform:"node",format:"esm",target:"node22",
  alias:{"@":join(work,"workbench/apps/src")},nodePaths:[packages],metafile:true,
  plugins:[{name:'v4-lab',setup(b){
    b.onResolve({filter:/^\.\/controllers$/},()=>({path:join(base,"controllers.ts")}))
    b.onLoad({filter:/replay\.ts$/},({path})=>{
      const src=readFileSync(path,'utf8')
      // Inspection terminates after assembly. All scoring trials retain the original step loop.
      const contents=src.replace('log=attachTrace(', 'if(job.inspect)process.exit(0);\n  log=attachTrace(')
      if(contents===src)throw Error("replay entry changed")
      return {contents,loader:'ts'}
    })
  }}],
  banner:{js:'import {createRequire as __ac_req} from "node:module";const require=__ac_req(import.meta.url);'}
})
writeFileSync(out+'.meta.json',JSON.stringify(result.metafile))
if(process.argv.includes('--checks')){
  await build({absWorkingDir:base,entryPoints:[join(base,'checks/native.ts')],
    outfile:join(work,'check-native.mjs'),platform:'node',bundle:true,format:'esm',target:'node22',
    alias:{"@":join(work,"workbench/apps/src")},nodePaths:[packages]})
}
