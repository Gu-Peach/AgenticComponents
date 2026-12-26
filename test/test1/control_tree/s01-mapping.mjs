// Paper figure 2-8(a), portrait and landscape. S01 owns the example; the existing visualizer owns the tree.
// Run from any directory: node test/test1/control_tree/s01-mapping.mjs [--check]
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { landscape } from "./s01-landscape.mjs";
import { loadScene } from "./build.mjs";
import { layout, xml } from "./diagram.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const repo = path.resolve(here, "../../.."),
  lab = path.dirname(here);
const read = (f) => fs.readFileSync(f, "utf8").replace(/^\uFEFF/, "");
const json = (f) => JSON.parse(read(f));
const pub = path.join(repo, "apps/public/scene"),
  plc = path.join(lab, "results/openplc");
const out = path.join(here, "output", "图2-8a-S01工艺程序、控制树与信号逻辑的映射.svg");
const frozen = json(path.join(lab, "dataset/scenes/manifest.json")).find((r) => r.scene === "S01");
const g = loadScene(pub, "S01", frozen),
  geom = layout(g.root);
const source = g.scene.source.split("\n");
const node = g.byId.get("C4_transport"),
  act = node.raw,
  device = act.device.name,
  behavior = act.behavior;
assert.equal(node.label, "C4.transport_to_exit");
assert.equal(act.source.line, 12);
assert.deepEqual(
  geom.arcs.map((a) => a.text),
  ["×6", "×6", "×3"],
);
assert.equal(geom.nodes.length, 12);
const pack = json(path.join(pub, "S01/.generated/scene.bundle.json"));
const d = pack.devices.find((x) => x.instance_id === device);
const contract = d.contract.transport_behaviors.find((x) => x.behavior_id === behavior);
const cm = d.contract.runtime_contract.condition_model;
const table = json(path.join(plc, "programs/S01-O/binding-map.json"));

// The NO contacts are referenced facts, NC means logical NOT of a known
// signal, and LE is the position comparison. Reject a different expression
// rather than drawing a visually plausible but obsolete ladder.
function flatten(e) {
  const key = (f) => {
    assert.equal(f.op, "ref");
    assert.ok(cm.bindings[f.binding]);
    return f.binding.split(".")[1];
  };
  switch (e.op) {
    case "all":
      return e.args.flatMap(flatten);
    case "ref":
      return [key(e)];
    case "not":
      return ["!" + key(e.arg)];
    case "compare":
      assert.equal(e.operator, "le");
      return [key(e.left) + "<=" + key(e.right)];
    default:
      throw Error("Unsupported C4 condition: " + e.op);
  }
}
function inputs(terms) {
  return terms.flatMap((t) => {
    assert.equal(t.equals, true);
    const expr = cm.expressions[t.key].expr;
    assert.deepEqual(expr, table[device + "/" + t.key].expr);
    return flatten(expr);
  });
}
const phases = [
  inputs(contract.condition_contract.preconditions),
  inputs(contract.condition_contract.sustaining_conditions),
  inputs(contract.completion_contract.checks),
];
assert.deepEqual(phases, [
  ["subject_admitted", "exit_path_valid", "path_unblocked"],
  ["matching_accepted", "!error_run", "transport_integrity"],
  [
    "matching_success",
    "target_error_m<=position_tolerance_m",
    "target_supported",
    "subject_and_drives_stationary",
  ],
]);
assert.equal(cm.bindings[behavior + ".error_run"].port, "error");
assert.equal(cm.bindings[behavior + ".error_run"].kind, "signal");
assert.equal(cm.bindings[behavior + ".position_tolerance_m"].kind, "profile");
const asm = read(path.join(repo, "apps/src/runtime/assembly/SceneRuntimeAssembler.ts"));
const eps = Number(asm.match(/positionTolerance:\s*([\d.]+)/)[1]);
assert.equal(eps, 0.025);
assert.match(asm, /settleTicks:\s*3\b/);
const first = g.scene.task.pallets[0].items.find((i) => i.category === "A");
assert.equal(first.material, "M01_01");
function trace(backend) {
  const events = read(path.join(plc, "trace_events_" + backend + ".jsonl"))
    .trim()
    .split(/\r?\n/)
    .map((x) => JSON.parse(x))
    .filter(
      (r) =>
        r.case_id === "S01-O" &&
        r.rep === 1 &&
        r.subject_id === first.material &&
        r.device === device,
    );
  function at(kind, evt) {
    const result = events.find((r) => r.behavior === kind && r.event === evt);
    assert.ok(result, kind + " " + evt);
    return result;
  }
  const sent = at(behavior, "submit");
  assert.ok(sent.activation.includes("/" + node.id + "/"));
  const other = at("release_material", "submit");
  for (const evt of ["accept", "complete"]) assert.equal(at(behavior, evt).request, sent.request);
  return [
    sent.args.subject_id,
    sent.request,
    sent.tick,
    at(behavior, "accept").tick,
    at(behavior, "complete").tick,
    other.request,
    other.tick,
    at("release_material", "complete").tick,
  ];
}
const example = trace("N");
assert.deepEqual(example, trace("P"));
assert.deepEqual(example, [1, "6", 2824, 2825, 3185, "8", 3186, 3189]);
const [subject, request] = example;
const commands = [
  ["execute", "1"],
  ["request_id", request],
  ["runTag", "1"],
  ["speedTag", d.parameters.speed_mps.toFixed(2) + " m/s"],
];
const responses = ["accepted", "result_id", "done", "error"];
for (const [key] of commands) {
  assert.ok(contract.input_signals.includes(key));
  assert.equal(d.signal_bindings[key].direction, "input");
}
for (const key of responses) {
  assert.ok(contract.output_signals.includes(key));
  assert.equal(d.signal_bindings[key].direction, "output");
}

