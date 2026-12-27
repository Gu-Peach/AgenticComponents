// Exercise Cospan's real refine loop with local fixtures. No harness process is started.
import test from 'node:test';
import assert from 'node:assert/strict';
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { runThesis } from './flow.mjs';

const repository = fileURLToPath(new URL('../../../', import.meta.url));
const { refine } = await import(process.argv[2]
  ? pathToFileURL(resolve(process.argv[2], 'src/runtime/flow/index.mjs')).href
  : 'cospan/flow');

const feedback = '【逻辑】已核对\n【实验】按配置计数\n【图表】「figures/stage2/rates.png」点型可辨\n【缺证】无\n【修改】无';
const image = 'figures/stage2/rates.png';

function fixture(t, verdicts, { comment = feedback, adjust = () => {} } = {}) {
  const cwd = mkdtempSync(join(tmpdir(), 'thesis-flow-test-'));
  t.after(() => rmSync(cwd, { recursive: true, force: true }));
  for (const name of ['thesis-collab', 'thesis-figures', 'thesis-review']) {
    const entry = join('.agents', 'skills', name, 'SKILL.md');
    mkdirSync(dirname(join(cwd, entry)), { recursive: true });
    copyFileSync(join(repository, entry), join(cwd, entry));
  }
  const context = { cwd, root: cwd, flowId: 'flow-test', prompt: '试写一节' };
  const output = join(cwd, 'thesis-runs', context.flowId);
  const reviewed = [];
  function write(version) {
    const folder = join(output, 'v' + version);
    mkdirSync(join(folder, 'figures/stage2'), { recursive: true });
    writeFileSync(join(folder, 'draft.md'), '版本 ' + version + '\n![示意](figures/stage2/rates.svg)');
    writeFileSync(join(folder, 'changes.md'), '变更 ' + version);
    writeFileSync(join(folder, 'evidence.md'), '依据 ' + version);
    writeFileSync(join(folder, 'figures/stage2/rates.svg'), '<svg/>');
    writeFileSync(join(folder, image), 'preview fixture');
    const data = { version, status: 'ready', summary: '本地样例', figures: [image] };
    adjust(data, folder);
    return {
      kind: 'agent', jobId: 'author-' + version, sessionId: 'offline', cwd, data,
      continue: async prompt => {
        assert.ok(prompt.includes(comment));
        return write(version + 1);
      },
    };
  }
  function agent(target, options) {
    assert.equal(options.cwd, cwd);
    if (target === 'codex') {
      assert.equal(options.readonly, false);
      return { run: async () => write(0) };
    }
    assert.equal(target, 'agy');
    assert.equal(options.readonly, true);
    return async (session, { round, criteria }) => {
      assert.ok(criteria.includes(context.prompt));
      assert.equal(session.data.version, round);
      reviewed.push(round);
      return { verdict: verdicts[round], summary: '本地判定', feedback: comment };
    };
  }
  const run = () => runThesis(context, { agent, refine });
  const report = n => JSON.parse(readFileSync(join(output, 'review-v' + n + '.json'), 'utf8'));
  return { context, output, reviewed, run, report };
}

test('self-check starts neither writing nor review', async t => {
  const f = fixture(t, []);
  f.context.prompt = '自检';
  await f.run();
  assert.ok(!existsSync(f.output));
  assert.deepEqual(f.reviewed, []);
});

test('revision keeps v0 and approves only reviewed v1', async t => {
  const f = fixture(t, ['revise', 'pass']);
  assert.match(await f.run(), /v1\/draft.md/);
  assert.deepEqual(f.reviewed, [0, 1]);
  assert.equal(f.report(1).approved, true);
  assert.deepEqual(f.report(1).evaluations.map(e => e.verdict), ['revise', 'pass']);
  assert.match(readFileSync(join(f.output, 'v0/draft.md'), 'utf8'), /版本 0/);
});

test('blocked evaluation stops immediately', async t => {
  const f = fixture(t, ['blocked']);
  assert.equal((await f.run()).blocked, true);
  assert.deepEqual(f.reviewed, [0]);
  assert.equal(f.report(0).approved, false);
});

test('three revisions never turn an unresolved review into a pass', async t => {
  const f = fixture(t, Array(4).fill('revise'));
  assert.equal((await f.run()).blocked, true);
  assert.deepEqual(f.reviewed, [0, 1, 2, 3]);
  assert.equal(f.report(3).verdict, 'revise');
  assert.equal(f.report(3).approved, false);
});

for (const [problem, adjust] of [
  ['author blocked', data => { data.status = 'blocked'; }],
  ['empty evidence', (_, dir) => writeFileSync(join(dir, 'evidence.md'), '')],
  ['unlisted preview', data => { data.figures = []; }],
  ['external preview', data => { data.figures = ['figures/../rates.png']; }],
  ['previous draft image', (_, dir) => writeFileSync(join(dir, 'draft.md'), '![图](../v0/figures/x.svg)')],
  ['vault embed without staged file', (_, dir) => writeFileSync(join(dir, 'draft.md'), '![[图.png]]')],
]) {
  test(problem + ' stops before review', async t => {
    const f = fixture(t, ['pass'], { adjust });
    assert.equal((await f.run()).blocked, true);
    assert.deepEqual(f.reviewed, []);
  });
}

test('similar image names cannot stand in for an exact preview path', async t => {
  const f = fixture(t, ['pass'], { comment: feedback.replace('rates.png', 'myrates.png') });
  assert.equal((await f.run()).blocked, true);
  assert.match(f.report(0).validationError, /rates.png/);
});

test('a revision missing its evidence stops before re-review', async t => {
  const f = fixture(t, ['revise', 'pass'], {
    adjust: (data, dir) => { if (data.version) writeFileSync(join(dir, 'evidence.md'), ''); },
  });
  assert.equal((await f.run()).blocked, true);
  assert.deepEqual(f.reviewed, [0]);
  assert.ok(existsSync(join(f.output, 'author-v1.json')));
});

test('a blocked writer stops the revision loop before re-review', async t => {
  const f = fixture(t, ['revise', 'pass'], {
    adjust: data => { if (data.version) data.status = 'blocked'; },
  });
  assert.equal((await f.run()).blocked, true);
  assert.deepEqual(f.reviewed, [0]);
});

test('a valid text-only draft requires no figure', async t => {
  const f = fixture(t, ['pass'], {
    comment: feedback.replace('「figures/stage2/rates.png」点型可辨', '纯文字，无图'),
    adjust: (data, dir) => {
      data.figures = [];
      writeFileSync(join(dir, 'draft.md'), '本节只讨论计分口径。');
    },
  });
  assert.match(await f.run(), /v0\/draft.md/);
  assert.equal(f.report(0).approved, true);
});
