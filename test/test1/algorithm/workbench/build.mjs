// Bundle the exact frozen workbench into a CPU-only runner. No Next server or repo build outputs.
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { resolve, join } from "node:path";
import { writeFileSync, mkdirSync } from "node:fs";

const base = fileURLToPath(new URL(".", import.meta.url));
const work = resolve(process.env.AC1_WORK ?? join(base, ".work"));
const packages = resolve(base, "../../../../apps/node_modules");
const { build } = createRequire(resolve(base, "../../../../apps/package.json"))("esbuild");
const name = process.argv[2] || "replay";
const out = join(work, "bin", name + ".mjs");
mkdirSync(join(work, "bin"), { recursive: true });
const result = await build({
  absWorkingDir: base, entryPoints: [join(base, name + ".ts")],
  outfile: out, bundle: true, platform: "node", format: "esm", target: "node22",
  alias: { "@": join(work, "apps/src") },
  nodePaths: [packages], logLevel: "warning", metafile: true,
  banner: { js: 'import {createRequire as __ac_req} from "node:module";const require=__ac_req(import.meta.url);' }
});
writeFileSync(out + ".meta.json",JSON.stringify(result.metafile));
