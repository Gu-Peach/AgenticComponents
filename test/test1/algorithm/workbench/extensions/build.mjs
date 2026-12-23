// Reuse the tested physical channel and device adapter. Only expose adapter classes and select a different controller factory.
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { resolve, join } from "node:path";
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
const base = fileURLToPath(new URL("../", import.meta.url));
const work = resolve(process.env.AC1_WORK ?? join(base, ".work"));
const packages = resolve(base, "../../../../apps/node_modules");
const { build } = createRequire(resolve(base, "../../../../apps/package.json"))("esbuild");
const plc = resolve(process.env.AC1_ST_HOME ?? join(base,"../../../../../Open-Industry"));
const out = join(work, "bin", "extras.mjs");
mkdirSync(join(work, "bin"), { recursive: true });
const result = await build({
  absWorkingDir: base, entryPoints: [join(base, "replay.ts")],
  outfile: out, bundle: true, platform: "node", format: "esm", target: "node22",
  alias: { "@": join(work, "apps/src"), "@plc":join(plc,"src/plc") },
  nodePaths: [packages], logLevel: "warning", metafile: true,
  banner: { js: 'import {createRequire as __ac_req} from "node:module";const require=__ac_req(import.meta.url);' },
  plugins:[{name:"experiment-entry", setup(es){
    es.onLoad({filter:/[\\/]replay\.ts$/},ctx=>ctx.path===join(base,"replay.ts")?
      {contents:readFileSync(ctx.path,"utf8").replace('from "./controllers"','from "./extensions/controllers"'),loader:"ts"}:undefined);
    es.onLoad({filter:/[\\/]external\.ts$/},ctx=>ctx.path===join(base,"external.ts")?
      {contents:readFileSync(ctx.path,"utf8")+"\nexport {ExternalPort,Channel};",loader:"ts"}:undefined);
  }}]
});
writeFileSync(out + ".meta.json",JSON.stringify(result.metafile));
