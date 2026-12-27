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
