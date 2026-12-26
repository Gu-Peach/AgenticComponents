import { test } from "node:test";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { loadScene } from "./build.mjs";
import { indexScene, pathOf } from "./model.mjs";
import { diagram, layout, pageWindows } from "./diagram.mjs";

const sceneRoot = fileURLToPath(new URL("../../../apps/public/scene/", import.meta.url));
const graphs = new Map(
  Array.from({ length: 18 }, (_, i) => {
    const id = "S" + String(i + 1).padStart(2, "0");
    return [id, loadScene(sceneRoot, id)];
  }),
);
const xy = (p, a) => [p.x, p.y + a];
const inside = (x, y, r) =>
  x > r.x - r.w / 2 + 0.01 && x < r.x + r.w / 2 - 0.01 && y > r.y + 0.01 && y < r.y + r.h - 0.01;
function* cubicPoints(d) {
  const n = d
    .split(" ")
    .filter((t) => t !== "M" && t !== "C")
    .map(Number);
  assert.equal((n.length - 2) % 6, 0);
  for (let a = 0; a + 7 < n.length; a += 6) {
    for (let i = 0; i <= 300; i++) {
      const s = i / 300,
        k = 1 - s;
      const coord = (j) =>
        k ** 3 * n[j] + 3 * k * k * s * n[j + 2] + 3 * k * s * s * n[j + 4] + s ** 3 * n[j + 6];
      yield [coord(a), coord(a + 1)];
    }
  }
}

test("S01: each pallet has two parallel loops between entry and exit", () => {
  const g = graphs.get("S01"),
    pic = layout(g.root);
  const labels = Object.fromEntries(pic.arcs.map((a) => [a.node.id, a.text]));
  assert.deepEqual(labels, { pallet_cycles: "×3", gray_items: "×6", brown_items: "×6" });
  const [enter, parallel, leave] = g.byId.get("pallet_cycle").children;
  assert.equal(parallel.kind, "par");
  assert.equal(enter.label, leave.label);
  assert.notEqual(enter.id, leave.id);
  const a = pic.blocks.get("gray_items"),
    b = pic.blocks.get("brown_items");
  assert.ok(a.x + a.right < b.x - b.left);
  assert.equal(a.entry, b.entry);
  assert.equal(a.exit, b.exit);
  assert.ok(pic.blocks.get(enter.id).exit < a.entry);
  assert.ok(pic.blocks.get(leave.id).entry > b.exit);
  assert.equal(pic.nodes.length, 12);
  assert.equal(pic.rows.length, 7);
});

test("S08: 5 action rectangles, 4 iterations; targets are preserved", () => {
  const g = graphs.get("S08"),
    pic = layout(g.root);
  assert.deepEqual(
    pic.arcs.map((a) => a.text),
    ["×4"],
  );
  assert.equal(pic.nodes.length, 5);
  const turns = pic.nodes.filter((r) => r.n.label === "T1.rotate_to_station");
  assert.deepEqual(
    turns.map((r) => r.n.raw.arguments.angleTag.args[0].value),
    [180, 0],
  );
  assert.equal(new Set(pic.nodes.map((v) => v.x)).size, 1);
  assert.deepEqual(
    pic.edges.map((l) => l.arrow),
    [true, true, true, true],
  );
  for (let i = 0; i < pic.edges.length; i++) {
    const edge = pic.edges[i];
    assert.deepEqual([edge.x, edge.y], xy(pic.nodes[i], pic.nodes[i].h));
    assert.deepEqual([edge.x2, edge.y2], xy(pic.nodes[i + 1], 0));
  }
});

test("Nested loops keep their scopes. A single-action loop also has a return arc.", () => {
  const nested = layout(graphs.get("S10").root);
  const [inner, outer] = nested.arcs;
  assert.equal(inner.text, "×12");
  assert.equal(outer.text, "×1");
  assert.ok(inner.x < outer.x && inner.start.y > outer.start.y && inner.end.y < outer.end.y);
  const one = layout(graphs.get("S14").root).arcs.find((a) => a.node.id === "feed_blanks");
  assert.equal(one.text, "×6");
  assert.ok(one.start.y < one.end.y);
  assert.equal(pathOf(one.node).at(-2).kind, "par");
});

