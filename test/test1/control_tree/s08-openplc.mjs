// S08-O: draw the archived DSL, the compiled tree and the actual OpenPLC ST.
// Run node s08-openplc.mjs [--check] from this directory.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { loadScene } from "./build.mjs";
import { xml } from "./diagram.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const lab = path.dirname(here);
const program = path.join(lab, "results/openplc/programs/S08-O");
const file = path.join(
  here,
  "output",
  "图2-14-S08工艺领域语言经控制树到OpenPLC结构化文本的映射.svg",
);
const read = (f) => fs.readFileSync(f, "utf8").replace(/^\uFEFF/, "");
const json = (f) => JSON.parse(read(f));
const snapshot = json(path.join(lab, "dataset/scenes/manifest.json")).find(
  (r) => r.scene === "S08",
);
assert.ok(snapshot);
const g = loadScene(
  path.resolve(lab, "../../apps/public/scene"),
  "S08",
  snapshot,
);
const [seq] = g.root.children;
const calls = seq.children;
const source = g.scene.source.split(/\r?\n/);
const map = json(path.join(program, "node-map.json"));
const { symbols, commands } = json(path.join(program, "ports.json"));
const st = read(path.join(program, "program.st"));
const lines = st.split(/\r?\n/);
const repetitions = g.root.times[0];
assert.equal(map.pou, "ACMain");
assert.ok(st.includes("PROGRAM " + map.pou));
assert.ok(st.includes("scene.bundle.json  " + snapshot.bundle_sha256));
assert.deepEqual(
  g.all.map((n) => n.kind),
  ["repeat", "seq", ...Array(5).fill("invoke")],
);
assert.equal(repetitions, 4);
assert.deepEqual(
  calls.map((n) => n.id),
  [
    "load_fixture",
    "index_to_robot",
    "weld_and_retreat",
    "index_to_operator",
    "unload_fixture",
  ],
);
for (const n of g.all) {
  const entry = map.source[n.id];
  assert.equal(entry.kind, n.kind);
  assert.deepEqual(entry.source, n.raw.source);
  assert.ok(source[n.raw.source.line - 1].includes("'" + n.id + "'"));
}
assert.match(source[g.root.raw.source.line - 1], /over=task\.jobs/);

// ST has an instance per iteration. Read its actual array initializers, including
// the null element at index zero. Never equate an instance to a source line.
const states = new Map(map.states.map((s) => [s.state, s]));
const size = map.states.length;
function array(name) {
  const head = name + " : ARRAY[0.." + size + "] OF INT := [";
  const start = st.indexOf(head);
  assert.ok(start >= 0, name);
  const values = st
    .slice(start + head.length, st.indexOf("];", start))
    .split(",")
    .map(Number);
  assert.equal(values.length, size + 1);
  assert.ok(values.every(Number.isInteger));
  return values;
}
const [op, first, next, parent, actor, behavior, angle, material] = [
  "opcode",
  "firstChild",
  "nextChild",
  "ancestor",
  "actor",
  "behaviorId",
  "angleDeg",
  "materialId",
].map(array);
function check(index, node, owner, after) {
  const entry = states.get(index);
  assert.equal(entry.source, node.id);
  assert.equal(op[index], { seq: 1, repeat: 2, invoke: 4 }[node.kind]);
  assert.equal(parent[index], owner);
  assert.equal(next[index], after);
  assert.equal(first[index], entry.children[0] ?? 0);
  return entry;
}
const groups = check(1, g.root, 0, 0).children;
assert.equal(groups.length, repetitions);
assert.equal(size, 1 + repetitions * (1 + calls.length));
for (const [j, k] of groups.entries()) {
  const branch = check(k, seq, 1, groups[j + 1] ?? 0).children;
  assert.equal(branch.length, calls.length);
  for (const [i, pos] of branch.entries()) {
    const n = calls[i],
      raw = n.raw;
    const state = check(pos, n, k, branch[i + 1] ?? 0);
    const command = commands[state.command];
    const part = "M" + String(j + 1).padStart(2, "0");
    assert.equal(symbols[material[pos]], part);
    assert.equal(symbols[actor[pos]], raw.device.name);
    assert.equal(symbols[behavior[pos]], raw.behavior);
    assert.equal(command.device + "." + command.behavior, n.label);
    assert.equal(angle[pos], raw.arguments.angleTag?.args[0].value ?? -1);
    assert.equal(angle[pos], command.arguments.angleTag?.value ?? -1);
    if (angle[pos] >= 0) assert.equal(command.arguments.angleTag.unit, "°");
    else assert.equal(command.payload.fields.material, part);
  }
}
const rowIds = states.get(groups[0]).children;
assert.deepEqual(rowIds, [3, 4, 5, 6, 7]);
assert.deepEqual(
  rowIds.map((i) => angle[i]),
  [-1, 180, -1, 0, -1],
);
const plcCode = [
  "ELSIF finished[childNode] THEN",
  "  IF opcode[pos] = 2 THEN",
  "    deferred[pos] := TRUE;",
  "  ELSE",
  "    cursorNode[pos] :=",
  "      nextChild[childNode];",
  "    spawnA := cursorNode[pos];",
  "    IF spawnA = 0 THEN",
  "      finished[pos] := TRUE;",
  "    END_IF;",
  "  END_IF;",
];
// Only indentation and wrapping differ from the checked-in ST excerpt.
const strip = (s) => s.replace(/\s/g, "");
assert.equal(
  strip(plcCode.join("\n")),
  strip(lines.slice(657, 663).join("\n")),
);

