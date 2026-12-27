import { lstatSync, readFileSync } from 'node:fs';
import { basename, join, resolve } from 'node:path';
import { parseOutline, visibleLines } from './outline.mjs';
import { buildRegistry } from './registry.mjs';
import { local, stop, verifyUnit, writeUnit } from '../thesis-writing/flow.mjs';
import {
  assertApproval, audit, directory, hash, list, object, read, restrictedRuntime,
  reviewer, save, start, string,
} from '../thesis-writing/review.mjs';

const digest = value => hash(JSON.stringify(value));
const planSchema = object({ units: list(object({ id: string, focus: string, evidence: string })) });
const flatten = chapters => chapters.flatMap(c => c.units);
const ids = chapters => flatten(chapters).map(u => u.id);
const isSame = (a, b) => digest(a) === digest(b);

function outlineOf(cwd, options) {
  const { outline, chapters: selection, task, mode = 'preview' } = options;
  if (typeof outline !== 'string' || !/\.md$/iu.test(outline) || !['preview', 'write'].includes(mode)
      || (mode === 'write' && (typeof task !== 'string' || !task.trim()))) {
    throw new Error('指定 outline 的 Markdown 文件路径。正式写审需 mode=write 和 task。');
  }
  const path = resolve(cwd, outline);
  if (!lstatSync(path).isFile()) throw new Error('提纲须为普通 Markdown 文件');
  const source = readFileSync(path);
  const all = parseOutline(source.toString('utf8'));
  if (selection !== undefined && (!Array.isArray(selection) || !selection.length ||
      new Set(selection).size !== selection.length || selection.some(id => !all.some(c => c.id === id)))) {
    throw new Error('chapters 须为提纲中的章号字符串数组，不能重复');
  }
  const chapters = selection ? all.filter(c => selection.includes(c.id)) : all;
  return { sourceHash: hash(source), chapters, entire: !selection, task, mode };
}

function stagesFor({ chapters, entire }) {
  const stages = chapters.map(c => ({ name: 'chapter-' + c.id, units: ids([c]), goal:
    c.title + ' 整章审查。逐节核对计划覆盖、衔接、符号、实验及图表，确认引言和小结忠于证据。' }));
  const core = chapters.filter(c => ['2', '3', '4'].includes(c.id));
  if (core.length === 3) stages.push({ name: 'cross', units: ids(core), goal:
    '独立核对第二至四章的契约、设备编号、工艺点、DSL 输入输出和实验边界。严查参考程序与生成程序、冻结版本与样本混用。' });
  const onlyCore = core.length === 3 && chapters.length === core.length;
  if (entire || (chapters.length > 1 && !onlyCore)) {
    stages.push({ name: entire ? 'final' : 'selected', units: ids(chapters), goal:
      '对所列全部章节独立终审。检查研究问题、贡献、方法、结论、引文、术语、公式及图表交叉引用。不得声称已审未列出的材料。' });
  }
  return stages;
}

function assessment(folder, name, version, index) {
  const scope = basename(folder) + ':' + name;
  const figures = name === 'plan' ? [] : index.units.flatMap(unit => unit.figures.map(f => ({
    ...f, path: unit.path + '/' + f.path,
  })));
  const subject = { scope, version, digest: digest(index), figures, units: index.units.map(u => u.id) };
  return { subject, file: join(folder, name + '-v' + version + '.json'),
    reportPath: join(folder, name + '-review-v' + version + '.json') };
}

async function reviewIndex({ cwd, folder, agent, name, version, index, goal, recheck }) {
  const { file, subject, reportPath } = assessment(folder, name, version, index);
  save(file, index);
  const { record } = await audit({
    reader: reviewer(agent, cwd), stage: name + '-review-' + version, subject, reportPath,
    prompt: [
      goal, '打开 ' + local(cwd, file) + '，按索引顺序阅读所列材料及实际证据。路径从仓库根目录起算。',
      '核查原提纲 ' + local(cwd, join(folder, 'outline.json')) + ' 中的目标与标题，不遗漏任何单元。',
      '需修改时 requiredChanges 写明依据和改法，targets 只填有问题的单元 ID。不得改文件。',
    ].join('\n'),
    recheck(review) {
      if (!isSame(read(file), index)) throw new Error('受审索引发生变化');
      recheck(review);
    },
  });
  return record;
}

