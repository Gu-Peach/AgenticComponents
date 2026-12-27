// Exercise the local scheduler and Cospan's real refine with isolated authors and reviewers.
import test from 'node:test';
import assert from 'node:assert/strict';
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { runBook, verifyBook } from './flow.mjs';

const repository = fileURLToPath(new URL('../../../', import.meta.url));
const { refine } = await import(process.argv[2]
  ? pathToFileURL(resolve(process.argv[2], 'src/runtime/flow/index.mjs')).href
  : 'cospan/flow');
const outline = [
  '# 第二章 契约', '## 2.1 设备',
  '# 第三章 规划', '## 3.2 建模', '### 3.2.1 任务', '### 3.2.2 约束',
  '## 3.3 方法', '### 3.3.1 工步',
  '# 第四章 生成', '## 4.1 合成',
].join('\n');
const payload = prompt => JSON.parse(prompt.split('\n').at(-1));
const revisions = id => ({ verdict: 'revise', targets: [id], requiredChanges: ['复核 ' + id] });

function fixture(t, decide = () => {}, terms = () => [], author = () => {}) {
  const cwd = mkdtempSync(join(tmpdir(), 'thesis-book-'));
  t.after(() => rmSync(cwd, { recursive: true, force: true }));
  for (const name of ['thesis-collab', 'thesis-figures', 'thesis-review']) {
    const entry = join('.agents/skills', name, 'SKILL.md');
    mkdirSync(dirname(join(cwd, entry)), { recursive: true });
    copyFileSync(join(repository, entry), join(cwd, entry));
  }
  writeFileSync(join(cwd, '目录.md'), outline);
  const context = { cwd, root: cwd, flowId: 'flow-test' };
  const folder = join(cwd, 'thesis-runs', context.flowId);
  const reviews = [], writes = [], drafts = new Map();
  let jobs = 0;
  function session(data, next) {
    const jobId = 'local-' + ++jobs;
    return { kind: 'agent', cwd, data, jobId, sessionId: jobId, resumable: Boolean(next), continue: next };
  }
  function plan(prompt) {
    const units = payload(prompt).flatMap(c => c.units.map(u => ({
      id: u.id, focus: u.title, evidence: '原始记录',
    })));
    return session({ units }, () => session({ units }));
  }
  function write(unit, output, version = 0) {
    writes.push(unit.id);
    const dir = join(cwd, output, 'v' + version);
    mkdirSync(dir, { recursive: true });
    const headings = unit.headingMetadata.map(h => '#'.repeat(h.level) + ' ' + h.title);
    const draft = join(dir, 'draft.md');
    writeFileSync(draft, headings.join('\n') + '\n正文 ' + writes.length);
    drafts.set(unit.id, draft);
    writeFileSync(join(dir, 'changes.md'), '本节修订');
    writeFileSync(join(dir, 'evidence.md'), '计分依据');
    writeFileSync(join(dir, 'registry.json'), JSON.stringify({ entries: terms(unit.id, writes) }));
    const responses = unit.issues.map(item => ({
      id: item.id, action: 'changed', explanation: '补充对应定义', evidence: '本节首段',
    }));
    author({ unit, draft, dir, responses, writes });
    if (unit.issues.length) writeFileSync(join(dir, 'responses.json'), JSON.stringify({ responses }));
    return session({ status: 'ready', version, summary: '本地样例', figures: [] },
      () => write(unit, output, version + 1));
  }
  function agent(target, options) {
    if (options.role === 'planner') return { run: plan };
    if (options.role === 'author') {
      const output = options.instructions.match(/只在 (thesis-runs\/\S+) 的当前版本/u)[1];
      return { run: prompt => write(payload(prompt), output) };
    }
    assert.equal(target, 'agy');
    assert.equal(options.readonly, true);
    async function review(prompt, mode) {
      const subject = payload(prompt);
      const { scope, version, digest, figures } = subject;
      const key = scope.split(':').at(-1);
      reviews.push({ key, mode, version });
      assert.deepEqual(figures, []);
      const result = {
        scope, version, digest, figures, verdict: 'pass', checksCompleted: true,
        logic: '核对完成', experiments: '核对完成', missingEvidence: [], requiredChanges: [], targets: [],
        resolutions: (subject.issues || []).map(issue => ({ id: issue.id, status: 'resolved', reason: '已对照新旧稿' })),
        ...decide(key, subject, drafts),
      };
      return { ...session(result, prompt => review(prompt, 'continue')),
        text: '<cospan-json>' + JSON.stringify(result) + '</cospan-json>' };
    }
    return { run: prompt => review(prompt, 'run') };
  }
  const run = (mode = 'write', chapters) => runBook({
    ...context, prompt: JSON.stringify({ outline: '目录.md', mode, chapters, task: '测试' }),
  }, { agent, refine });
  return {
    run, writes, drafts, reviews, folder, verify: () => verifyBook(folder, cwd),
    keys: () => reviews.map(r => r.key), count: () => jobs,
  };
}