const ink = "#111111",
  gray = "#535353",
  hair = "#b7b7b7",
  yellow = "#ffcc00";
const mono = "Consolas, 'Liberation Mono', 'DejaVu Sans Mono', monospace";
const ui = "'Microsoft YaHei', 'Noto Sans CJK SC', SimHei, sans-serif";
const W = 1880,
  H = 958;
const svg = [
  '<svg xmlns="http://www.w3.org/2000/svg" width="' +
    W +
    '" height="' +
    H +
    '" viewBox="0 0 ' +
    W +
    " " +
    H +
    '" role="img" aria-labelledby="title desc">',
  '<title id="title">S08 工艺领域语言经工艺控制树映射至 OpenPLC 结构化文本</title>',
  '<desc id="desc">左侧为工艺源程序，中间为工作台直接执行的控制树，右侧为 OpenPLC 的节点数组及推进语句。首件的两个分度节点分别位于索引 4 和 6，目标角为 180° 和 0°。</desc>',
  '<defs><marker id="tip" markerUnits="userSpaceOnUse" viewBox="0 0 16 14" refX="15" refY="7" markerWidth="16" markerHeight="14" orient="auto"><path d="M0 0L16 7L0 14L3 7Z" fill="' +
    ink +
    '"/></marker></defs>',
];
function box(x, y, w, h, fill, stroke = "none", sw = 0) {
  svg.push(
    '<rect x="' +
      x +
      '" y="' +
      y +
      '" width="' +
      w +
      '" height="' +
      h +
      '" fill="' +
      fill +
      '" stroke="' +
      stroke +
      '" stroke-width="' +
      sw +
      '"/>',
  );
}
function line(x, y, X, Y, stroke = ink, w = 2, arrow = false) {
  svg.push(
    '<path d="M' +
      x +
      " " +
      y +
      " L" +
      X +
      " " +
      Y +
      '" stroke="' +
      stroke +
      '" stroke-width="' +
      w +
      '" fill="none"' +
      (arrow ? ' marker-end="url(#tip)"' : "") +
      "/>",
  );
}
function text(
  x,
  y,
  s,
  size = 26,
  font = ui,
  anchor = "start",
  bold = false,
  fill = ink,
) {
  const fit =
    font === mono && /^[\x20-\x7e°]*$/.test(String(s))
      ? ' textLength="' +
        (String(s).length * size * 0.55).toFixed(2) +
        '" lengthAdjust="spacingAndGlyphs"'
      : "";
  svg.push(
    '<text x="' +
      x +
      '" y="' +
      y +
      '" text-anchor="' +
      anchor +
      '" dominant-baseline="central" font-family="' +
      font +
      '" font-size="' +
      size +
      '" font-weight="' +
      (bold ? 700 : 400) +
      '" fill="' +
      fill +
      '"' +
      fit +
      ">" +
      xml(s) +
      "</text>",
  );
}
function heading(x, right, no, label, aside) {
  text(x, 42, no, 34, mono, "start", true);
  line(x + 54, 24, x + 54, 61);
  text(x + 73, 42, label, 35, ui, "start", true);
  text(
    right - 3,
    43,
    aside,
    24,
    aside.endsWith(".py") || aside.endsWith(".st") ? mono : ui,
    "end",
    false,
    gray,
  );
  line(x, 82, right, 82, ink, 3);
}
box(0, 0, W, H, "white");
heading(26, 634, "01", "工艺领域语言", "S08 · process.py");
heading(701, 1140, "02", "工艺控制树", "中间表示");
heading(1207, 1852, "03", "OpenPLC 结构化文本", "program.st");
for (const x of [667, 1173]) {
  line(x - 21, 42, x + 22, 42, ink, 3, true);
  line(x, 104, x, H - 21, hair, 1.5);
}

