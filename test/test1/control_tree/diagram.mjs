// Vertical process-tree projection. A block has one entry and one exit.
// seq stacks, par spreads children across lanes, repeat reserves a side arc.
// All coordinates are local to a branch centre until the placement pass.
const H = 94,
  GAP = 35,
  FORK = 25,
  LANE = 49,
  PAD = 23;
const MONO = "Consolas, 'Liberation Mono', 'DejaVu Sans Mono', monospace";
const UI = "'Microsoft YaHei', 'Noto Sans CJK SC', sans-serif";
export const xml = (value) =>
  String(value).replace(
    /[<>&"']/g,
    (c) =>
      ({
        "<": "&lt;",
        ">": "&gt;",
        "&": "&amp;",
        '"': "&quot;",
        "'": "&apos;",
      })[c],
  );
const textWidth = (s, font) =>
  Math.ceil([...s].reduce((x, c) => x + (c.codePointAt(0) > 255 ? 1.05 : 0.625), 0) * font);

// Labels differ for an actual zero and an expression we cannot resolve.
function multiplier(n) {
  if (n.times?.length) return "×" + n.times.join("/");
  return "×(" + n.sub + ")";
}
function measure(n, cell) {
  const b = {
    n,
    children: n.children.map((c) => measure(c, cell)),
    x: 0,
    row: 0,
    rows: 1,
    left: cell / 2,
    right: cell / 2,
    head: 0,
    tail: 0,
    startLoops: 0,
    endLoops: 0,
  };
  const cs = b.children;
  if (n.kind === "seq") {
    b.rows = 0;
    for (const c of cs) {
      c.row = b.rows;
      b.rows += c.rows;
      b.left = Math.max(b.left, c.left);
      b.right = Math.max(b.right, c.right);
    }
    b.head = cs[0].head;
    b.tail = cs.at(-1).tail;
    b.startLoops = cs[0].startLoops;
    b.endLoops = cs.at(-1).endLoops;
  } else if (n.kind === "par" || n.kind === "branch") {
    let x = 0;
    for (const c of cs) {
      // Conditional labels, when present, sit over the branch, never in a box.
      const label = n.kind === "branch" ? textWidth(c.n.edge, 15) / 2 + 6 : 0;
      c.x = x + Math.max(label, c.left);
      x = c.x + Math.max(label, c.right) + LANE;
      b.rows = Math.max(b.rows, c.rows);
    }
    const center = (cs[0].x + cs.at(-1).x) / 2;
    for (const c of cs) c.x -= center;
    b.left = center;
    b.right = x - LANE - center;
    b.head = Math.max(...cs.map((c) => c.head)) + FORK + (n.kind === "branch" ? 30 : 0);
    b.tail = Math.max(...cs.filter((c) => c.rows === b.rows).map((c) => c.tail)) + FORK;
  } else if (n.kind === "repeat") {
    const c = cs[0];
    b.left = c.left;
    b.rows = c.rows;
    b.head = c.head;
    b.tail = c.tail;
    b.startLoops = c.startLoops + 1;
    b.endLoops = c.endLoops + 1;
    b.label = multiplier(n);
    b.bow = Math.min(82, 40 + 8 * c.rows);
    b.right = c.right + b.bow + textWidth(b.label, 22) + 19;
  } else if (n.kind === "with-control") {
    const c = cs[0];
    c.row = 1;
    b.left = c.left;
    b.right = c.right;
    b.rows = 1 + c.rows;
    b.tail = c.tail;
    b.endLoops = c.endLoops;
  }
  return b;
}

function loopPath(block, start, end) {
  // Allocate independent attachment points when scopes share a first/last action.
  const c = block.children[0],
    base = block.x + c.right;
  const shift = (k) => (k ? 32 * (1 - Math.pow(0.55, k)) : 0);
  const single = c.rows === 1 && start.y === end.y;
  const a = {
    x: start.x,
    y: start.y - (single ? 20 : 0) - shift(c.startLoops) * (single ? 0.48 : 1),
  };
  const z = {
    x: end.x + 1,
    y: end.y + (single ? 20 : 0) + shift(c.endLoops) * (single ? 0.48 : 1),
  };
  const mid = (a.y + z.y) / 2,
    peak = base + block.bow;
  const span = z.y - a.y;
  const round = (v) => Math.round(v * 100) / 100;
  // Reach the outer edge above the next row when a loop surrounds a wider fork.
  const bend = Math.min(25, span * 0.17);
  const tangent = Math.min(span * 0.27, Math.max(18, span / 4));
  const d = ["M", a.x, a.y];
  function half(pt, dir, fork, inner) {
    const direct = pt.x >= base - 1 || (!fork && base - pt.x < span * 0.49);
    const limit = Math.min(span * 0.14, inner ? 10 : fork ? FORK * 0.5 : H * 0.55);
    const shoulder = base + block.bow * 0.42;
    // Route broad scopes past the outermost lane before entering its rows.
    const pts = direct
      ? [
          [pt.x, pt.y],
          [base + block.bow * 0.58, pt.y + dir * bend],
          [peak, mid - dir * tangent],
          [peak, mid],
        ]
      : [
          [pt.x, pt.y],
          [pt.x + (base - pt.x) * 0.45, pt.y],
          [base + block.bow * 0.13, pt.y],
          [shoulder, pt.y + dir * limit],
          [peak, pt.y + dir * limit * 3],
          [peak, mid - dir * tangent],
          [peak, mid],
        ];
    if (dir < 0) pts.reverse();
    for (let i = 1; i < pts.length; i += 3) d.push("C", ...pts[i], ...pts[i + 1], ...pts[i + 2]);
  }
  half(a, 1, c.head, c.startLoops);
  half(z, -1, c.tail, c.endLoops);
  return {
    d: d.map((x) => (typeof x === "number" ? round(x) : x)).join(" "),
    x: peak + 9,
    y: mid,
    text: block.label,
    node: block.n,
    start: a,
    end: z,
  };
}

export function layout(root) {
  // Identical rectangle dimensions in a drawing, including repeated behaviour calls.
  let max = 0;
  function scan(n) {
    max = Math.max(max, textWidth(n.label, 18));
    n.children.forEach(scan);
  }
  scan(root);
  const cell = Math.max(260, Math.ceil((max + 34) / 2) * 2);
  const block = measure(root, cell);
  const rows = Array.from({ length: block.rows }, () => ({ up: 0, down: 0 }));
  const nodes = [],
    blocks = new Map(),
    edges = [],
    arcs = [],
    labels = [];
  function reserve(b, x, i) {
    b.x = x;
    b.row = i;
    rows[i].up = Math.max(rows[i].up, b.head);
    const last = rows[i + b.rows - 1];
    last.down = Math.max(last.down, b.tail);
    for (const c of b.children) reserve(c, x + c.x, i + c.row);
  }
  reserve(block, PAD + block.left, 0);
  let y = PAD + (block.head ? FORK : 0);
  for (const row of rows) {
    row.top = y;
    row.y = y + row.up;
    row.bottom = row.y + H + row.down;
    y = row.bottom + GAP;
  }
  const line = (x, y, x2, y2, arrow = false, node = null) => {
    if (x === x2 && y === y2) return;
    edges.push({ x, y, x2, y2, arrow, node });
  };
  function place(b) {
    const { n, x, row, children: cs } = b;
    const top = rows[row].y,
      bottom = rows[row + b.rows - 1].y + H;
    blocks.set(n.id, b);
    for (const c of cs) place(c);
    if (n.kind === "seq") {
      for (let i = 1; i < cs.length; i++) {
        line(x, cs[i - 1].exit, x, cs[i].entry, cs[i].head === 0, n);
      }
      b.first = cs[0].first;
      b.last = cs.at(-1).last;
    } else if (n.kind === "repeat") {
      b.first = cs[0].first;
      b.last = cs[0].last;
      arcs.push(loopPath(b, b.first, b.last));
    } else if (n.kind === "par" || n.kind === "branch") {
      const start = top - b.head,
        finish = bottom + b.tail;
      line(cs[0].x, start, cs.at(-1).x, start, false, n);
      line(cs[0].x, finish, cs.at(-1).x, finish, false, n);
      for (const c of cs) {
        if (n.kind === "branch") {
          labels.push({ x: c.x, y: start + 21, text: c.n.edge });
          line(c.x, start + 28, c.x, c.entry, false, n);
        } else line(c.x, start, c.x, c.entry, false, n);
        line(c.x, c.exit, c.x, finish, false, n);
      }
      b.first = { x: cs.at(-1).x, y: start };
      b.last = { x: cs.at(-1).x, y: finish };
    } else {
      nodes.push({ n, x, y: top, w: cell, h: H, row });
      b.first = { x: x + cell / 2, y: top + H / 2 };
      b.last = b.first;
      if (cs.length) {
        line(x, top + H, x, cs[0].entry, cs[0].head === 0, n);
        b.last = cs[0].last;
      }
    }
    b.entry = top - b.head;
    b.exit = bottom + b.tail;
  }
  place(block);
  if (block.head) line(block.x, PAD, block.x, block.entry, false, root);
  const width = Math.ceil(block.left + block.right + 2 * PAD);
  return { width, height: rows.at(-1).bottom + PAD, rows, nodes, edges, arcs, blocks, labels };
}

const number = (x) => Number(x.toFixed(2));
function stroke(d, arrow = false, meta = "") {
  return (
    "<path " +
    meta +
    ' d="' +
    d +
    '" stroke="#000" stroke-width="1.9" fill="none"' +
    (arrow ? ' marker-end="url(#tip)"' : "") +
    "/>"
  );
}
function field(s, x, y, attr = "") {
  return '<text x="' + number(x) + '" y="' + number(y) + '" ' + attr + ">" + xml(s) + "</text>";
}
function drawBox({ n, x, y, w, h }, live) {
  const action = n.kind === "invoke" || n.kind === "with-control";
  const pos = ' transform="translate(' + number(x) + " " + number(y) + ')"';
  const data =
    ' data-node="' + n.index + '" data-kind="' + n.kind + '" data-id="' + xml(n.id) + '"';
  const extra = live
    ? ' tabindex="0" role="button" aria-label="' + xml(n.label + " " + n.id) + '"'
    : "";
  const hint = xml(n.label + " · " + n.id + " · process.py L" + n.raw.source.line);
  const rect = action
    ? '<rect x="' +
      -w / 2 +
      '" y="0" width="' +
      w +
      '" height="' +
      H +
      '" class="outline" stroke="#000" fill="#FFCC00" stroke-width="2"/>'
    : "";
  return (
    '<g class="node"' +
    pos +
    data +
    extra +
    "><title>" +
    hint +
    "</title>" +
    rect +
    field(
      action ? n.label : n.label + " " + n.sub,
      0,
      H / 2 + 6,
      'text-anchor="middle" font-size="18"',
    ) +
    "</g>"
  );
}

// Printing uses the very same geometry as the continuous tree. Only split in
// the space between rows. No lane reordering or artificial sequence edges.
// On a wide parallel tree the page width already sets the zoom. Fit as
// much of the original fork/join in one portrait page as that zoom allows.
function printCapacity(g) {
  const pages = Math.ceil(g.height / (1.55 * g.width));
  return Math.max(10, Math.ceil(g.rows.length / pages));
}
export function pageWindows(g, capacity = printCapacity(g)) {
  if (!Number.isInteger(capacity) || capacity < 1) throw Error("Invalid rows per page");
  const length = g.rows.length;
  // Among partitions with the fewest pages, prefer similar heights and avoid
  // breaking a parallel or loop body. This also prevents a one-row final page.
  const crossings = new Int32Array(length + 1);
  for (const b of g.blocks.values()) {
    if (!["par", "repeat", "branch"].includes(b.n.kind) || b.rows < 2) continue;
    crossings[b.row + 1]++;
    crossings[b.row + b.rows]--;
  }
  for (let i = 1; i <= length; i++) crossings[i] += crossings[i - 1];
  const dp = [{ pages: 0, cost: 0 }];
  for (let end = 1; end <= length; end++) {
    let best;
    for (let start = Math.max(0, end - capacity); start < end; start++) {
      const pages = dp[start].pages + 1;
      const cost = dp[start].cost + (capacity - (end - start)) ** 2 + 6 * crossings[start];
      if (!best || pages < best.pages || (pages === best.pages && cost < best.cost))
        best = { start, pages, cost };
    }
    dp.push(best);
  }
  const result = [];
  const cut = (i) => g.rows[i].top - GAP / 2;
  for (let end = length; end > 0;) {
    const { start } = dp[end];
    result.push({
      from: start ? cut(start) : 0,
      to: end === length ? g.height : cut(end),
      start,
      end,
    });
    end = start;
  }
  return result.reverse();
}

export function diagram(
  index,
  { root = index.root, interactive = false, window = null, graph = null } = {},
) {
  const g = graph || layout(root);
  const from = window?.from ?? 0,
    to = window?.to ?? g.height;
  const head = index.scene.id + " · " + index.scene.name;
  const marker = "tip-" + index.scene.id + "-" + (interactive ? "live" : (window?.start ?? "full"));
  let svg =
    '<svg xmlns="http://www.w3.org/2000/svg" width="' +
    g.width +
    '" height="' +
    (to - from) +
    '" viewBox="0 ' +
    from +
    " " +
    g.width +
    " " +
    (to - from) +
    '" font-family="' +
    MONO +
    '" fill="#000" role="' +
    (interactive ? "group" : "img") +
    '" aria-label="' +
    xml(head) +
    '"><title>' +
    xml(head) +
    "</title>" +
    "<desc>方框为设备实例.行为，向下箭头表示顺序，横线分叉与汇合表示并行，右侧弧线标注循环次数。</desc>" +
    '<defs><marker id="tip" markerWidth="14" markerHeight="14" refX="12" refY="7" orient="auto" markerUnits="userSpaceOnUse" viewBox="0 0 14 14"><path d="M0 1L13 7L0 13L3 7Z" fill="#000"/></marker></defs>' +
    '<rect x="0" y="' +
    from +
    '" width="' +
    g.width +
    '" height="' +
    (to - from) +
    '" fill="#fff"/>';
  if (window) {
    // Clip the continuation of an arc exactly at the row gap, even if the
    // portrait paper is taller than this SVG's viewBox.
    const clip = "clip-" + marker;
    svg +=
      '<defs><clipPath id="' +
      clip +
      '"><rect width="' +
      g.width +
      '" y="' +
      from +
      '" height="' +
      (to - from) +
      '"/></clipPath></defs><g clip-path="url(#' +
      clip +
      ')">';
  }
  for (const e of g.edges) {
    if (Math.max(e.y, e.y2) < from || Math.min(e.y, e.y2) > to) continue;
    svg += stroke(
      "M" + e.x + " " + e.y + "L" + e.x2 + " " + e.y2,
      e.arrow,
      'data-owner="' + e.node.index + '"',
    );
  }
  for (const a of g.arcs) {
    if (a.start.y > to || a.end.y < from) continue;
    const y = window ? Math.max(from + 22, Math.min(to - 22, a.y)) : a.y;
    svg +=
      '<g class="arc" data-loop="' +
      a.node.index +
      '" data-id="' +
      xml(a.node.id) +
      '"' +
      (interactive
        ? ' role="button" tabindex="0" aria-label="' + xml("循环 " + a.node.id + " " + a.text) + '"'
        : "") +
      "><title>" +
      xml(a.node.id + " · " + a.node.sub + " · " + a.text) +
      "</title>" +
      stroke(a.d, true) +
      field(a.text, a.x, y + 7, 'font-family="' + UI + '" font-size="22"') +
      "</g>";
  }
  for (const l of g.labels) svg += field(l.text, l.x, l.y, 'text-anchor="middle" font-size="15"');
  for (const n of g.nodes) if (n.y >= from && n.y < to) svg += drawBox(n, interactive);
  if (window) svg += "</g>";
  // Marker IDs are local to a document, not an individual inline SVG.
  svg = svg
    .replace('id="tip"', 'id="' + marker + '"')
    .replaceAll("url(#tip)", "url(#" + marker + ")");
  return { svg: svg + "</svg>", width: g.width, height: to - from, graph: g };
}
