/* Use the Editor v4 headless ST build step without starting its GUI or Web API. */
import {createRequire} from 'node:module'
import {createHash} from 'node:crypto'
import {resolve, dirname, join} from 'node:path'
import {fileURLToPath} from 'node:url'
import fs from 'node:fs'
const require = createRequire(import.meta.url)
const base = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const work = join(base, '.work')
const editor = join(work, 'upstream/editor/src')
const compiler = join(work, 'upstream/compiler')
const outfile = join(work, 'program-build.cjs')
const esbuild = require(join(base, '../../../../apps/node_modules/esbuild'))
await esbuild.build({
  entryPoints:[join(editor,'backend/shared/library/program-build-pipeline.ts')],
  platform:'node', target:'node22', format:'cjs', bundle:true, outfile,
  alias:{'@root':editor, strucpp:join(compiler,'dist/index.js')},
})
const {runProgramBuildPipeline} = require(outfile)
for (const dir of process.argv.slice(2)) {
  const source = fs.readFileSync(join(dir, 'program.st'), 'utf8')
  const md5 = createHash('md5').update(source).digest('hex')
  const result = runProgramBuildPipeline({source, md5, pous:[], libraries:[],
    missingLibraries:[], hasCBlocks:false, separateLibraryFiles:false})
  if (!result.success) {
    console.error(result.errors.slice(0,8).map(e=>e.formatted).join('\n'))
    throw Error('Editor ST compilation failed ' + dir)
  }
  const out = join(dir, 'generated')
  fs.mkdirSync(out, {recursive:true})
  for (const file of result.files) fs.writeFileSync(join(out,file.name),file.content)
  fs.writeFileSync(join(out,'defines.h'),'#pragma once\n#define PROGRAM_MD5 "' + md5 + '"\n')
  const status = {md5,source_sha256:createHash('sha256').update(source).digest('hex'),
    files:result.files.map(f=>f.name),debug:result.debugMapSummary, warnings:result.warnings.map(e=>e.formatted)}
  fs.writeFileSync(join(dir,'compile.json'),JSON.stringify(status,null,2)+'\n')
  console.log(dir, status.md5, result.debugMapSummary, status.warnings.length, 'warnings')
}