// All geometry and Chinese/Latin lettering stay editable in the SVG.
const W = 1860,
  H = 2480;
const INK = "#111111",
  MUTE = "#484848",
  YELLOW = "#FFCC00",
  WHITE = "#FFFFFF";
const mono = "Consolas, 'Liberation Mono', monospace";
const serif = "'Times New Roman', 'Liberation Serif', serif";
const A = [],
  put = (s) => A.push(s),
  fmt = (n) => Math.round(n * 100) / 100;
const start = (id) => put('<g id="' + id + '">'),
  end = () => put("</g>");
function line(x1, y1, x2, y2, width = 3, color = INK, extra = "") {
  put(
    '<path d="M' +
      fmt(x1) +
      " " +
      fmt(y1) +
      "L" +
      fmt(x2) +
      " " +
      fmt(y2) +
      '" fill="none" stroke="' +
      color +
      '" stroke-width="' +
      width +
      '" ' +
      extra +
      "/>",
  );
}
function rect(x, y, w, h, fill, stroke = "none", sw = 0) {
  put(
    '<rect x="' +
      fmt(x) +
      '" y="' +
      fmt(y) +
      '" width="' +
      fmt(w) +
      '" height="' +
      fmt(h) +
      '" fill="' +
      fill +
      '" stroke="' +
      stroke +
      '" stroke-width="' +
      sw +
      '"/>',
  );
}
function txt(x, y, s, size = 34, anchor = "start", weight = 400, color = INK, font = "") {
  put(
    '<text x="' +
      fmt(x) +
      '" y="' +
      fmt(y + size * 0.34) +
      '" text-anchor="' +
      anchor +
      '" font-size="' +
      size +
      '" font-weight="' +
      weight +
      '" fill="' +
      color +
      '"' +
      (font ? ' font-family="' + font + '"' : "") +
      ">" +
      xml(s) +
      "</text>",
  );
}
const center = (x, y, s, size = 34, w = 400, c = INK, f = "") =>
  txt(x, y, s, size, "middle", w, c, f);
