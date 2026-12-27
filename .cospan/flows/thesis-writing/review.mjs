import { createHash } from 'node:crypto';
import { existsSync, lstatSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { isDeepStrictEqual } from 'node:util';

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
const inspectedFigure = object({ ...figureFields, opened: boolean, checked: boolean, observation: string });
const resolution = object({
  id: string, status: { enum: ['resolved', 'unresolved', 'rebuttalAccepted'] }, reason: string,
});
const reviewSchema = object({
  scope: string, version: { type: 'integer', minimum: 0 }, digest: string,
  verdict: { enum: ['pass', 'revise', 'blocked'] },
  logic: string, experiments: string, checksCompleted: boolean,
  figures: list(inspectedFigure),
  missingEvidence: list(string), requiredChanges: list(string), targets: list(string),
});

function contract(subject) {
  const properties = { ...reviewSchema.properties, resolutions: list(resolution) };
  return subject.issues?.length ? object(properties) : { ...reviewSchema, properties };
}

export function reviewer(agent, cwd) {
  return agent('agy', {
    // Cospan 0.2.6 repairs invalid schema replies in a second job and discards
    // the first response. Supply the contract as text and validate locally.
    cwd, role: 'reviewer', readonly: true, schema: null,
    instructions: '只读独立审查，不代写或委派。仅用 read_file 直接查看文字和图像。无交互受限环境不能执行命令，勿用 run_command。读 AGENTS.md、.agents/skills/thesis-review/SKILL.md 和其 references/decision.md。除宿主状态行外，只交付一份带 cospan-json 标签的结构化结果。',
  });
}

function requireCheck(ok, message) {
  if (!ok) throw new Error(message);
}
const present = text => typeof text === 'string' && text.trim().length > 0;

function exactKeys(item, schema) {
  return item && schema.required.every(k => Object.hasOwn(item, k))
    && Object.keys(item).every(k => Object.hasOwn(schema.properties, k));
}

// Only use text to veto explicit contradictions. A historical failure followed
// by an explicit successful inspection of the current version is not a veto.
function checkCurrentClaims(text, version) {
  const current = text.replace(
    /(?:上(?:一)?版|前一版|上一轮|上次|此前|之前)[^。；;，,\n]*[。；;，,]\s*(?=(?:本版|本次|本轮|当前|现)(?:已经|已|可以|能)(?:成功|重新|实际)?(?:打开|查看|检查|加载|读取|核验|目检))/gu,
    '',
  );
  const unread = /(?:未能|无法|未曾|未)(?:实际|成功)?(?:打开|查看|检查|核验|读取|目检)|(?:图片|原图|图像|预览图?|图表)(?:打开|读取|加载|解码)失败|(?:仅|只)(?:能|有)?(?:读|看|查阅|查看|读取)(?:了|过)?(?:图注|图题|标题|脚本)|not (?:opened|checked|reviewed)/iu;
  const missing = /(?:欠缺|缺少|缺失)(?:关键|必要|原始)|必须(?:补证|修改)|仍需(?:补证|修改)|missing critical evidence/iu;
  requireCheck(!unread.test(current) && !missing.test(current), '通过裁决与核查描述矛盾');
  for (const [, n] of current.matchAll(/(?:只|仅)(?:核查|核对|检查|审阅|复核|审查)了?\s*v(\d+)/giu)) {
    requireCheck(Number(n) === version, '仅核查了其他版次');
  }
}

export function validateDecision(result, subject) {
  const { scope, version, digest, figures, units = [], issues = [] } = subject;
  requireCheck(result?.scope === scope && result.version === version && result.digest === digest,
    '审稿范围、版本或文件指纹不匹配');
  requireCheck(exactKeys(result, contract(subject))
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
    requireCheck(matches.length === 1 && exactKeys(item, inspectedFigure) && present(item.observation)
      && typeof item.opened === 'boolean' && typeof item.checked === 'boolean'
      && (!item.checked || item.opened) && (!pass || (item.opened && item.checked)), '图片核查不完整 ' + path);
  }
  const { resolutions = [] } = result;
  const pending = new Set(issues.map(issue => issue.id));
  requireCheck(Array.isArray(resolutions) && resolutions.length === issues.length, '原审稿意见未逐条复核');
  for (const item of resolutions) {
    requireCheck(exactKeys(item, resolution) && present(item.id) && pending.delete(item.id)
      && resolution.properties.status.enum.includes(item.status) && present(item.reason), '复核编号重复、未知或未给出裁决依据');
    requireCheck(!pass || item.status !== 'unresolved', '原审稿意见尚未解决 ' + item.id);
  }
  if (pass) {
    checkCurrentClaims(result.logic, version);
    checkCurrentClaims(result.experiments, version);
    for (const image of result.figures) checkCurrentClaims(image.observation, version);
  }
}

function parseResponse(response) {
  requireCheck(present(response), '缺少首次审稿原文，须重新审查');
  const match = /^(?:Status:\s*(DONE|DONE_WITH_CONCERNS|BLOCKED)\s*)?<cospan-json>([\s\S]+)<\/cospan-json>$/iu.exec(response.trim());
  requireCheck(match, '审稿原文存在额外意见或格式错误，须重新审查');
  const review = JSON.parse(match[2]);
  // JSON.parse would silently overwrite the earlier occurrence of a field.
  const stack = [];
  for (const [token, key] of match[2].matchAll(/("(?:[^"\\]|\\.)*")\s*:?|[{}]/gu)) {
    if (token === '{') stack.push(new Set());
    else if (token === '}') stack.pop();
    else if (token.endsWith(':')) {
      const name = JSON.parse(key);
      requireCheck(!stack.at(-1).has(name), '审稿原文中字段重复 ' + name);
      stack.at(-1).add(name);
    }
  }
  const status = match[1]?.toUpperCase();
  requireCheck(!status || status === 'DONE' || (review?.verdict !== 'pass'
    && (status !== 'BLOCKED' || review?.verdict === 'blocked')), '宿主状态与审稿裁决矛盾');
  return review;
}

function validateSource(report, subject) {
  const { jobId, origin, response, responseSha256 } = report;
  requireCheck(present(jobId) && origin?.id === jobId && origin.target === 'agy'
    && origin.flowId === subject.scope.split(':')[0], '独立审稿任务身份不一致');
  requireCheck((origin.expectedPrevious === null || present(origin.expectedPrevious))
    && origin.continuedFrom === origin.expectedPrevious && origin.continuedFrom !== jobId,
    '发现自动格式修复或非预期续接任务，须重新审查');
  requireCheck(present(response) && hash(response) === responseSha256, '首次审稿原文缺失或指纹不匹配');
}

export function assertReview(report, subject) {
  validateSource(report, subject);
  requireCheck(isDeepStrictEqual(parseResponse(report.response), report.review), '首次审稿原文与归档意见不一致');
  validateDecision(report.review, subject);
  requireCheck(['scope', 'version', 'digest'].every(key => report[key] === subject[key]),
    '外层报告与实际稿件不匹配');
  requireCheck(!report.validationError && report.verdict === report.review.verdict
    && report.approved === (report.verdict === 'pass'), '审稿记录与裁决不一致');
}

export function assertApproval(report, subject) {
  assertReview(report, subject);
  requireCheck(report.approved, '该版本没有有效通过记录');
}

// Both unit review and higher-level reviews use the same evidence contract.
export async function audit({ reader, previous, stage, prompt, subject, reportPath, recheck }) {
  const request = [
    prompt, '本次范围和版次见下方 JSON。复核实际文件后原样返回 scope、version、digest。',
    '只能用 read_file 读文件和图片。禁止调用 run_command、脚本或终端。文件清单和摘要由流程复算，不要自行运行哈希命令。若必要证据无法直接核对，明确写 blocked 与原因。',
    '逐张按 path 和 kind 记录 opened、checked、observation。上层退修在 targets 填目标编号，单节审稿用空数组。不回传 units。通过时只允许可选的 Status: DONE 状态行与单个 cospan-json 对象。',
    '对 issues 中的每个 id 在 resolutions 逐一给出状态和复核依据。未解决的意见不得通过。没有历史事项时该数组留空。不要回传 issues。',
    '只提交一次 <cospan-json>…</cospan-json>。返回对象须遵循 ' + JSON.stringify(contract(subject)),
    JSON.stringify(subject),
  ].join('\n');
  const turn = { stage, readonly: true, schema: null };
  const session = previous?.resumable ? await previous.continue(request, turn) : await reader.run(request, turn);
  const response = session.rawText ?? session.text;
  const job = session.rawJob;
  const expectedPrevious = previous?.resumable ? previous.jobId : null;
  const origin = {
    id: job ? job.id : session.jobId,
    target: job ? job.target : session.target ?? 'agy',
    flowId: job ? job.flow_id : subject.scope.split(':')[0],
    expectedPrevious, continuedFrom: job ? job.continued_from ?? null : expectedPrevious,
  };
  const record = { scope: subject.scope, version: subject.version, digest: subject.digest,
    jobId: session.jobId, origin, response, responseSha256: present(response) ? hash(response) : null,
    verdict: 'blocked', approved: false };
  try {
    validateSource(record, subject);
    record.review = parseResponse(response);
    validateDecision(record.review, subject);
    recheck(record.review);
    record.verdict = record.review.verdict;
    record.approved = record.verdict === 'pass';
  } catch (error) {
    record.validationError = error.message;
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