async function makePlan(cwd, folder, outline, agent) {
  const planner = agent('codex', { cwd, readonly: true, role: 'planner', schema: planSchema,
    instructions: '只读。遵循 AGENTS.md 和 thesis-collab，阅读 test/README.md 及对应实验归档。按单元写出论证问题与实际可查的证据路径，不撰稿、不委派。' });
  const prompt = ['按下列单元顺序原样保留 ID，每单元提供 focus 和 evidence。', outline.task, JSON.stringify(outline.chapters)].join('\n');
  let session, feedback = '';
  for (let version = 0; version <= 3; version++) {
    const options = { stage: 'plan-' + version, readonly: true };
    session = session?.resumable ? await session.continue(feedback, options) : await planner.run(feedback + prompt, options);
    const units = session.data.units;
    if (!isSame(units.map(u => u.id), ids(outline.chapters))) return stop('计划的单元编号或顺序与提纲不符。');
    const index = { outline: digest(outline), jobId: session.jobId, units };
    const record = await reviewIndex({ cwd, folder, agent, name: 'plan', version, index,
      goal: '只审核章节计划。核对研究材料是否可得、问题与证据是否匹配、方法和实验分组是否合理。',
      recheck: () => checkOutline(folder, outline),
    });
    if (record.approved) return { version, index };
    feedback = record.validationError || JSON.stringify(record.review);
    if (record.verdict !== 'revise') return stop(feedback);
  }
  return stop('计划修订达到上限。' + feedback);
}

function checkOutline(folder, outline) {
  if (!isSame(read(join(folder, 'outline.json')), outline)) throw new Error('提纲记录已变化');
}

function unitRecord(cwd, folder, entry) {
  const { id, attempt, version, digest: expected } = entry;
  if (!/^\d+(?:\.\d+)+$/.test(id) || !Number.isSafeInteger(attempt) || attempt < 0) throw new Error('单元索引异常');
  const name = 'unit-' + id + '-' + attempt;
  const path = join(folder, name);
  if (!lstatSync(path).isDirectory()) throw new Error('单元目录异常');
  const receipt = verifyUnit(path, cwd);
  if (receipt.scope !== basename(folder) + ':' + name || version !== receipt.version || expected !== receipt.digest) {
    throw new Error('单元版本或内容发生变化 ' + id);
  }
  return { id, attempt, version, digest: expected, path: local(cwd, receipt.dir), figures: receipt.figures };
}