function title(i, y, s, detail) {
  txt(24, y, i, 41, "start", 700, INK, mono);
  line(96, y - 21, 96, y + 21, 3);
  txt(126, y, s, 44, "start", 700);
  txt(W - 24, y, detail, 31, "end", 400, MUTE);
  line(24, y + 40, W - 24, y + 40, 3.6);
}
const tip = 'marker-end="url(#arrow)"';
put(
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-36 0 ' +
    (W + 36) +
    " " +
    H +
    '" width="' +
    (W + 36) +
    '" height="' +
    H +
    '" font-family="Microsoft YaHei, Noto Sans CJK SC, SimHei, sans-serif" role="img" aria-labelledby="title desc">',
);
put('<title id="title">S01 工艺领域语言、工艺控制树与信号逻辑的映射</title>');
put(
  '<desc id="desc">从第 12 行的行为调用定位到并行分拣支路中的 C4.transport_to_exit。下方以梯形图形式表示设备端口、请求记录及物理观测构成的前置、持续及完成条件。</desc>',
);
put(
  '<defs><marker id="arrow" markerWidth="21" markerHeight="19" markerUnits="userSpaceOnUse" refX="18" refY="9.5" orient="auto" viewBox="0 0 21 19"><path d="M0 1L20 9.5L0 18L4.5 9.5Z" fill="#111"/></marker></defs>',
);
rect(-36, 0, W + 36, H, WHITE);
start("source");
title("01", 43, "工艺领域语言", "S01 双臂分拣　 /　 process.py 节选");
const examples = [
  [4, 0, "with repeat('pallet_cycles', over=task.pallets, …):", "每批 3 盘"],
  [5, 1, "with seq('pallet_cycle'):"],
  [6, 2, "invoke('mainline_to_work', C2, 'transport_to_position', …)", "满盘进站"],
  [7, 2, "with par('sort_pallet', join='all'):", "双臂并行，全部汇合"],
  [8, 3, "with repeat('gray_items', …):", "A 类 · 每盘 6 件"],
  [9, 4, "with seq('gray_item'):"],
  [10, 5, "invoke('R1_pick_place', R1, 'pick_and_place', …)", "抓放至 C4 入口"],
  [11, 5, "invoke('R1_retreat', R1, 'move_to_pose', …)", "机械臂退位"],
  [12, 5, "invoke('C4_transport', C4, 'transport_to_exit',", "输送至出口"],
  ["", 8, "subject_id=subject_id(gray.material))"],
  [13, 5, "invoke('C4_release', C4, 'release_material', …)", "确认交接"],
  [14, 5, "invoke('C4_stop', C4, 'stop_conveying')", "停止输送"],
  ["15–21", 3, "with repeat('brown_items', …): …", "B 类 · 每盘 6 件"],
  [22, 2, "invoke('mainline_to_exit', C2, 'transport_to_position', …)", "空盘出线"],
];
for (const [i, [no, depth, code, note]] of examples.entries()) {
  const y = 122 + i * 40;
  if (typeof no === "number") assert.ok(source[no - 1].trim().startsWith(code.split("…")[0]));
  if (no === "15–21") assert.ok(source[14].trim().startsWith(code.split("…")[0]));
  if (no === "") assert.ok(source[11].trim().endsWith(code.trim()));
  if (no === 12) {
    rect(78, y - 18, 57, 36, YELLOW);
    put(
      '<path d="M75 ' +
        y +
        ' H -7 V 1166 H 88" stroke="#111" stroke-dasharray="12 9" fill="none" stroke-width="3" ' +
        tip +
        "/>",
    );
  }
  txt(126, y, no, 28, "end", no === 12 ? 700 : 400, no === 12 ? INK : MUTE, mono);
  txt(171 + depth * 43, y, code, 31, "start", no === 12 ? 700 : 400, INK, mono);
  if (note) txt(1452, y, note, 30, "start", no === 12 ? 700 : 400, MUTE);
}
line(150, 99, 150, 660, 1.8, "#B0B0B0");
line(1419, 99, 1419, 660, 1.8, "#B0B0B0");
end();
// Map the compiled topology to a denser paper layout without scaling the text.
put('<g transform="translate(0 85)">');
start("tree");
title("02", 636, "工艺控制树", "框左数字为源码行号　 /　 ×n 表示循环 n 次");
const sx = 1.54,
  sy = 0.804,
  ox = 133,
  oy = 693;
