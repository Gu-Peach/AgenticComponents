import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import {
  assertApproval, assertReview, audit, hash, read, reviewer, validateDecision,
} from './review.mjs';

const subject = {
  scope: 'flow-sample:chapter-3', version: 1, digest: hash('v1'),
  figures: [{ path: 'figures/plot.png', kind: 'data' }],
};
const decision = {
  ...subject, logic: '已复核问题和方法', experiments: '每个配置只计一次',
  figures: subject.figures.map(f => ({ ...f, opened: true, checked: true, observation: '单位为秒' })),
  verdict: 'pass', checksCompleted: true, missingEvidence: [], requiredChanges: [], targets: [],
};
const wrap = data => 'Status: DONE\n<cospan-json>' + JSON.stringify(data) + '</cospan-json>\n';
const original = wrap({ ...decision, feedback: '缺少关键原始数据，必须补证' });

async function run(t, response, { previous, continuedFrom = null, target = 'agy' } = {}) {
  const cwd = mkdtempSync(join(tmpdir(), 'review-original-'));
  t.after(() => rmSync(cwd, { recursive: true, force: true }));
  const reportPath = join(cwd, 'review-v1.json');
  let calls = 0;
  function review(prompt, turn) {
    calls++;
    assert.equal(turn.schema, null);
    assert.equal(turn.readonly, true);
    assert.deepEqual(JSON.parse(prompt.split('\n').at(-1)), subject);
    return {
      jobId: 'job-1', text: response?.trim(), rawText: response,
      rawJob: { id: 'job-1', flow_id: 'flow-sample', continued_from: continuedFrom, target },
      data: decision, // A sanitized object must never override the original response.
    };
  }
  const reader = reviewer((role, options) => {
    assert.equal(role, 'agy');
    assert.equal(options.schema, null);
    return { run: review };
  }, cwd);
  const prior = previous && { jobId: previous, resumable: true, continue: review };
  await audit({ reader, previous: prior, stage: 'review', prompt: '', subject, reportPath, recheck() {} });
  assert.equal(calls, 1);
  return read(reportPath);
}

test('unexpected fields survive verbatim in the blocked audit instead of being repaired', async t => {
  const record = await run(t, original);
  assert.equal(record.verdict, 'blocked');
  assert.equal(record.response, original);
  assert.equal(record.responseSha256, hash(original));
  assert.match(record.review.feedback, /必须补证/);
  assert.throws(() => assertApproval(record, subject));
});

test('a sanitized reply continued from an unrequested repair is rejected', async t => {
  const report = await run(t, wrap(decision), { previous: 'job-0', continuedFrom: 'unexpected' });
  assert.match(report.validationError, /自动格式修复/);
  assert.equal(report.approved, false);
});

test('the original response, decision, task and predecessor are rechecked before write-back', async t => {
  const report = await run(t, wrap(decision), { previous: 'job-0', continuedFrom: 'job-0' });
  assertApproval(report, subject);
  for (const change of [
    { jobId: 'replaced' }, { response: 'edited' }, { responseSha256: hash('edited') },
    { review: { ...decision, logic: 'edited' } }, { origin: { ...report.origin, continuedFrom: 'wrong' } },
    { response: original, responseSha256: hash(original) },
  ]) assert.throws(() => assertApproval({ ...report, ...change }, subject));
});

test('missing, duplicated and extra JSON are not replaced with the parsed session object', async t => {
  const duplicate = wrap(decision).replace('"verdict":', '"verdi\\u0063t":"revise","verdict":');
  for (const text of [undefined, wrap(decision) + original, duplicate]) {
    const record = await run(t, text);
    assert.equal(record.verdict, 'blocked');
    assert.ok(record.validationError);
  }
});

test('text about failed image inspection and stale versions vetoes a pass', () => {
  const image = observation => ({ ...decision, figures: [{ ...decision.figures[0], observation }] });
  for (const message of ['未能打开原图', '图片加载失败，本次只读了图注', '本次只读了图注', '上一版未能打开图片，本版仍未能打开']) {
    assert.throws(() => validateDecision(image(message), subject), /矛盾/);
  }
  assert.throws(() => validateDecision({ ...decision, logic: '仅核对 v0' }, subject), /其他版次/);
  validateDecision(image('上一版未能打开图片，本版已打开'), subject);
  validateDecision({ ...decision, logic: '仅核对 v1' }, subject);
});

test('a prior revise can be checked but cannot authorize write-back', async t => {
  const revise = { ...decision, verdict: 'revise', requiredChanges: ['补充实验分母'] };
  const report = await run(t, wrap(revise));
  assertReview(report, subject);
  assert.throws(() => assertApproval(report, subject));
  assert.throws(() => assertReview({ ...report, approved: true }, subject));
});

test('each pending issue must be addressed exactly once, including rebuttals', () => {
  const pending = { ...subject, issues: [{ id: 'L01' }, { id: 'E01' }] };
  const a = { id: 'L01', status: 'resolved', reason: '明确了术语' };
  const b = { id: 'E01', status: 'rebuttalAccepted', reason: '查验记录后确认是配置数' };
  validateDecision({ ...decision, resolutions: [a, b] }, pending);
  for (const resolutions of [
    undefined, [], [a], [b, b], [a, { ...b, id: 'F01' }], [a, { ...b, status: 'unresolved' }],
    [a, { ...b, reason: ' ' }], [a, { ...b, feedback: '仍需补证' }],
  ]) assert.throws(() => validateDecision({ ...decision, resolutions }, pending));
  assert.throws(() => validateDecision({ ...decision, resolutions: [a] }, subject));
});
