// Horizontal companion to Figure 2-8(a). Shares the checked IR, signal ports,
// execution record and condition bindings with the original vertical drawing.
import { createHash } from "node:crypto";
import assert from "node:assert/strict";

export function landscape({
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
  overview,
}) {
  const width = 3100,
    height = 1580;
  const muted = "#5b5b5b",
    rule = "#b4b4b4";
  put(
    '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="' +
      width +
      '" height="' +
      height +
      '" viewBox="0 0 ' +
      width +
      " " +
      height +
      '" font-family="Microsoft YaHei, Noto Sans CJK SC, SimHei, sans-serif" role="img" aria-labelledby="title desc">',
  );
  put('<title id="title">S01 双臂分拣：从工艺程序到控制树与信号逻辑</title>');
  put(
    '<desc id="desc">左栏为 S01 场景和源程序节选，中栏为完整控制树。第 12 行的 C4.transport_to_exit 在右栏展开为命令与反馈端口及三阶段逻辑。</desc>',
  );
  put(
    '<defs><marker id="arrow" markerWidth="22" markerHeight="20" markerUnits="userSpaceOnUse" refX="19" refY="10" orient="auto" viewBox="0 0 22 20"><path d="M0 1L21 10L0 19L4.5 10Z" fill="#111"/></marker></defs>',
  );
  rect(0, 0, width, height, WHITE);
  function heading(x, right, number, title, aside) {
    txt(x, 55, number, 50, "start", 700, INK, mono);
    line(x + 84, 29, x + 84, 81, 3);
    txt(x + 114, 55, title, 49, "start", 700);
    if (aside) txt(right - 12, 55, aside, 31, "end", 500, MUTE);
    line(x, 108, right, 108, 4);
  }
  heading(28, 932, "01", "工艺领域语言", "S01 双臂分拣");
  heading(1002, 2048, "02", "工艺控制树", "3 盘 · 每盘 12 件");
  heading(2118, 3072, "03", "行为契约与信号逻辑", "输送带 C4");
  for (const x of [967, 2083]) {
    line(x - 23, 56, x + 18, 56, 4, INK, tip);
    line(x, 136, x, 1546, 2, rule);
  }

  // Reuse the unaltered 1104 × 636 S01 render from the scene overview.
  // The callouts are vector objects positioned in its original pixel space.
  const png = overview.match(
    /<g id="S01">[\s\S]*?<image[^>]*xlink:href="data:image\/png;base64,([^"]+)"/,
  )?.[1];
  assert.ok(png, "Missing S01 image in Fig. 2-14(b)");
  assert.equal(
    createHash("sha256").update(Buffer.from(png, "base64")).digest("hex"),
    "2ad8f0b02a01980355e58d0818385cd959997e0ab543bdae421c3a75d92a534f",
    "Recheck the S01 callout positions after replacing the scene overview",
  );
  start("scene-and-dsl");
  put('<g id="S01" transform="translate(28 140) scale(' + 904 / 1104 + ')">');
  put('<image width="1104" height="636" xlink:href="data:image/png;base64,' + png + '"/>');
  function callout(id, x, y, ax, ay, focus = false) {
    const w = id.length > 2 ? 121 : 90;
    line(x, y, ax, ay, 3, INK);
    put(
      '<circle cx="' + ax + '" cy="' + ay + '" r="6" fill="#111" stroke="white" stroke-width="2"/>',
    );
    rect(x - w / 2, y - 27, w, 54, focus ? YELLOW : WHITE, INK, 2.5);
    center(x, y, id, 38, 700, INK, mono);
  }
  callout("C3", 222, 75, 321, 168);
  callout("C4", 111, 224, 179, 327, true);
  callout("R1", 232, 537, 401, 457);
  callout("R2", 798, 165, 597, 208);
  callout("C2", 599, 553, 473, 376);
  callout("C1", 802, 351, 713, 468);
  callout("P01", 942, 344, 924, 482);
  end();
  txt(28, 714, "process.py", 37, "start", 700, INK, mono);
  txt(932, 714, "源程序节选", 31, "end", 400, muted);
  line(28, 752, 932, 752, 2, rule);

  // Indentation is compacted for the printed column. All line numbers refer
  // to the original file; the focal invocation is printed in full.
  const shortCall = (i) => {
    const r = geom.nodes.find((v) => v.n.raw.source.line === i).n.raw;
    return "invoke(…, " + r.device.name + ", '" + r.behavior + "'" + (i === 14 ? "" : ", …") + ")";
  };
  const code = [
    [4, 0, "with repeat('pallet_cycles', …):"],
    [5, 1, "with seq('pallet_cycle'):"],
    [6, 2, shortCall(6)],
    [7, 2, "with par('sort_pallet', join='all'):"],
    [8, 3, "with repeat('gray_items', …):"],
    [9, 4, "with seq('gray_item'):"],
    [10, 5, shortCall(10)],
    [11, 5, shortCall(11)],
    [12, 5, "invoke('C4_transport', C4,"],
    ["", 6, "'transport_to_exit',"],
    ["", 6, "subject_id=subject_id(gray.material))"],
    [13, 5, shortCall(13)],
    [14, 5, shortCall(14)],
    [15, 3, "with repeat('brown_items', …): …"],
    [22, 2, shortCall(22)],
  ];
  assert.equal(
    code
      .slice(8, 11)
      .map((r) => r[2])
      .join(" "),
    source[11].trim(),
  );
  const badge = (x, y) => {
    rect(x - 30, y - 22, 60, 44, YELLOW);
    center(x, y, "12", 32, 700, INK, mono);
  };
  line(104, 777, 104, 1541, 2, rule);
  for (let i = 0; i < code.length; i++) {
    const [no, depth, s] = code[i],
      y = 803 + 51 * i;
    if (no === 12) badge(61, y);
    else txt(85, y, no, 29, "end", 400, muted, mono);
    txt(124 + 22 * depth, y, s, 30.4, "start", i >= 8 && i <= 10 ? 700 : 400, INK, mono);
  }
  end();

  // Expand only the space between the arms; all order and fork/join links
  // and the loop spans come from the already compiled process.body.
  start("tree");
  const byStep = (id) => geom.nodes.find((r) => r.n.id === id);
  const main = byStep("mainline_to_work");
  const laneA = byStep("C4_transport"),
    laneB = byStep("C3_transport");
  const X = (x) => 1452 + (x - main.x) * 1.02,
    Y = (y) => 154 + 1.365 * y;
  const mainX = X(main.x);

  for (const e of geom.edges) line(X(e.x), Y(e.y), X(e.x2), Y(e.y2), 3.6, INK, e.arrow ? tip : "");
  for (const a of geom.arcs) {
    const outer = a.node.id === "pallet_cycles";
    const startX = outer ? mainX + 216 : X(a.start.x - laneA.w / 2) + 175;
    const hi = Y(a.start.y),
      lo = Y(a.end.y),
      mid = (hi + lo) / 2;
    const peak = outer ? 1984 : startX + 51;
    const bend = outer ? 116 : 36;
    const dist = outer ? 400 : 195;
    put(
      '<path d="M' +
        startX +
        " " +
        hi +
        "C" +
        (peak - 4) +
        " " +
        (hi + bend) +
        " " +
        peak +
        " " +
        (mid - dist) +
        " " +
        peak +
        " " +
        mid +
        " C" +
        peak +
        " " +
        (mid + dist) +
        " " +
        (peak - 4) +
        " " +
        (lo - bend) +
        " " +
        (startX + 2) +
        " " +
        lo +
        '" fill="none" stroke="#111" stroke-width="3.2" ' +
        tip +
        "/>",
    );
    txt(peak + 7, outer ? mid : mid - 91, a.text, 34, "start", 700);
  }
  center(X(laneA.x) - 48, Y(152) - 41, "A 类", 34, 600);
  center(X(laneB.x) + 48, Y(152) - 41, "B 类", 34, 600);
  txt(1008, Y(70), "满盘进站", 31, "start", 500, MUTE);
  txt(1008, Y(894), "空盘出线", 31, "start", 500, MUTE);
  for (const r of geom.nodes) {
    const active = r.n === node,
      n = r.n.raw.source.line;
    const w = r.x === main.x ? 432 : 350;
    const cx = X(r.x),
      cy = Y(r.y + r.h / 2),
      h = r.h * 1.365;
    put('<g data-source-line="' + n + '" id="step-' + r.n.id + '"><title>' + r.n.id + "</title>");
    rect(cx - w / 2, cy - h / 2, w, h, YELLOW, INK, active ? 6 : 3);
    center(cx, cy, r.n.label, 28.2, active ? 700 : 500, INK, mono);
    if (active) {
      rect(cx - w / 2 - 56, cy - 22, 48, 44, YELLOW);
      center(cx - w / 2 - 32, cy, 12, 32, 700, INK, mono);
    } else txt(cx - w / 2 - 13, cy, n, 28, "end", 400, muted, mono);
    end();
  }
  center(1526, 1516, "框旁数字为源码行号，右侧弧线标明循环范围", 31, 400, MUTE);
  end();

  start("ports");
  badge(2155, 179);
  txt(2210, 179, node.label, 43, "start", 700, INK, mono);
  txt(2122, 254, "首盘工件  " + first.material, 34, "start", 500);
  txt(3070, 254, "subject_id = " + subject, 35, "end", 400, INK, mono);
  line(2118, 305, 3072, 305, 2, rule);
  const x1 = 2530,
    x2 = 2728;
  center(2287, 360, "命令输入", 34, 700);
  center(2930, 360, "状态反馈", 34, 700);
  rect(x1, 411, x2 - x1, 283, WHITE, INK, 3);
  center((x1 + x2) / 2, 513, "输送带", 38, 600);
  center((x1 + x2) / 2, 590, "C4", 50, 700, INK, mono);
  for (let i = 0; i < commands.length; i++) {
    const [key, val] = commands[i],
      y = 443 + 72 * i;
    txt(2463, y, key + " = " + val, 30, "end", 400, INK, mono);
    line(2477, y, x1 - 1, y, 3, INK, tip);
    line(x2 + 1, y, 2793, y, 3, INK, tip);
    txt(2811, y, responses[i], 32, "start", 400, INK, mono);
  }
  end();
  start("logic");
  line(2118, 743, 3072, 743, 2, rule);
  const rail = 2130,
    stop = 3063,
    coil = 2970;
  line(rail, 792, rail, 1538, 5);
  line(stop, 792, stop, 1538, 5);
  function symbol(x, y, q, sub) {
    put(
      '<text x="' +
        x +
        '" y="' +
        (y + 11) +
        '" font-family="' +
        serif +
        '" text-anchor="middle" font-size="43" font-style="italic">' +
        q +
        '<tspan dy="10" font-size="31" font-style="normal">' +
        sub +
        "</tspan></text>",
    );
  }
  for (const [i, row] of phases.entries()) {
    const y = 910 + 253 * i;
    const xs = i < 2 ? [2250, 2498, 2758] : [2216, 2419, 2628, 2807];
    let left = rail;
    start(["preconditions", "sustaining", "completion"][i]);
    for (const [j, key] of row.entries()) {
      const x = xs[j];
      if (key.includes("<=")) {
        line(left, y, x - 91, y);
        rect(x - 91, y - 31, 182, 62, WHITE, INK, 3);
        center(x, y - 72, "位置误差", 30, 500);
        center(x, y, "≤ " + eps.toFixed(3) + " m", 31, 500, INK, serif);
        symbol(x, y + 65, "e", "pos");
        left = x + 91;
      } else {
        const [caption, mark, sub] = contactNames[key];
        const name =
          {
            matching_success: "请求成功",
            target_supported: "支承有效",
            subject_and_drives_stationary: "均已停稳",
          }[key] || caption;
        put("<title>" + key + "</title>");
        line(left, y, x - 14, y);
        line(x - 14, y - 26, x - 14, y + 26, 4);
        line(x + 14, y - 26, x + 14, y + 26, 4);
        if (key.startsWith("!")) line(x - 27, y + 28, x + 27, y - 28, 3.7);
        center(x, y - 70, name, 31, 500);
        if (key === "!error_run") center(x, y + 69, "C4/error", 32, 500, INK, mono);
        else symbol(x, y + 65, mark, sub);
        left = x + 14;
      }
    }
    line(left, y, coil - 31, y);
    put(
      '<path d="M' +
        (coil - 13) +
        " " +
        (y - 31) +
        "q-36 31 0 62 M" +
        (coil + 13) +
        " " +
        (y - 31) +
        'q36 31 0 62" fill="none" stroke="#111" stroke-width="4"/>',
    );
    line(coil + 31, y, stop, y);
    center(coil, y - 70, ["前置条件", "持续条件", "完成条件"][i], 32, 700);
    put(
      '<text x="' +
        coil +
        '" y="' +
        (y + 77) +
        '" font-family="' +
        serif +
        '" font-size="45" text-anchor="middle">Φ<tspan font-style="italic" font-size="32" dy="10">' +
        ["P", "H", "F"][i] +
        '<tspan dy="6" font-size="23">b</tspan></tspan></text>',
    );
    end();
  }
  end();
  put("</svg>");
}
