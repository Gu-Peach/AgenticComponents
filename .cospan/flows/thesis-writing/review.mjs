import { createHash } from 'node:crypto';
import { existsSync, lstatSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

export const hash = value => createHash('sha256').update(value).digest('hex');
export const read = path => {
  if (!lstatSync(path).isFile()) throw new Error('记录必须是普通文件 ' + path);
  return JSON.parse(readFileSync(path, 'utf8'));
};
export function save(path, value) {
  const text = typeof value === 'string' ? value : JSON.stringify(value, null, 2) + '\n';
  try {
    writeFileSync(path, text, { flag: 'wx' });
  } catch (error) {
    if (error.code !== 'EEXIST' || !lstatSync(path).isFile() || readFileSync(path, 'utf8') !== text) {
      throw new Error('无法保存或与已归档内容冲突 ' + path, { cause: error });
    }
  }
}

export function directory(root, ...parts) {
  for (const part of parts) {
    if (!/^[\w.-]+$/.test(part) || /^\.+$/.test(part)) throw new Error('目录名异常 ' + part);
    root = join(root, part);
    if (!existsSync(root)) mkdirSync(root);
    if (!lstatSync(root).isDirectory()) throw new Error('目录异常 ' + root);
  }
  return root;
}

export function start(context) {
  const { cwd, root, flowId, prompt } = context;
  if (resolve(cwd) !== resolve(root)) throw new Error('请在仓库根目录启动。');
  if (!/^flow-[\w-]+$/.test(flowId) || !prompt?.trim()) throw new Error('缺少有效的流程 ID 或任务。');
  for (const name of ['thesis-collab', 'thesis-figures', 'thesis-review']) {
    const entry = readFileSync(join(cwd, '.agents/skills', name, 'SKILL.md'), 'utf8');
    if (!entry.split(/\r?\n/).includes('name: ' + name)) throw new Error('技能名称不匹配 ' + name);
  }
  if (prompt.trim() === '自检') return null;
  const folder = directory(cwd, 'thesis-runs', flowId);
  save(join(folder, '.gitignore'), '*\n');
  return folder;
}

export const object = properties => ({
  type: 'object', required: Object.keys(properties), additionalProperties: false, properties,
});
export const list = items => ({ type: 'array', items });
export const string = { type: 'string', pattern: '\\S' };
export const figureFields = { path: string, kind: { enum: ['data', 'method', 'scene'] } };
const boolean = { type: 'boolean' };
const reviewSchema = object({
  scope: string, version: { type: 'integer', minimum: 0 }, digest: string,
  verdict: { enum: ['pass', 'revise', 'blocked'] },
  logic: string, experiments: string, checksCompleted: boolean,
  figures: list(object({ ...figureFields, opened: boolean, checked: boolean, observation: string })),
  missingEvidence: list(string), requiredChanges: list(string), targets: list(string),
});

export function reviewer(agent, cwd) {
  return agent('agy', {
    cwd, role: 'reviewer', readonly: true, schema: reviewSchema,
    instructions: '只读独立审查，不代写或委派。读 AGENTS.md、.agents/skills/thesis-review/SKILL.md 和其 references/decision.md。除宿主状态行外，只交付一份带 cospan-json 标签的结构化结果。',
  });
}

function requireCheck(ok, message) {
  if (!ok) throw new Error(message);
}
const present = text => typeof text === 'string' && text.trim().length > 0;

// Fail closed on contradictions, including old five-line feedback. Text is never
// sufficient to grant approval. It supplements the fields checked below.
export function validateDecision(result, subject) {
  const { scope, version, digest, figures, units = [] } = subject;
  requireCheck(result?.scope === scope && result.version === version && result.digest === digest,
    '审稿范围、版本或文件指纹不匹配');
  requireCheck(Object.keys(result).every(k => Object.hasOwn(reviewSchema.properties, k))
    && ['pass', 'revise', 'blocked'].includes(result.verdict)
    && typeof result.checksCompleted === 'boolean' && present(result.logic) && present(result.experiments),
    '缺少完整的结构化审稿依据或存在未知字段');
  for (const field of ['missingEvidence', 'requiredChanges', 'targets']) {
    requireCheck(Array.isArray(result[field]) && result[field].every(present), '审稿字段异常 ' + field);
  }
  requireCheck(result.targets.every(id => units.includes(id)), '修订目标不在本次范围');
  const pass = result.verdict === 'pass';
  if (pass) {
    requireCheck(result.checksCompleted && !result.missingEvidence.length &&
      !result.requiredChanges.length && !result.targets.length, '通过裁决仍有缺证、必改项或未完成的核查');
  } else if (result.verdict === 'revise') {
    requireCheck(result.requiredChanges.length && (!units.length || result.targets.length), '缺少明确修改要求或目标单元');
  } else {
    requireCheck(result.missingEvidence.length, '阻塞时须列出缺少的材料、能力或决策');
  }
  requireCheck(Array.isArray(result.figures) && result.figures.length === figures.length, '逐图记录数量不匹配');
  for (const { path, kind } of figures) {
    const matches = result.figures.filter(item => item?.path === path && item.kind === kind);
    const item = matches[0];
    requireCheck(matches.length === 1 && present(item.observation)
      && typeof item.opened === 'boolean' && typeof item.checked === 'boolean'
      && (!item.checked || item.opened) && (!pass || (item.opened && item.checked)), '图片核查不完整 ' + path);
  }
  if (pass) {
    for (const text of [result.logic, result.experiments, ...result.figures.map(f => f.observation)]) {
      requireCheck(!/(?:未能|无法|未曾|未)(?:实际|成功)?(?:打开|查看|检查|核验|读取|目检)|(?:欠缺|缺少|缺失)(?:关键|必要|原始)|必须(?:补证|修改)|仍需(?:补证|修改)|not (?:opened|checked|reviewed)|missing critical evidence/iu.test(text),
        '通过裁决与核查描述矛盾');
      for (const [, n] of text.matchAll(/(?:只|仅)(?:核查|检查|审阅|复核|审查)了?\s*v(\d+)/giu)) {
        requireCheck(Number(n) === version, '仅核查了其他版次');
      }
    }
  }
}

export function assertApproval(report, subject) {
  validateDecision(report.review, subject);
  requireCheck(['scope', 'version', 'digest'].every(key => report[key] === subject[key]),
    '外层报告与实际稿件不匹配');
  requireCheck(report.approved === true && report.review.verdict === 'pass'
    && report.verdict === 'pass' && !report.validationError && present(report.jobId), '该版本没有有效通过记录');
}

// Both unit review and higher-level reviews use the same evidence contract.
export async function audit({ reader, previous, stage, prompt, subject, reportPath, recheck }) {
  const request = [
    prompt, '本次范围和版次见下方 JSON。复核实际文件后原样返回 scope、version、digest。',
    '逐张按 path 和 kind 记录 opened、checked、observation。上层退修在 targets 填目标编号，单节审稿用空数组。不回传 units。通过时只允许可选的 Status: DONE 状态行与单个 cospan-json 对象。',
    JSON.stringify(subject),
  ].join('\n');
  const session = previous?.resumable
    ? await previous.continue(request, { stage, readonly: true })
    : await reader.run(request, { stage, readonly: true });
  const review = session.data;
  const record = { scope: subject.scope, version: subject.version, digest: subject.digest,
    jobId: session.jobId, review, verdict: review?.verdict, approved: false };
  try {
    requireCheck(present(session.jobId), '缺少独立审稿任务编号');
    validateDecision(review, subject);
    // Cospan extracts the last tagged block. A separate caveat or an earlier
    // decision must not disappear when that block happens to say "pass".
    if (review.verdict === 'pass' && typeof session.text === 'string') {
      const match = /^(?:Status:\s*DONE\s*)?<cospan-json>([\s\S]+)<\/cospan-json>$/iu.exec(session.text.trim());
      requireCheck(match && JSON.stringify(JSON.parse(match[1])) === JSON.stringify(review),
        '审稿正文存在额外意见或与结构化裁决不一致');
    }
    recheck(review);
    record.approved = review.verdict === 'pass';
  } catch (error) {
    record.verdict = 'blocked';
    record.validationError = error.message;
    if (session.text) record.response = session.text;
  }
  save(reportPath, record);
  return { session, record };
}

export async function restrictedRuntime() {
  const runtime = await import(new URL('./runtime.mjs', import.meta.resolve('cospan/flow')));
  const ctx = runtime.ensureFlowContext();
  if (ctx.permissions !== 'restricted') throw new Error('请用 --restricted 或 MCP restricted: true 启动。');
  // 0.2.6 caches the JS evaluator result as part of refine. Registering another
  // top-level checkpoint inside that callback would shift all subsequent steps on replay.
  const insideEvaluation = fn => runtime.runWithFlowContext({ ...ctx, checkpoint: null }, fn);
  return { ...await import('cospan/flow'), insideEvaluation };
}
