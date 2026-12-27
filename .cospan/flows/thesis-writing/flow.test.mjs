// Exercise Cospan's real refine loop with local fixtures. No harness process is started.
import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { runThesis, verifyUnit } from './flow.mjs';

const repository = fileURLToPath(new URL('../../../', import.meta.url));
const { refine } = await import(process.argv[2]
  ? pathToFileURL(resolve(process.argv[2], 'src/runtime/flow/index.mjs')).href
  : 'cospan/flow');

const image = 'figures/stage2/rates.png';
const preview = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAEklEQVR4nGNkYPjPwMDAxAAGAAsfAQMU4wsAAAAAAElFTkSuQmCC', 'base64');

function fixture(t, verdicts, { adjust = () => {}, decide = () => {}, resumable = true, status = 'Status: DONE' } = {}) {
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
  const calls = [];
  const report = n => JSON.parse(readFileSync(join(output, 'review-v' + n + '.json'), 'utf8'));
  function write(version) {
    const folder = join(output, 'v' + version);
    mkdirSync(join(folder, 'figures/stage2'), { recursive: true });
    writeFileSync(join(folder, 'draft.md'), '版本 ' + version + ' 5/18\n![示意](figures/stage2/rates.svg)');
    writeFileSync(join(folder, 'changes.md'), '变更 ' + version);
    writeFileSync(join(folder, 'evidence.md'), '依据 ' + version);
    writeFileSync(join(folder, 'figures/stage2/rates.svg'), '<svg/>');
    writeFileSync(join(folder, image), preview);
    const data = { version, status: 'ready', summary: '本地样例', figures: [{ path: image, kind: 'method' }] };
    adjust(data, folder);
    return {
      kind: 'agent', jobId: 'author-' + version, sessionId: 'offline', cwd, data,
      continue: async prompt => {
        // The previous review must already be durable before the writer starts.
        assert.ok(prompt.includes(report(version).review.requiredChanges[0]));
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
    async function review(prompt, mode) {
      assert.ok(prompt.includes(context.prompt));
      const subject = JSON.parse(prompt.split('\n').at(-1));
      const round = reviewed.length;
      const author = JSON.parse(readFileSync(join(output, 'author-v' + round + '.json'), 'utf8'));
      assert.equal(subject.scope, context.flowId);
      assert.equal(subject.version, round);
      assert.equal(subject.digest, author.digest);
      assert.match(subject.digest, /^[a-f0-9]{64}$/);
      assert.deepEqual(subject.figures, author.author.figures);
      reviewed.push(round);
      calls.push(mode);
      const verdict = verdicts[round];
      const data = {
        ...subject, verdict, logic: '已核对方法与问题', experiments: '按配置计数', checksCompleted: true,
        figures: subject.figures.map(f => ({ ...f, opened: true, checked: true, observation: '图例和点型可辨' })),
        missingEvidence: verdict === 'blocked' ? ['缺少原始数据'] : [],
        requiredChanges: verdict === 'revise' ? ['说明分母及权重'] : [], targets: [],
      };
      decide(data, join(output, 'v' + round));
      return {
        data, jobId: 'review-' + round, resumable,
        text: status + '\n<cospan-json>' + JSON.stringify(data) + '</cospan-json>',
        continue: (prompt, opts) => {
          assert.equal(opts.readonly, true);
          return review(prompt, 'continue');
        },
      };
    }
    return { run: prompt => review(prompt, 'run') };
  }
  const run = () => runThesis(context, { agent, refine });
  return { context, output, reviewed, run, report, calls, verify: () => verifyUnit(output, cwd) };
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
  assert.deepEqual(f.calls, ['run', 'continue']);
  assert.equal(f.report(0).verdict, 'revise');
  assert.equal(f.report(1).jobId, 'review-1');
  assert.equal(f.verify().version, 1);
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
  ['external preview', data => { data.figures[0].path = 'figures/../rates.png'; }],
  ['invalid PNG', (_, dir) => writeFileSync(join(dir, image), 'not an image')],
  ['missing data plot manifest', data => { data.figures[0].kind = 'data'; }],
  ['previous draft image', (_, dir) => writeFileSync(join(dir, 'draft.md'), '![图](../v0/figures/x.svg)')],
  ['vault embed without staged file', (_, dir) => writeFileSync(join(dir, 'draft.md'), '![[图.png]]')],
]) {
  test(problem + ' stops before review', async t => {
    const f = fixture(t, ['pass'], { adjust });
    assert.equal((await f.run()).blocked, true);
    assert.deepEqual(f.reviewed, []);
  });
}

test('a revision missing its evidence stops before re-review', async t => {
  const f = fixture(t, ['revise', 'pass'], {
    adjust: (data, dir) => { if (data.version) writeFileSync(join(dir, 'evidence.md'), ''); },
  });
  assert.equal((await f.run()).blocked, true);
  assert.deepEqual(f.reviewed, [0]);
  assert.ok(existsSync(join(f.output, 'author-v1.json')));
  assert.equal(f.report(0).verdict, 'revise');
});

test('a blocked writer stops the revision loop before re-review', async t => {
  const f = fixture(t, ['revise', 'pass'], {
    adjust: data => { if (data.version) data.status = 'blocked'; },
  });
  assert.equal((await f.run()).blocked, true);
  assert.deepEqual(f.reviewed, [0]);
  assert.equal(f.report(0).jobId, 'review-0');
  assert.deepEqual(f.report(0).review.requiredChanges, ['说明分母及权重']);
  assert.ok(!existsSync(join(f.output, 'approved.json')));
});

test('a valid text-only draft requires no figure', async t => {
  const f = fixture(t, ['pass'], {
    adjust: (data, dir) => {
      data.figures = [];
      writeFileSync(join(dir, 'draft.md'), '本节只讨论计分口径。');
    },
  });
  assert.match(await f.run(), /v0\/draft.md/);
  assert.equal(f.report(0).approved, true);
});

for (const [problem, decide] of [
  ['contradictory legacy report', r => {
    r.feedback = '【逻辑】已核对\n【实验】按配置计数\n【图表】「' + image + '」未能打开\n【缺证】欠缺关键原始数据\n【修改】必须补证';
  }],
  ['missing evidence', r => { r.missingEvidence.push('关键原始数据'); }],
  ['unresolved revision', r => { r.requiredChanges.push('补证'); }],
  ['unfinished checks', r => { r.checksCompleted = false; }],
  ['unknown verdict', r => { r.verdict = 'approved'; }],
  ['stale digest', r => { r.digest = '0'.repeat(64); }],
  ['wrong scope', r => { r.scope = 'another-section'; }],
  ['missing image record', r => { r.figures = []; }],
  ['similar image name', r => { r.figures[0].path = 'figures/stage2/myrates.png'; }],
  ['changed image category', r => { r.figures[0].kind = 'scene'; }],
  ['duplicate image record', r => { r.figures.push(r.figures[0]); }],
  ['unopened image', r => { r.figures[0].opened = false; }],
  ['unchecked image', r => { r.figures[0].checked = false; }],
  ['image check contradicts observation', r => { r.figures[0].observation = '未能打开原图'; }],
  ['draft changed during review', (_, dir) => writeFileSync(join(dir, 'draft.md'),
    readFileSync(join(dir, 'draft.md'), 'utf8').replace('5/18', '18/18'))],
]) {
  test(problem + ' blocks a pass and retains the disputed review', async t => {
    const f = fixture(t, ['pass'], { decide });
    assert.equal((await f.run()).blocked, true);
    const record = f.report(0);
    assert.equal(record.approved, false);
    assert.equal(record.verdict, 'blocked');
    assert.ok(record.validationError);
    assert.ok(!existsSync(join(f.output, 'approved.json')));
  });
}

test('the v0 decision cannot authorize v1', async t => {
  const f = fixture(t, ['revise', 'pass'], {
    decide: r => { if (r.version === 1) r.version = 0; },
  });
  assert.equal((await f.run()).blocked, true);
  assert.equal(f.report(1).approved, false);
  assert.equal(f.report(1).review.version, 0);
});

test('the review text cannot limit a v1 pass to v0', async t => {
  const f = fixture(t, ['revise', 'pass'], {
    decide: r => { if (r.version === 1) r.logic = '只核查了 v0'; },
  });
  assert.equal((await f.run()).blocked, true);
  assert.equal(f.report(1).approved, false);
});

test('an unavailable review session starts a fresh independent review', async t => {
  const f = fixture(t, ['revise', 'pass'], { resumable: false });
  await f.run();
  assert.deepEqual(f.calls, ['run', 'run']);
  assert.equal(f.verify().version, 1);
});

test('the write-back check detects each modified file, even after a valid pass', async t => {
  const f = fixture(t, ['pass']);
  await f.run();
  const { dir } = f.verify();
  for (const name of ['draft.md', 'evidence.md', 'changes.md', 'figures/stage2/rates.svg', image]) {
    const path = join(dir, name);
    const original = readFileSync(path);
    writeFileSync(path, Buffer.concat([original, Buffer.from('x')]));
    assert.throws(f.verify);
    writeFileSync(path, original);
  }
  assert.equal(f.verify().version, 0);
});

test('a mismatched report envelope cannot be written back', async t => {
  const f = fixture(t, ['pass']);
  await f.run();
  const record = f.report(0);
  for (const patch of [{ version: 1 }, { scope: 'wrong' }, { digest: '0'.repeat(64) }]) {
    writeFileSync(join(f.output, 'review-v0.json'), JSON.stringify({ ...record, ...patch }));
    assert.throws(f.verify);
  }
});

test('a conflicting statement outside a pass block prevents approval', async t => {
  const f = fixture(t, ['pass'], { status: 'Status: DONE\n图片未能打开，缺少关键数据' });
  assert.equal((await f.run()).blocked, true);
  assert.match(f.report(0).response, /未能打开/);
});

test('a file left by the author never substitutes for a reviewer job', async t => {
  const f = fixture(t, ['pass'], {
    adjust: (_, dir) => writeFileSync(join(dir, '../review-v0.json'), '{"approved":true}'),
  });
  assert.equal((await f.run()).blocked, true);
  assert.equal(existsSync(join(f.output, 'approved.json')), false);
});

test('write-back CLI checks both submitted files and the root task', async t => {
  const f = fixture(t, ['pass']);
  const check = path => spawnSync(process.execPath,
    [join(repository, '.cospan/flows/thesis-writing/verify.mjs'), path], { cwd: f.context.cwd });
  await f.run();
  assert.equal(check(f.output).status, 0);
  assert.equal(check(join(f.output, 'v0')).status, 1);
  writeFileSync(join(f.output, 'v0/changes.md'), '替换记录');
  assert.equal(check(f.output).status, 1);
});
