import test from 'node:test';
import assert from 'node:assert/strict';
import { headingIssues, parseOutline } from './outline.mjs';

test('groups modeling, splits full modules and experiments, and keeps each title once', () => {
  const source = [
    '# 第二章 契约', '## 2.3 实验', '### 2.3.1 数据集',
    '# 第三章 工艺规划', '## 3.1 引言', '## 3.2 问题建模',
    '### 3.2.1 定义', '### 3.2.2 约束', '### 3.2.3 求点', '### 3.2.4 小结',
    '## 3.3 方法', '### 3.3.1 工步编排', '#### 3.3.1.1 核验',
    '### 3.3.2 工艺点求解', '## 3.4 实验', '### 3.4.1 规划验证', '### 3.4.2 回放',
    '## 3.5 本章小结', '# 第4章 程序', '## 4.1 生成',
  ];
  const chapters = parseOutline(source.join('\r\n'));
  assert.deepEqual(chapters.map(c => c.id), ['2', '3', '4']);
  assert.deepEqual(chapters[1].units.map(u => u.id), ['3.1', '3.2', '3.3.1', '3.3.2', '3.4.1', '3.4.2', '3.5']);
  assert.equal(chapters[1].units[1].headings.length, 5);
  assert.deepEqual(chapters.flatMap(c => [c.title, ...c.units.flatMap(u => u.headings)]),
    source.map(line => line.replace(/^#+ /, '')));
});

test('ignores YAML, comments, code and display math without creating accidental jobs', () => {
  const source = [
    '\uFEFF---', '# 1 笔记属性', '---', '# 论文', '## 3. 工艺规划',
    '<!--', '## 第4章 未采用', '-->', '%%', '## 第四章 备注', '%%',
    '````md', '```', '## 4 示例', '````', '~~~', '# 4 其他示例', '~~~',
    '$$', '## 5 样例', '$$', '### 3．4　实验 %%备注%%', '#### 细节',
    '## 第十一章 讨论', '### 11.1说明',
  ];
  const [first, last] = parseOutline(source.join('\n'));
  assert.equal(first.level, 2);
  assert.deepEqual(first.units, [{ id: '3.4', title: '3．4　实验', headings: ['3．4　实验', '细节'],
    headingMetadata: [{ id: '3.4', title: '3．4　实验', level: 3 }, { id: null, title: '细节', level: 4 }] }]);
  assert.equal(last.id, '11');
});

test('checks levels against the source, even under an extra vault title', () => {
  const body = '### 3.2 问题建模\n#### 3.2.1 订单\n##### （1）原料\n#### 3.2.2 路线';
  const [chapter] = parseOutline('# 论文\n## 第三章 方法\n' + body + '\n## 参考文献\n### 文献列表\n## 附录 A');
  const unit = chapter.units[0];
  assert.deepEqual(unit.headingMetadata.map(h => h.level), [3, 4, 5, 4]);
  assert.deepEqual(headingIssues(body + '\n$$\n# 3.99 测试\n$$\n~~~\n## 不算标题\n~~~', unit), []);
  const flat = headingIssues(body.replace(/^#{4,}/gmu, '###'), unit);
  assert.equal(flat.length, 3);
  assert.deepEqual(flat[0].unitIds, ['3.2']);
  assert.match(flat[0].message, /#### 3\.2\.1 订单/);
  for (const draft of [body.replace('路线', '算法'), body.replace('3.2.1', '3.2.3'), body + '\n### 3.2.3 新增',
    body.slice(0, body.lastIndexOf('\n')), body + '\n~~~']) {
    assert.ok(headingIssues(draft, unit).length);
  }
});

test('a split module retains its parent levels only in the first writing unit', () => {
  const [chapter] = parseOutline('# 第三章\n## 3.3 方法\n### 3.3.1 A\n#### （1）步骤\n### 3.3.2 B');
  const [first, next] = chapter.units;
  assert.deepEqual(first.headingMetadata.map(h => h.level), [2, 3, 4]);
  assert.deepEqual(headingIssues('### 3.3.2 B', next), []);
  assert.equal(headingIssues('## 3.3.2 B', next).length, 1);
});

test('refuses ambiguous or truncated numbered outlines', () => {
  for (const text of [
    '# 无编号', '# 第三章', '# 3.1 引言', '# 第三章\n## 4.1 越界',
    '# 第三章\n## 3.2.1 缺少父标题', '# 第三章\n## 3.2 A\n## 3.2 B',
    '# 第三章\n## 3.2 A\n## 3.1 B', '# 第三章\n## 3.2 A\n## B',
    '# 第三章\n## 3.2 A\n<!--', '# 第三章\n## 3.2 A\n~~~',
  ]) assert.throws(() => parseOutline(text));
});