test("All 18 diagrams: containment, block placement, fork/join and non-intersection", () => {
  for (const [sid, g] of graphs) {
    const pic = layout(g.root);
    assert.equal(pic.blocks.size, g.all.length);
    assert.equal(pic.nodes.length, g.counts.invoke);
    assert.equal(pic.arcs.length, g.counts.repeat || 0);
    const rects = pic.nodes;
    for (const r of rects) {
      assert.ok(r.x >= r.w / 2 && r.x + r.w / 2 < pic.width && r.y >= 0 && r.y + r.h < pic.height);
      for (const s of rects)
        if (r !== s)
          assert.ok(
            r.y + r.h <= s.y || s.y + s.h <= r.y || Math.abs(r.x - s.x) >= (r.w + s.w) / 2,
            sid + " overlapping boxes",
          );
    }
    for (const e of pic.edges) {
      assert.ok(e.x === e.x2 || e.y === e.y2, sid + " diagonal rail");
      if (e.arrow) assert.ok(e.y < e.y2 && e.x === e.x2);
      for (const r of rects) {
        const cross =
          e.x === e.x2
            ? Math.abs(e.x - r.x) < r.w / 2 &&
              Math.max(e.y, e.y2) > r.y &&
              Math.min(e.y, e.y2) < r.y + r.h
            : e.y > r.y &&
              e.y < r.y + r.h &&
              Math.max(e.x, e.x2) > r.x - r.w / 2 &&
              Math.min(e.x, e.x2) < r.x + r.w / 2;
        assert.ok(!cross, sid + " edge intersects " + r.n.id);
      }
    }
    for (const b of pic.blocks.values()) {
      if (b.n.kind === "seq") {
        for (let i = 1; i < b.children.length; i++)
          assert.ok(b.children[i - 1].exit < b.children[i].entry);
      } else if (b.n.kind === "par") {
        assert.equal(pic.edges.filter((e) => e.node === b.n && e.y === e.y2).length, 2);
        for (const child of b.children) assert.ok(child.entry > b.entry && child.exit < b.exit);
      }
    }
    for (const arc of pic.arcs) {
      assert.match(arc.text, /^×\d+$/);
      assert.ok(arc.start.y < arc.end.y);
      for (const [x, y] of cubicPoints(arc.d)) {
        assert.ok(x >= 0 && x < pic.width && y >= 0 && y < pic.height);
        for (const r of rects)
          assert.ok(!inside(x, y, r), sid + " arc " + arc.node.id + " intersects " + r.n.id);
      }
    }
  }
});

test("Page breaks never split a box and preserve all calls, including the 322 calls in S16", () => {
  for (const [id, g] of graphs) {
    const graph = layout(g.root);
    const seen = [];
    const pages = pageWindows(graph);
    assert.equal(pageWindows(graph, 10).length, Math.ceil(graph.rows.length / 10));
    for (const window of pages) {
      assert.ok(window.end > window.start);
      if (pages.length > 1) assert.ok(window.end - window.start >= 4);
      for (const n of graph.nodes) {
        if (n.y >= window.from && n.y < window.to) assert.ok(n.y + n.h < window.to);
      }
      const frag = diagram(g, { graph, window }).svg;
      seen.push(...[...frag.matchAll(/data-node="(\d+)"/g)].map((m) => Number(m[1])));
    }
    assert.deepEqual(
      seen.sort((x, y) => x - y),
      g.terminals.map((n) => n.index),
      id,
    );
  }
  assert.equal(graphs.get("S16").terminals.length, 322);
});

test("Non-physical operators do not impersonate a device; labels are escaped", () => {
  const src = { file: "process.py", line: 1 };
  const node = {
    kind: "invoke",
    id: "box",
    device: { kind: "ref", name: "R1" },
    behavior: "pick_and_place",
    arguments: {},
    source: src,
  };
  const code = {
    id: "S01",
    name: "试验 & 标注",
    task: {},
    body: {
      id: "condition",
      kind: "branch",
      mode: "ordered",
      source: src,
      cases: [{ condition: { kind: "literal", value: "a < b" }, body: node }],
      otherwise: { kind: "fail", code: "not <ready>", id: "failure", source: src },
    },
  };
  const img = diagram(indexScene(code)).svg;
  assert.ok(img.includes("a &lt; b") && img.includes("not &lt;ready&gt;"));
  assert.equal(img.match(/class="outline"/g).length, 1);
  code.body.otherwise = node;
  assert.throws(() => indexScene(code), /重复/);
});

test("Tall sequences page vertically; nested parallel S17 stays together", () => {
  assert.equal(pageWindows(layout(graphs.get("S17").root)).length, 1);
  assert.equal(pageWindows(layout(graphs.get("S16").root)).length, 22);
  assert.throws(() => pageWindows(layout(graphs.get("S08").root), 0), /Invalid/);
});