// Source line numbers refer to the start of each DSL call.
line(72, 105, 72, 927, hair, 1.5);
function rowNumber(y, node) {
  text(57, y, node.raw.source.line, 24, mono, "end", false, gray);
}
const py = (x, y, s) => text(x, y, s, 26, mono);
rowNumber(125, g.root);
py(91, 125, "with repeat('" + g.root.id + "',");
py(166, 161, "over=task.jobs, …):");
rowNumber(197, seq);
py(121, 197, "with seq('" + seq.id + "'):");
text(920, 129, "工作台直接执行", 27, ui, "middle", true);
text(920, 174, "ac-coordination-ir/0.4", 25, mono, "middle", false, gray);
const cx = 895,
  bw = 372,
  bh = 100;
const ys = calls.map((_, i) => 286 + 148 * i);
const hints = ["上料", "转至加工位", "焊接并退位", "返回装卸位", "卸料"];
for (const [i, n] of calls.entries()) {
  const pos = rowIds[i],
    y = ys[i],
    deg = angle[pos],
    device = n.raw.device.name;
  const turn = deg >= 0;
  svg.push(
    '<g data-step="' +
      n.id +
      '" data-source="' +
      n.raw.source.line +
      '" data-pos="' +
      pos +
      '">',
  );
  rowNumber(y - 34, n);
  py(151, y - 34, "invoke('" + n.id + "',");
  py(183, y, device + ", '" + n.raw.behavior + "',");
  if (turn) {
    const prefix = "angleTag=quantity(";
    const numX = 183 + prefix.length * 26 * 0.55;
    box(numX - 2, y + 17, String(deg).length * 26 * 0.55 + 5, 34, yellow);
    py(183, y + 34, prefix + deg + ", '°'))");
  } else {
    py(183, y + 34, "payload=…)");
  }
  if (i) line(cx, ys[i - 1] + bh / 2, cx, y - bh / 2 - 2, ink, 3, true);
  box(cx - bw / 2, y - bh / 2, bw, bh, yellow, ink, 2.5);
  text(cx, y - 17, n.label, 27, mono, "middle", true);
  text(cx, y + 20, hints[i] + (turn ? "  " + deg + "°" : ""), 24, ui, "middle");
  svg.push("</g>");
}
const edge = cx + bw / 2,
  y0 = ys[0],
  y4 = ys[4],
  mid = ys[2];
svg.push(
  '<path d="M' +
    edge +
    " " +
    y0 +
    " C1151 " +
    (y0 + 124) +
    " 1151 " +
    (y4 - 124) +
    " " +
    (edge + 2) +
    " " +
    y4 +
    '" fill="none" stroke="' +
    ink +
    '" stroke-width="2.7" marker-end="url(#tip)"/>',
);
box(1104, mid - 23, 61, 46, "white");
text(1134, mid, "×" + repetitions, 31, mono, "middle", true);

// Show exactly the five invocation entries for M01. -1 is the ST sentinel.
const x1 = 1207,
  x2 = 1852;
text(x1, 125, "首件 M01 的节点数组", 28, ui, "start", true);
text(x2, 125, map.pou, 25, mono, "end", false, gray);
line(x1, 163, x2, 163, ink, 2.5);
const cols = [
  [1249, "索引", "pos"],
  [1356, "设备", "actor"],
  [1496, "行为", "behaviorId"],
  [1652, "目标角", "angleDeg"],
  [1790, "后继", "nextChild"],
];
for (const [x, label, key] of cols) {
  text(x, 198, label, 24, ui, "middle", true);
  text(x, 234, key, 23, mono, "middle");
}
line(x1, 262, x2, 262, ink, 1.7);
for (const [i, pos] of rowIds.entries()) {
  const y = 293 + 43 * i;
  const row = [pos, actor[pos], behavior[pos], angle[pos], next[pos]];
  svg.push('<g data-index="' + pos + '">');
  if (angle[pos] >= 0) box(cols[3][0] - 37, y - 17, 74, 34, yellow);
  row.forEach((v, k) =>
    text(cols[k][0], y, v, 27, mono, "middle", k === 3 && v >= 0),
  );
  svg.push("</g>");
}
line(x1, 495, x2, 495, ink, 2.5);
text(x1, 542, "子节点完成后的推进逻辑", 28, ui, "start", true);
text(x2, 542, "658–663 行", 23, ui, "end", false, gray);
line(x1, 576, x1, 926, hair, 2);
for (const [i, s] of plcCode.entries()) {
  const trimmed = s.trimStart();
  text(
    x1 + 23 + 15 * (s.length - trimmed.length),
    593 + 31 * i,
    trimmed,
    26,
    mono,
    "start",
    i === 4 || i === 5,
  );
}
svg.push("</svg>");
const result = svg.join("\n") + "\n";
if (process.argv.includes("--check")) {
  assert.equal(read(file), result, "请重新生成 S08 跨平台映射图。");
} else {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, result);
}
console.log(
  file,
  "· 7 个静态节点，" +
    size +
    " 个实例，" +
    repetitions * calls.length +
    " 个动作",
);
