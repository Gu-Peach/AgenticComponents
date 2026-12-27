import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { lstatSync, readFileSync, readdirSync } from 'node:fs';
import { join, posix, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const decoder = fileURLToPath(new URL('./check_images.py', import.meta.url));
const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const stem = path => path.slice(0, -posix.extname(path).length);
const raster = /\.(png|jpe?g)$/iu;
const empty = hash('');
const dataMarker = 'AgenticComponents:thesis-figures/1:data';

function requireThat(condition, message) {
  if (!condition) throw new Error(message);
}

function localPath(path) {
  return typeof path === 'string' && !/[\\:\0]/u.test(path)
    && path.split('/').every(part => part && part !== '.' && part !== '..');
}

// A submission includes all its files, even source diagrams and tables not linked from the draft.
function inventory(folder, files, prefix = '') {
  requireThat(lstatSync(folder).isDirectory(), '版本目录异常或为链接 ' + folder);
  for (const name of readdirSync(folder).sort()) {
    const file = join(folder, name);
    const path = prefix + name;
    const stat = lstatSync(file);
    if (stat.isDirectory()) inventory(file, files, path + '/');
    else {
      requireThat(stat.isFile() && localPath(path), '送审目录包含链接或特殊文件 ' + path);
      files[path] = hash(readFileSync(file));
    }
  }
}

function checkSource(root, path, digest) {
  requireThat(localPath(path), '实验图来源必须使用仓库相对路径 ' + path);
  let file = root;
  const parts = path.split('/');
  for (const part of parts.slice(0, -1)) {
    file = join(file, part);
    requireThat(lstatSync(file).isDirectory(), '数据目录异常或为链接 ' + path);
  }
  file = join(file, parts.at(-1));
  requireThat(lstatSync(file).isFile() && digest === hash(readFileSync(file)), '实验图来源校验失败 ' + path);
}

function checkManifest(root, folder, files, path) {
  const dir = posix.dirname(path);
  const name = dir + '/manifest.json';
  requireThat(files[name], '实验图缺少生成清单 ' + name);
  const m = JSON.parse(readFileSync(join(folder, name), 'utf8'));
  const mapping = value => value && typeof value === 'object' && !Array.isArray(value)
    && Object.keys(value).length > 0;
  requireThat(m?.schema === 'thesis-figures/1' && m.kind === 'data' && mapping(m.sha256)
    && mapping(m.inputs) && mapping(m.sources) && typeof m.renderer?.matplotlib === 'string'
    && m.renderer.matplotlib.trim() && Array.isArray(m.renderer.fonts) && m.renderer.fonts.length
    && m.renderer.fonts.every(font => typeof font === 'string' && font.trim())
    && Number.isFinite(m.renderer.width_mm) && m.renderer.width_mm > 0,
    '实验图清单缺少生成信息 ' + name);
  const listed = new Set(Object.values(m.sha256));
  for (const group of [m.inputs, m.sources]) {
    for (const [source, digest] of Object.entries(group)) {
      requireThat(group === m.inputs || !Object.hasOwn(m.inputs, source), '来源与绘图程序重名 ' + source);
      requireThat(listed.has(digest), '实验图清单未登记来源哈希 ' + source);
      checkSource(root, source, digest);
    }
  }
  // Catch missing input records and stale sibling plots in a multi-panel export.
  const sources = new Set([...Object.values(m.inputs), ...Object.values(m.sources)]);
  for (const [key, digest] of Object.entries(m.sha256)) {
    if (sources.has(digest)) continue;
    requireThat(posix.basename(key) === key && files[dir + '/' + key] === digest && digest !== empty,
      '实验图输出与清单不符 ' + key);
  }
  for (const ext of ['.svg', '.pdf', '.png']) {
    const file = stem(path) + ext;
    requireThat(files[file] && files[file] !== empty && m.sha256[posix.basename(file)] === files[file],
      '实验图输出与清单不符 ' + file);
  }
  requireThat(path.endsWith('.png'), '数据图应使用绘图脚本原始 PNG 预览 ' + path);
}

// Do not trust the declared kind alone. All three plot_export formats carry the
// marker, including when a preview is copied or renamed without its manifest.
function isDataExport(folder, files, path, source) {
  const base = stem(path);
  const svg = base + '.svg';
  for (const file of new Set([path, source, svg, base + '.pdf', base + '.png'])) {
    if (!files[file]) continue;
    const bytes = readFileSync(join(folder, file));
    if (bytes.includes(dataMarker)) return true;
    // Older Matplotlib exports have no kind tag. Check actual plotting elements
    // or the numeric three-line table, not merely a filename or a creator label.
    if (/\.svg$/iu.test(file)) {
      const xml = bytes.toString('utf8');
      if (!xml.includes('<dc:title>Matplotlib ')) continue;
      const ticks = xml.includes('id="matplotlib.axis_') && /id="[xy]tick_\d+"/u.test(xml);
      const table = xml.includes('id="LineCollection_3"') && xml.includes('id="text_10"');
      if ((ticks || table) && /<!--\s*\d/u.test(xml)) return true;
    }
    if (!files[svg] && /\.png$/iu.test(file) && bytes.length >= 24 &&
        bytes.includes('tEXtSoftware\0Matplotlib version')) {
      // A standalone legacy raster matches the project's 156 mm, 300 dpi preset.
      const phys = bytes.indexOf('pHYs');
      const ppm = Math.round(300 / 0.0254);
      if (bytes.readUInt32BE(16) === Math.floor(0.156 * ppm) && phys > 0 && phys + 13 <= bytes.length &&
          bytes.readUInt32BE(phys + 4) === ppm && bytes.readUInt32BE(phys + 8) === ppm &&
          bytes[phys + 12] === 1) return true;
    }
  }
  return false;
}

function checkFigures(folder, root, draft, files, figures) {
  const references = new Map();
  // Restrict the staging format to inline, local Markdown. Do not silently skip embeds.
  const inline = /!\[[^\]\r\n]*\]\((?:<([^<>\r\n]+)>|([^\s()<>]+))\)/uy;
  for (const match of draft.matchAll(/!\[|<(?:img|picture|svg)\b/giu)) {
    inline.lastIndex = match.index;
    const link = inline.exec(draft);
    const path = link?.[1] || link?.[2];
    requireThat(path?.startsWith('figures/') && localPath(path) && /\.(svg|pdf|png|jpe?g)$/iu.test(path),
      '送审图片请使用本版行内链接 ![图题](figures/文件名)');
    requireThat(files[path] && files[path] !== empty, '正文图片缺失或为空 ' + path);
    requireThat(!references.has(stem(path)) || references.get(stem(path)) === path, '同名图源有歧义 ' + path);
    references.set(stem(path), path);
  }
  requireThat(Array.isArray(figures), '未提供图片清单');
  for (const { path, kind } of figures) {
    requireThat(['data', 'method', 'scene'].includes(kind), '未知插图类别 ' + kind);
    requireThat(localPath(path) && raster.test(path) && files[path], '图片预览缺失或路径无效 ' + path);
    const source = references.get(stem(path));
    requireThat(source && (!raster.test(source) || source === path), '预览重复或无匹配正文图 ' + path);
    references.delete(stem(path));
    if (kind === 'data') checkManifest(root, folder, files, path);
    else {
      requireThat(!isDataExport(folder, files, path, source),
        '检测到实验数据图导出特征，请按 data 送审并提供生成清单 ' + path);
      const manifest = posix.dirname(path) + '/manifest.json';
      if (files[manifest]) {
        const m = JSON.parse(readFileSync(join(folder, manifest), 'utf8'));
        requireThat(m?.kind !== 'data' || !m.sha256?.[posix.basename(path)], '实验图误标为其他类别 ' + path);
      }
    }
  }
  requireThat(!references.size, '正文插图缺少同名预览 ' + [...references.values()].join('、'));
  if (!figures.length) return;
  const result = spawnSync(process.env.THESIS_PYTHON || 'python', ['-B', '-X', 'utf8', decoder], {
    encoding: 'utf8', windowsHide: true, timeout: 60000,
    input: JSON.stringify(figures.map(({ path }) => ({ path: join(folder, path), sha256: files[path] }))),
  });
  requireThat(result.status === 0, '预览图解码失败，请检查图片和 Python Pillow。' +
    (result.error?.message || result.stderr?.trim() || ''));
}

export function snapshot(versionDir, figures, root = process.cwd()) {
  const folder = resolve(versionDir);
  const files = Object.create(null);
  inventory(folder, files);
  for (const name of ['draft.md', 'evidence.md', 'changes.md']) {
    requireThat(files[name] && readFileSync(join(folder, name), 'utf8').trim(), '送审文件缺失或为空 ' + name);
  }
  checkFigures(folder, root, readFileSync(join(folder, 'draft.md'), 'utf8'), files, figures);
  const images = figures.map(({ path, kind }) => [path, kind]).sort(([a], [b]) => a < b ? -1 : a > b ? 1 : 0);
  return { digest: hash(JSON.stringify({ files, images })), files: { ...files } };
}