const X = (x) => fmt(ox + x * sx),
  Y = (y) => fmt(oy + y * sy);
for (const e of geom.edges) line(X(e.x), Y(e.y), X(e.x2), Y(e.y2), 3, INK, e.arrow ? tip : "");
for (const arc of geom.arcs) {
  let i = 0;
  const curve = arc.d
    .split(" ")
    .map((v) => (isNaN(Number(v)) ? v : (i++ % 2 === 0 ? X : Y)(Number(v))))
    .join(" ");
  put('<path d="' + curve + '" fill="none" stroke="#111" stroke-width="3" ' + tip + "/>");
  txt(X(arc.x), Y(arc.y), arc.text, 35, "start", 600);
}
center(X(175), Y(152) - 34, "A 类", 31, 500);
center(X(655), Y(152) - 34, "B 类", 31, 500);
for (const r of geom.nodes) {
  const x = X(r.x),
    y = Y(r.y + r.h / 2),
    w = r.w * sx,
    h = r.h * sy,
    focus = r.n === node;
  const ln = r.n.raw.source.line;
  put(
    '<g id="step-' +
      r.n.id +
      '" data-source-line="' +
      ln +
      '"><title>' +
      xml(r.n.id + " · 第 " + ln + " 行") +
      "</title>",
  );
  rect(x - w / 2, y - h / 2, w, h, YELLOW, INK, focus ? 6 : 3);
  center(x, y, r.n.label, 30, focus ? 700 : 500, INK, mono);
  if (focus) rect(x - w / 2 - 58, y - 18, 54, 36, YELLOW);
  txt(x - w / 2 - 16, y, ln, 28, "end", focus ? 700 : 400, focus ? INK : MUTE, mono);
  end();
}
// One leader, deliberately outside the sequence rails and the repeat scope.
const selected = geom.nodes.find((n) => n.n === node);
const yC = Y(selected.y + selected.h / 2);
put(
  '<path d="M 136 ' +
    (yC + 21) +
    " V " +
    (yC + 40) +
    ' H 54 V 1477" stroke="#111" stroke-dasharray="11 8" fill="none" stroke-width="3" ' +
    tip +
    "/>",
);
end();
start("device-binding");
title(
  "03",
  1517,
  "行为契约与信号逻辑",
  node.label + "　 /　" + first.material + "　 /　subject_id = " + subject,
);
const portRoles = ["触发执行", "请求标识", "允许运行", "目标带速"];
const feedback = [
  ["accepted", "接单状态"],
  ["result_id", "结果所属请求"],
  ["done", "动作完成"],
  ["error", "故障状态"],
];
rect(683, 1584, 494, 185, WHITE, INK, 3);
center(930, 1630, "输送带 C4", 38, 700);
line(710, 1670, 1150, 1670, 1.7, "#777");
center(930, 1718, behavior, 34, 600, INK, mono);
commands.forEach(([key, val], i) => {
  const y = 1610 + 44 * i;
  txt(39, y, portRoles[i], 29, "start", 400, MUTE);
  txt(556, y, key + " = " + val, 31, "end", 500, INK, mono);
  line(572, y, 681, y, 2.5, INK, tip);
  line(1178, y, 1289, y, 2.5, INK, tip);
  txt(1304, y, feedback[i][0], 31, "start", 500, INK, mono);
  txt(1820, y, feedback[i][1], 28, "end", 400, MUTE);
});
end();
start("logic");
const contactNames = {
  subject_admitted: ["物料已接纳", "A", "in"],
  exit_path_valid: ["出口路径有效", "V", "path"],
  path_unblocked: ["路径无阻塞", "U", "path"],
  matching_accepted: ["本请求已接单", "R", "acc"],
  "!error_run": ["设备故障", "E", "run"],
  transport_integrity: ["输送状态有效", "I", "tr"],
  matching_success: ["本请求成功", "R", "ok"],
  target_supported: ["出口支承有效", "S", "out"],
  subject_and_drives_stationary: ["物料与驱动停稳", "Z", "stop"],
};
function variable(x, y, name, sub) {
  put(
    '<text x="' +
      x +
      '" y="' +
      (y + 11) +
      '" text-anchor="middle" font-family="' +
      serif +
      '" font-size="39" font-style="italic">' +
      name +
      '<tspan font-size="28" dy="9" font-style="normal">' +
      sub +
      "</tspan></text>",
  );
}
const rail = 40;
line(rail, 1800, rail, 2372, 5);
line(W - rail, 1800, W - rail, 2372, 5);
phases.forEach((terms, i) => {
  const y = 1895 + i * 185;
  const xs = i === 2 ? [208, 598, 1000, 1338] : [267, 773, 1261];
  const coil = 1668;
  let left = rail;
  start(["before", "during", "finished"][i]);
  for (const [col, key] of terms.entries()) {
    const x = xs[col];
    if (key.includes("<=")) {
      line(left, y, x - 150, y);
      rect(x - 150, y - 32, 300, 64, WHITE, INK, 3);
      center(x, y - 62, "出口位置误差", 31, 500);
      center(x, y, "≤ " + eps.toFixed(3) + " m", 34, 500, INK, mono);
      variable(x, y + 57, "e", "pos");
      left = x + 150;
    } else {
      const [caption, symbol, sub] = contactNames[key];
      put("<title>" + xml(key) + "</title>");
      line(left, y, x - 14, y);
      line(x - 14, y - 24, x - 14, y + 24, 3.8);
      line(x + 14, y - 24, x + 14, y + 24, 3.8);
      if (key.startsWith("!")) line(x - 27, y + 26, x + 27, y - 26, 3.5);
      center(x, y - 54, caption, 32, 500);
      if (key === "!error_run") center(x, y + 52, "C4/error", 31, 500, INK, mono);
      else variable(x, y + 49, symbol, sub);
      left = x + 14;
    }
  }
  line(left, y, coil - 32, y);
  put(
    '<path d="M' +
      (coil - 12) +
      " " +
      (y - 29) +
      "q-37 29 0 58 M" +
      (coil + 12) +
      " " +
      (y - 29) +
      'q37 29 0 58" fill="none" stroke="#111" stroke-width="3.7"/>',
  );
  line(coil + 32, y, W - rail, y);
  center(coil, y - 55, ["前置条件", "持续条件", "完成条件"][i], 34, 700);
  put(
    '<text x="' +
      coil +
      '" y="' +
      (y + 61) +
      '" text-anchor="middle" font-family="' +
      serif +
      '" font-size="38">Φ<tspan font-style="italic" font-size="28" dy="8">' +
      ["P", "H", "F"][i] +
      '<tspan font-size="21" dy="6">b</tspan></tspan></text>',
  );
  end();
});
end();
end();
put("</svg>");
const portrait = A.join("\n") + "\n";
A.length = 0;
landscape({
  put,
  line,
  rect,
  txt,
  center,
  start,
  end,
  mono,
  serif,
  INK,
  MUTE,
  YELLOW,
  WHITE,
  tip,
  geom,
  node,
  subject,
  first,
  commands,
  responses,
  contactNames,
  phases,
  eps,
  source,
  overview: read(path.join(lab, "results/figures/图2-14b-工艺场景集合.svg")),
});
const horizontal = A.join("\n") + "\n";
for (const [file, content] of [
  [out, portrait],
  [out.replace(/\.svg$/, "-横版.svg"), horizontal],
]) {
  if (process.argv.includes("--check")) {
    assert.equal(read(file), content, "重新生成图 2-8（a）后再核对。");
  } else {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, content, "utf8");
  }
  console.log(
    file,
    geom.nodes.length +
      " 个动作，" +
      geom.arcs.length +
      " 处循环，" +
      phases.length +
      " 组契约条件",
  );
}