test('preview calls no author, planner or reviewer', async t => {
  const f = fixture(t);
  await f.run('preview');
  assert.equal(f.count(), 0);
  assert.deepEqual(f.keys(), []);
  assert.deepEqual(f.writes, []);
});

test('chapter reviews follow the approved plan, then cross-chapter and final reviews use new sessions', async t => {
  const f = fixture(t);
  assert.match(await f.run(), /approved\.json/u);
  assert.deepEqual(f.keys(), [
    'plan', 'unit-2.1-0', 'chapter-2', 'unit-3.2-0', 'unit-3.3.1-0', 'chapter-3',
    'unit-4.1-0', 'chapter-4', 'cross', 'final',
  ]);
  assert.ok(f.reviews.every(r => r.mode === 'run'));
  f.verify();
  writeFileSync(f.drafts.get('3.2'), '送审后改动');
  assert.throws(f.verify);
});

test('chapter revision reopens only the target and rechecks the chapter', async t => {
  const f = fixture(t, (key, { version }) => {
    if (key === 'chapter-3' && !version) return revisions('3.2');
  });
  assert.match(await f.run(), /approved\.json/u);
  assert.deepEqual(f.writes, ['2.1', '3.2', '3.3.1', '3.2', '4.1']);
  assert.deepEqual(f.keys().filter(k => k === 'chapter-3' || k.startsWith('unit-3.2')),
    ['unit-3.2-0', 'chapter-3', 'unit-3.2-1', 'chapter-3']);
  f.verify();
});

test('final feedback invalidates only dependent approvals and revisits them in order', async t => {
  const f = fixture(t, (key, { version }) => {
    if (key === 'final' && !version) return revisions('2.1');
  });
  assert.match(await f.run(), /approved\.json/u);
  assert.deepEqual(f.keys().slice(-5), ['final', 'unit-2.1-1', 'chapter-2', 'cross', 'final']);
  assert.equal(f.verify().find(u => u.id === '2.1').attempt, 1);
});

test('only final review requires closing a reference with no local definition', async t => {
  const f = fixture(t, undefined, (id, writes) =>
    id === '3.2' && writes.filter(w => w === id).length === 1
      ? [{ kind: 'table', key: '2-8', role: 'reference' }] : []);
  assert.match(await f.run(), /approved\.json/u);
  assert.deepEqual(f.keys().slice(-5), ['cross', 'unit-3.2-1', 'chapter-3', 'cross', 'final']);
  f.verify();
});

test('revised plan is accepted before a selected-chapter run and its approval is rechecked', async t => {
  const f = fixture(t, (key, { version }) => {
    if (key === 'plan' && !version) return revisions('2.1');
  });
  assert.match(await f.run('write', ['2', '4']), /approved\.json/u);
  assert.deepEqual(f.keys(), ['plan', 'plan', 'unit-2.1-0', 'chapter-2', 'unit-4.1-0', 'chapter-4', 'selected']);
  f.verify();
  const file = join(f.folder, 'plan-review-v1.json');
  const report = JSON.parse(readFileSync(file, 'utf8'));
  report.approved = false;
  writeFileSync(file, JSON.stringify(report));
  assert.throws(f.verify);
});

test('blocked plan starts no writing', async t => {
  const f = fixture(t, () => ({ verdict: 'blocked', missingEvidence: ['缺失原始记录'] }));
  assert.equal((await f.run()).blocked, true);
  assert.deepEqual(f.keys(), ['plan']);
  assert.deepEqual(f.writes, []);
});

test('a review cannot select a unit from another chapter', async t => {
  const f = fixture(t, key => key === 'chapter-2' ? revisions('3.2') : undefined);
  assert.equal((await f.run()).blocked, true);
  assert.deepEqual(f.writes, ['2.1']);
});

