import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { buildRegistry } from './registry.mjs';

function unit(t, id, entries, draft = '正文') {
  const dir = mkdtempSync(join(tmpdir(), 'thesis-registry-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  writeFileSync(join(dir, 'draft.md'), draft);
  if (entries) writeFileSync(join(dir, 'registry.json'), JSON.stringify({ entries }));
  return { id, dir };
}

test('reusing figure, table, and formula numbers across categories or as references is valid', t => {
  const definitions = ['figure', 'table', 'equation'].map(kind => ({
    kind, key: '3-1', role: 'define', meaning: '方法和实验',
  }));
  const result = buildRegistry([
    unit(t, '3.2', definitions, '图 3-1、表3.1\n$$\ns=1 \\tag{3-1}\n$$'),
    unit(t, '3.3', definitions.map(({ kind }) => ({ kind, key: '3.1', role: 'reference' })), '见式（3-1）。'),
    unit(t, '3.5', [], '本章小结。'),
  ]);
  assert.deepEqual(result.issues, []);
  assert.deepEqual(result.unresolved, []);
  assert.equal(result.entries.length, 6);
});

test('identifies duplicate definitions and incompatible symbol units, respecting local scope', t => {
  const figure = { kind: 'figure', key: '3-1', role: 'define', meaning: '示例' };
  const term = { kind: 'term', key: 'DSL', role: 'define', meaning: '工艺领域语言' };
  const symbol = { kind: 'symbol', key: 's', role: 'define', meaning: '停靠位置', unit: 'm' };
  const { issues } = buildRegistry([
    unit(t, '3.1', [figure, term, symbol]),
    unit(t, '3.2', [{ ...figure, key: '3.1' }, { ...symbol, unit: 'mm' }, { ...term, meaning: '其他含义' }]),
    unit(t, '3.3', [{ ...symbol, unit: 's', meaning: '用时', scope: '3.3' }, { ...figure, role: 'reference' }]),
  ]);
  assert.equal(issues.length, 3);
  for (const item of issues) assert.deepEqual(item.unitIds, ['3.1', '3.2']);
});

test('separates external references from missing declarations and invalid local records', t => {
  const { issues, unresolved } = buildRegistry([
    unit(t, '3.1', [{ kind: 'table', key: '2-8', role: 'reference' }], '见表 2-8。'),
    unit(t, '3.2', [], '见图 3-1。'),
    unit(t, '3.3', [{ kind: 'term', key: 'DSL', role: 'define' }]),
    unit(t, '3.4', undefined),
    unit(t, '3.5', [], '```\n图 3-2\n```\n<!-- 表3-1 -->'),
  ]);
  assert.deepEqual(issues.map(i => i.unitIds), [['3.2'], ['3.3'], ['3.4']]);
  assert.equal(unresolved.length, 1);
  assert.equal(unresolved[0].key, '2-8');
});

test('chapter-local references require a definition even when registered as references', t => {
  const items = ['figure', 'table', 'equation'].map(kind => ({ kind, key: '3-99', role: 'reference' }));
  const chapter = unit(t, '3.2', items, '图 3-99、表 3．99、式（3 – 99）。');
  const issues = buildRegistry([chapter]).issues;
  assert.equal(issues.length, 3);
  for (const issue of issues) {
    assert.deepEqual(issue.unitIds, ['3.2']);
    assert.match(issue.message, /本章找不到定义/);
  }
  const definitions = items.map(r => ({ ...r, role: 'define', meaning: '约束核验' }));
  assert.deepEqual(buildRegistry([chapter, unit(t, '3.4.1', definitions, '图 3-99、表 3-99、\\tag{3-99}')]).issues, []);
  assert.ok(buildRegistry([chapter, unit(t, '4.1', definitions)]).issues.some(i => i.message.includes('章号不符')));
});

test('external labels and global symbol references can be deferred until wider review', t => {
  const { issues, unresolved } = buildRegistry([unit(t, '3.2', [
    { kind: 'figure', key: '13-1', role: 'reference' },
    { kind: 'symbol', key: 's', role: 'reference' },
    { kind: 'equation', key: '4-5', role: 'reference' },
  ], '图 13-1、式（4-5）。')]);
  assert.deepEqual(issues, []);
  assert.equal(unresolved.length, 3);
});