function indexOf(cwd, folder, outline, plan, entries) {
  const units = entries.map(entry => unitRecord(cwd, folder, entry));
  const registry = buildRegistry(units.map(u => ({ id: u.id, dir: join(cwd, u.path) })));
  for (const unit of units) {
    const expected = flatten(outline.chapters).find(u => u.id === unit.id).headings;
    const draft = readFileSync(join(cwd, unit.path, 'draft.md'), 'utf8');
    const actual = visibleLines(draft).map(line => /^ {0,3}#{1,6}\s+(.+?)\s*$/u.exec(line)?.[1])
      .filter(Boolean).map(h => h.replace(/\s+#+$/u, '').trim());
    if (!isSame(actual, expected)) registry.issues.push({ unitIds: [unit.id], message: '标题与提纲不一致，应为 ' + expected.join('、') });
  }
  return { plan: 'plan-v' + plan.version + '.json', planDigest: digest(plan.index), units, registry };
}

function verifyIndex(folder, name, version, index) {
  if (!Number.isSafeInteger(version) || version < 0) throw new Error('索引版本异常');
  const { file, reportPath, subject } = assessment(folder, name, version, index);
  if (!isSame(read(file), index)) throw new Error('索引已过期 ' + name);
  assertApproval(read(reportPath), subject);
}

export function verifyBook(folder, cwd, receipt = read(join(folder, 'approved.json'))) {
  const outline = outlineOf(cwd, read(join(folder, 'request.json')));
  checkOutline(folder, outline);
  if (outline.mode !== 'write' || !isSame(receipt.units.map(u => u.id), ids(outline.chapters))) throw new Error('选定章节不完整');
  if (!Number.isSafeInteger(receipt.plan) || receipt.plan < 0) throw new Error('计划版本异常');
  const plan = { version: receipt.plan, index: read(join(folder, 'plan-v' + receipt.plan + '.json')) };
  if (plan.index.outline !== digest(outline) || !isSame(plan.index.units.map(u => u.id), ids(outline.chapters))) {
    throw new Error('计划与原提纲不一致');
  }
  verifyIndex(folder, 'plan', plan.version, plan.index);
  for (const stage of stagesFor(outline)) {
    const index = indexOf(cwd, folder, outline, plan, receipt.units.filter(u => stage.units.includes(u.id)));
    if (index.registry.issues.length || (stage.name === 'final' && index.registry.unresolved.length)) {
      throw new Error('存在未解决的登记问题');
    }
    verifyIndex(folder, stage.name, receipt.reviews[stage.name], index);
  }
  return receipt.units;
}

export async function runBook(context, services) {
  const folder = start(context);
  if (!folder) return '章节调度已加载。未调用模型。';
  const { cwd, flowId } = context;
  const request = JSON.parse(context.prompt);
  const outline = outlineOf(cwd, request);
  save(join(folder, 'request.json'), request);
  save(join(folder, 'outline.json'), outline);
  if (outline.mode === 'preview') return [local(cwd, join(folder, 'outline.json')), ...ids(outline.chapters)].join('\n');

  const plan = await makePlan(cwd, folder, outline, services.agent);
  if (plan.blocked) return plan;
  const stages = stagesFor(outline);
  const current = new Map();
  const reviews = {};
  const counts = new Map();
  const units = flatten(outline.chapters);

  async function write(id, feedback = '') {
    const prior = current.get(id);
    const attempt = prior ? prior.attempt + 1 : 0;
    const name = 'unit-' + id + '-' + attempt;
    const before = [...current.values()];
    const contextPath = join(folder, name + '-context.json');
    save(contextPath, indexOf(cwd, folder, outline, plan, before));
    const task = { ...units.find(u => u.id === id), ...plan.index.units.find(u => u.id === id) };
    const result = await writeUnit({
      cwd, folder: directory(folder, name), scope: flowId + ':' + name, registry: true,
      prompt: [
        outline.task, '只写指定单元。将 headings 中的标题逐个原样写成 Markdown 井号标题，不得增删。不要另加章标题。',
        '按 .cospan/flows/thesis-book/registry.md 在每版提交 registry.json。阅读已完成稿件与登记表 ' + local(cwd, contextPath),
        '全章计划见 ' + local(cwd, join(folder, 'plan-v' + plan.version + '.json')),
        feedback && '对照上下文中本单元旧稿和审查意见修订。' + feedback,
        JSON.stringify(task),
      ].join('\n'),
    }, services);
    if (result.blocked) return result;
    current.set(id, { id, attempt, version: result.version, digest: result.digest });
    for (const stage of stages) if (stage.units.includes(id)) delete reviews[stage.name];
  }

  // Changing a unit invalidates precisely the approvals that included that unit.
  // Always revisit the earliest invalidated scope before a broader review.
  for (;;) {
    const stage = stages.find(s => !Object.hasOwn(reviews, s.name));
    if (!stage) break;
    for (const id of stage.units) {
      if (!current.has(id)) {
        const blocked = await write(id);
        if (blocked) return blocked;
      }
    }
    const version = counts.get(stage.name) || 0;
    counts.set(stage.name, version + 1);
    const entries = stage.units.map(id => current.get(id));
    const refresh = () => indexOf(cwd, folder, outline, plan, entries);
    const index = refresh();
    const issues = [...index.registry.issues];
    if (stage.name === 'final') {
      for (const item of index.registry.unresolved) issues.push({ ...item, message: '全文引用缺少定义 ' + item.key });
    }
    let targets, feedback;
    if (issues.length) {
      save(join(folder, stage.name + '-issues-v' + version + '.json'), issues);
      targets = [...new Set(issues.flatMap(issue => issue.unitIds))];
      feedback = JSON.stringify(issues);
    } else {
      const record = await reviewIndex({ cwd, folder, agent: services.agent, name: stage.name, version, index,
        goal: stage.goal,
        recheck() {
          if (!isSame(refresh(), index)) throw new Error('审稿期间章节内容变化');
        },
      });
      if (record.approved) {
        reviews[stage.name] = version;
        continue;
      }
      feedback = record.validationError || JSON.stringify(record.review);
      if (record.verdict !== 'revise') return stop(feedback);
      targets = [...new Set(record.review.targets)];
    }
    if (version >= 3) return stop(stage.name + ' 复核达到上限。' + feedback);
    for (const id of targets) {
      const blocked = await write(id, feedback);
      if (blocked) return blocked;
    }
  }
  const receipt = { plan: plan.version, reviews, units: [...current.values()] };
  verifyBook(folder, cwd, receipt);
  save(join(folder, 'approved.json'), receipt);
  return '所列编号章节已通过，尚未写回 Obsidian。\n' + local(cwd, join(folder, 'approved.json'));
}

export default async function thesisBook(context) {
  return runBook(context, await restrictedRuntime());
}