test('persistently rejected chapter cannot reach the cross or final review', async t => {
  const f = fixture(t, key => key === 'chapter-2' ? revisions('2.1') : undefined);
  assert.equal((await f.run()).blocked, true);
  assert.deepEqual(f.writes, ['2.1', '2.1', '2.1', '2.1']);
  assert.equal(f.keys().at(-1), 'chapter-2');
  assert.throws(f.verify);
});

test('changing a prior chapter during final review prevents approval', async t => {
  const f = fixture(t, (key, _, drafts) => {
    if (key === 'final') writeFileSync(drafts.get('2.1'), '替换已通过的前章');
  });
  assert.equal((await f.run()).blocked, true);
  assert.equal(f.keys().at(-1), 'final');
  assert.throws(f.verify);
});

const returnModeling = (key, subject) =>
  key === 'chapter-3' && !subject.version ? revisions('3.2') : undefined;

test('a fresh reviewer must see and adjudicate each original issue', async t => {
  const f = fixture(t, (key, subject) => {
    if (key === 'chapter-3' && subject.version === 1) {
      assert.equal(subject.issues[0].original, '复核 3.2');
      assert.equal(subject.issues[0].response.action, 'changed');
      assert.equal(subject.issues[0].source, 'chapter-3-review-v0.json');
      return { resolutions: [] };
    }
    return returnModeling(key, subject);
  });
  assert.equal((await f.run('write', ['3'])).blocked, true);
  assert.throws(f.verify);
});

test('a checkmark or an edited change log cannot close an unchanged draft', async t => {
  const f = fixture(t, returnModeling, undefined, ({ unit, draft, dir }) => {
    if (!unit.issues.length) return;
    writeFileSync(draft, readFileSync(join(dir, '../../unit-3.2-0/v0/draft.md')));
    writeFileSync(join(dir, 'changes.md'), '已修改');
  });
  const result = await f.run('write', ['3']);
  assert.equal(result.blocked, true);
  assert.match(result.text, /相同/);
  assert.throws(f.verify);
});

test('an unchanged section needs an evidence-backed rebuttal and explicit acceptance', async t => {
  const f = fixture(t, (key, subject) => {
    if (key === 'chapter-3' && subject.version) {
      const [issue] = subject.issues;
      assert.equal(issue.response.action, 'rebuttal');
      return { resolutions: [{ id: issue.id, status: 'rebuttalAccepted', reason: '按原始输入复算，原文分母正确' }] };
    }
    return returnModeling(key, subject);
  }, undefined, ({ unit, draft, dir, responses }) => {
    if (!unit.issues.length) return;
    writeFileSync(draft, readFileSync(join(dir, '../../unit-3.2-0/v0/draft.md')));
    Object.assign(responses[0], { action: 'rebuttal', explanation: '每个配置只计一次', evidence: '归档逐例清单' });
  });
  assert.match(await f.run('write', ['3']), /通过/);
  f.verify();
  const file = join(f.folder, 'chapter-3-review-v0.json');
  const old = JSON.parse(readFileSync(file));
  old.review.requiredChanges[0] = '更改旧意见';
  writeFileSync(file, JSON.stringify(old));
  assert.throws(f.verify);
});

test('an unresolved cross-chapter issue keeps its ID until the reviewer resolves it', async t => {
  const observed = [];
  const f = fixture(t, (key, subject) => {
    if (key !== 'cross') return;
    const [issue] = subject.issues;
    if (!issue) return revisions('3.2');
    observed.push(issue.id);
    const responses = [{ id: issue.id, status: 'unresolved', reason: '仍需依据' }];
    return subject.version === 1 ? { ...revisions('3.2'), resolutions: responses } : { resolutions: responses };
  });
  assert.equal((await f.run()).blocked, true);
  assert.deepEqual(observed, ['cross-v0-R1', 'cross-v0-R1']);
  assert.ok(!f.keys().includes('final'));
});

test('only selecting chapter 3 still detects a missing figure in that chapter', async t => {
  const f = fixture(t, undefined, id => id === '3.2'
    ? [{ kind: 'figure', key: '3-99', role: 'reference' }] : []);
  assert.equal((await f.run('write', ['3'])).blocked, true);
  assert.ok(!f.keys().includes('chapter-3'));
});

test('flattened subheadings cannot pass chapter inspection', async t => {
  const f = fixture(t, undefined, undefined, ({ unit, draft }) => {
    if (unit.id === '3.2') writeFileSync(draft, readFileSync(draft, 'utf8').replaceAll('### ', '## '));
  });
  assert.equal((await f.run('write', ['3'])).blocked, true);
  assert.ok(!f.keys().includes('chapter-3'));
});
