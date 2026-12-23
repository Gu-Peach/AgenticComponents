// Resolve exactly the installed workbench dependencies, without invoking Next or writing to apps.
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { join, resolve } from "node:path";
import { mkdirSync } from "node:fs";
const base = fileURLToPath(new URL(".", import.meta.url));
const apps = resolve(base, "../../../../../apps");
const { build } = createRequire(join(apps, "package.json"))("esbuild");
const out = resolve(base, "../../.work/bin");
mkdirSync(out, {recursive: true});
await build({
  absWorkingDir: base, entryPoints: ["worker.ts"], outfile: join(out, "worker.mjs"),
  platform: "node", target: "node22", format: "esm", bundle: true,
  nodePaths: [join(apps, "node_modules")], alias: {"@": join(apps, "src")},
  banner: { js: 'import {createRequire as __getReq} from "node:module";const require=__getReq(import.meta.url);' }
});
