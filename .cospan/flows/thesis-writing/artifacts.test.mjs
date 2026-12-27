import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdirSync, mkdtempSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { snapshot } from './artifacts.mjs';

const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAEklEQVR4nGNkYPjPwMDAxAAGAAsfAQMU4wsAAAAAAElFTkSuQmCC', 'base64');
const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const image = { path: 'figures/图表/results.png', kind: 'method' };

function setup(t) {
  const root = mkdtempSync(join(tmpdir(), 'thesis-snapshot-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const dir = join(root, 'v0');
  mkdirSync(join(dir, 'figures/图表'), { recursive: true });
  const put = (path, content) => writeFileSync(join(dir, path), content);
  put('draft.md', '![配对结果](figures/图表/results.svg)');
  put('evidence.md', 'E1');
  put('changes.md', '初稿');
  put(image.path, png);
  put('figures/图表/results.svg', '<svg/>');
  put('figures/图表/results.pdf', 'pdf fixture');
  const data = () => snapshot(dir, [{ ...image, kind: 'data' }], root);
  const method = () => snapshot(dir, [image], root);
  const manifest = (patch = {}) => {
    writeFileSync(join(root, 'input.csv'), 'x,y\n1,2');
    writeFileSync(join(root, 'plot.py'), 'plot()');
    const inputs = { 'input.csv': hash('x,y\n1,2') };
    const sources = { 'plot.py': hash('plot()') };
    put('figures/图表/manifest.json', JSON.stringify({
      schema: 'thesis-figures/1', kind: 'data', inputs, sources,
      renderer: { matplotlib: 'test', fonts: ['SimSun'], width_mm: 156 },
      sha256: { ...inputs, ...sources, 'results.svg': hash('<svg/>'),
        'results.png': hash(png), 'results.pdf': hash('pdf fixture') },
      ...patch,
    }));
  };
  return { root, dir, put, data, method, manifest };
}

test('all files, including sources and revision notes, bind to the reviewed version', t => {
  const { method, put } = setup(t);
  const first = method();
  assert.deepEqual(first, method());
  assert.equal(first.files['figures/图表/results.png'], hash(png));
  put('figures/图表/results.svg', '<svg><title>修订</title></svg>');
  const second = method();
  assert.notEqual(first.digest, second.digest);
  put('changes.md', '补图');
  assert.notEqual(second.digest, method().digest);
});

test('PNG signature with damaged pixels and mislabeled JPEG do not pass', t => {
  const { method, dir, put } = setup(t);
  put(image.path, png.subarray(0, 40));
  assert.throws(method, /解码失败/);
  const path = 'figures/图表/results.jpg';
  put(path, png);
  assert.throws(() => snapshot(dir, [{ path, kind: 'scene' }]), /解码失败/);
});

test('only local, paired inline figures can be reviewed', t => {
  const { dir, put, method } = setup(t);
  assert.throws(() => snapshot(dir, []), /缺少同名预览/);
  assert.throws(() => snapshot(dir, [image, image]), /预览重复/);
  for (const draft of ['![图](../v0/figures/图表/results.svg)', '![[图表.png]]', '![图][1]',
    '<img src="abc">', '![图](figures/../../abc.png)', '![图](https://example.org/abc.png)']) {
    put('draft.md', draft);
    assert.throws(method);
  }
  put('draft.md', '没有图');
  assert.throws(method, /无匹配正文图/);
});

test('directory links are not followed', t => {
  const { root, dir, method } = setup(t);
  symlinkSync(root, join(dir, 'linked'), process.platform === 'win32' ? 'junction' : 'dir');
  assert.throws(method, /链接/);
});

test('missing and incomplete manifests cannot qualify as data plots', t => {
  const { data, manifest, method } = setup(t);
  assert.throws(data, /缺少生成清单/);
  manifest({ sha256: { 'results.png': hash(png) } });
  assert.throws(data, /未登记来源/);
  manifest({ inputs: {} });
  assert.throws(data, /缺少生成信息/);
  manifest();
  assert.throws(method, /误标/);
});

test('data plot checks the input, generator, source and preview against the manifest', t => {
  const { root, data, put, manifest } = setup(t);
  manifest();
  assert.ok(data().digest);
  for (const file of ['input.csv', 'plot.py']) {
    writeFileSync(join(root, file), 'changed');
    assert.throws(data, /来源校验失败/);
    manifest();
  }
  put(image.path, 'changed');
  assert.throws(data, /输出与清单不符/);
  put(image.path, png);
  put('figures/图表/results.svg', '<svg><title>修改</title></svg>');
  assert.throws(data, /输出与清单不符/);
});
