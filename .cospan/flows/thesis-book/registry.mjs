import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { visibleLines } from './outline.mjs';

const numbered = new Set(['equation', 'figure', 'table']);
const text = value => typeof value === 'string' && value.trim();
const canonical = key => key.replace(/\s*[-.\uFF0E\uFF0D‐‑–—−]\s*/gu, '-');
const chapterOf = key => /^(\d+)-/u.exec(key)?.[1];

function parseEntry(raw, unitId) {
  const { kind, key, role, meaning, unit, scope } = raw ?? {};
  if (![...numbered, 'term', 'symbol'].includes(kind) || !text(key) ||
      !['define', 'reference'].includes(role) || (role === 'define' && !text(meaning)) ||
      (meaning !== undefined && !text(meaning)) ||
      [scope, unit].some(value => value !== undefined && (kind !== 'symbol' || !text(value)))) {
    throw new Error('需填写合法的 kind、key、role 和定义的 meaning。unit、scope 仅用于符号。');
  }
  const name = numbered.has(kind) ? canonical(key.trim()) : key.trim();
  if (numbered.has(kind) && !/^\d+(?:-\d+)*[a-z]?$/iu.test(name)) {
    throw new Error('图表与公式只登记编号，如 3-1。请核对「' + name + '」。');
  }
  return { unitId, kind, key: name, role, meaning: meaning?.trim(), unit: unit?.trim(), scope: scope?.trim() };
}

// Restrict automatic checks to explicit chapter-qualified labels and equation tags.
// References outside the selected chapters can legitimately lack a local definition.
function checkLabels(draft, entries, issue) {
  const kinds = { 图: 'figure', 表: 'table', 式: 'equation' };
  const tags = new Set();
  const body = visibleLines(draft).join('\n').replace(/\x60[^\x60\n]*\x60/gu, '');
  const labels = /(?:([图表式])[^\S\n]*[（(]?[^\S\n]*(\d+(?:[^\S\n]*[-.．－‐‑–—−][^\S\n]*\d+)+[a-z]?)|\\tag\{\s*(\d+(?:[-.．－‐‑–—−]\d+)*[a-z]?)\s*\})/giu;
  for (const [, prefix, number, tag] of body.matchAll(labels)) {
    const key = canonical(number || tag);
    const kind = tag ? 'equation' : kinds[prefix];
    if (!entries.some(e => e.kind === kind && e.key === key && (!tag || e.role === 'define'))) {
      issue('正文中 ' + (prefix || '公式标签') + key + ' 未在本节登记' + (tag ? '为定义。' : '。'));
    }
    if (tag && tags.has(key)) issue('正文中公式标签 ' + key + ' 重复。');
    if (tag) tags.add(key);
  }
}

export function buildRegistry(units) {
  const entries = [], issues = [], unresolved = [];
  const groups = new Map();
  for (const { id, dir } of units) {
    const issue = message => issues.push({ unitIds: [id], message });
    try {
      const registry = JSON.parse(readFileSync(join(dir, 'registry.json'), 'utf8').replace(/^\uFEFF/u, ''));
      if (!Array.isArray(registry?.entries)) throw new Error('entries 必须为数组。');
      const local = registry.entries.map(item => parseEntry(item, id));
      checkLabels(readFileSync(join(dir, 'draft.md'), 'utf8'), local, issue);
      entries.push(...local);
      for (const entry of local) {
        const key = JSON.stringify([entry.kind, entry.key, entry.scope]);
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(entry);
      }
    } catch (error) {
      issue('请核对 registry.json 与 draft.md。' + error.message);
    }
  }
  for (const group of groups.values()) {
    const { kind, key, scope } = group[0];
    const definitions = group.filter(e => e.role === 'define');
    const unitIds = [...new Set(group.map(e => e.unitId))];
    const label = kind + '「' + key + '」' + (scope ? '（' + scope + '）' : '');
    if (numbered.has(kind) && chapterOf(key)) {
      const local = unitIds.filter(id => id.split('.')[0] === chapterOf(key));
      const misplaced = definitions.filter(e => !local.includes(e.unitId));
      if (misplaced.length) {
        issues.push({ unitIds: [...new Set(misplaced.map(e => e.unitId))], message: label + ' 定义位置与章号不符。' });
      }
      if (local.length && definitions.length === misplaced.length) {
        issues.push({ unitIds: local, message: label + ' 在本章找不到定义，请核实编号和出处。' });
      }
    }
    if (!definitions.length) unresolved.push({ unitIds, kind, key, scope });
    if (numbered.has(kind) && definitions.length > 1) {
      issues.push({ unitIds: [...new Set(definitions.map(e => e.unitId))], message: label + ' 重复定义。' });
    }
    for (const field of ['meaning', 'unit']) {
      const values = new Set(group.map(e => e[field]).filter(Boolean));
      if (values.size > 1) {
        issues.push({ unitIds, message: label + (field === 'unit' ? ' 单位' : ' 含义') + '不一致，见 ' + [...values].join('、') });
      }
    }
  }
  return { entries, issues, unresolved };
}
