import { existsSync } from 'node:fs';
import { join } from 'node:path';
import { hash, read } from '../thesis-writing/review.mjs';

const digest = value => hash(JSON.stringify(value));
const text = s => typeof s === 'string' && s.trim();

// A reviewer can raise multiple changes against one target. With several targets,
// pair changes and targets by position instead of asking the author to guess.
export function nextIssues(index, review, name, version) {
  const next = [];
  for (const item of index.issues || []) {
    const judgement = review.resolutions?.find(r => r.id === item.id);
    if (!judgement) throw new Error('复审遗漏 ' + item.id);
    if (judgement.status === 'unresolved') {
      next.push({ id: item.id, unit: item.unit, original: item.original, source: item.source,
        note: judgement.reason, baseline: index.units.find(u => u.id === item.unit).contentDigest });
    } else if ((judgement.status === 'rebuttalAccepted') !== (item.response.action === 'rebuttal')) {
      throw new Error('修改与反驳须分别裁决 ' + item.id);
    }
  }
  if (review.verdict !== 'revise') return next;
  const { requiredChanges, targets } = review;
  if (targets.length !== 1 && targets.length !== requiredChanges.length) {
    throw new Error('多单元退修必须逐项指定对应目标');
  }
  requiredChanges.forEach((original, i) => {
    const unit = targets.length === 1 ? targets[0] : targets[i];
    if (next.some(item => item.unit === unit && (item.original === original || original.includes(item.id)))) return;
    const id = name + '-v' + version + '-R' + (i + 1);
    next.push({ id, unit, original, source: name + '-review-v' + version + '.json',
      baseline: index.units.find(u => u.id === unit).contentDigest });
  });
  return next;
}

// Bind each re-review to all earlier decisions, including intervening registry checks.
// Reconstruct these links from disk again before write-back.
export function historyOf(folder, name, version, verify) {
  const history = [];
  let pending = [];
  for (let v = 0; v < version; v++) {
    const checks = name + '-issues-v' + v + '.json';
    const path = name + '-review-v' + v + '.json';
    if (existsSync(join(folder, checks))) {
      if (existsSync(join(folder, path))) throw new Error('同一轮出现两种检查记录');
      history.push({ path: checks, sha256: digest(read(join(folder, checks))) });
      continue;
    }
    const index = read(join(folder, name + '-v' + v + '.json'));
    const report = read(join(folder, path));
    if (digest(index.history) !== digest(history)) throw new Error('上轮审稿历史发生变化');
    verify(v, index, report);
    pending = nextIssues(index, report.review, name, v);
    history.push({ path, sha256: digest(report) });
  }
  return { history, pending };
}

export function withResponses(cwd, index, { history, pending }) {
  const issues = pending.map(item => {
    const unit = index.units.find(u => u.id === item.unit);
    const file = join(cwd, unit.path, 'responses.json');
    if (!existsSync(file)) throw new Error('缺少逐条修改或反驳记录 ' + item.id);
    const entries = read(file).responses;
    const matches = Array.isArray(entries) ? entries.filter(r => r?.id === item.id) : [];
    const response = matches[0];
    if (matches.length !== 1 || !['changed', 'rebuttal'].includes(response.action)
      || !text(response.explanation) || !text(response.evidence)) {
      throw new Error('作者未完整回应 ' + item.id);
    }
    if (response.action === 'changed' && unit.contentDigest === item.baseline) {
      throw new Error('退修前后的稿件与证据相同，须实际修改或提交有依据的反驳 ' + item.id);
    }
    return { ...item, response };
  });
  return { ...index, history, issues };
}
