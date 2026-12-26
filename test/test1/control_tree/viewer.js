// The builder embeds this file after the two ES modules. No network requests.
const $ = (id) => document.getElementById(id);
const graphs = JSON.parse($("source").textContent).map(indexScene);
const canvas = $("canvas"),
  paper = $("paper"),
  mobile = matchMedia("(max-width:850px)");
const types = {
  robot_arm: "机械臂",
  conveyor: "输送带",
  rotary_table: "转台",
  lift_table: "升降台",
  machine_tool: "机床",
  linear_rail: "直线滑轨",
  agv: "AGV",
  human_operator: "操作人员",
  storage_rack: "仓储柜",
  material_source_station: "供料站",
};
let graph,
  root,
  selection,
  rendered,
  scale = 1,
  actions;
let matches = [],
  hit = 0,
  autoSize = true;
const setNav = (show) => $("app").classList.toggle("noNav", !show);
$("navOpen").onclick = () => setNav(true);
$("navClose").onclick = () => setNav(false);
mobile.onchange = () => setNav(!mobile.matches);
setNav(!mobile.matches);

function scenes() {
  const q = $("sceneFilter").value.trim().toLowerCase();
  const list = graphs.filter((g) => (g.scene.id + " " + g.scene.name).toLowerCase().includes(q));
  $("totalScenes").textContent = list.length;
  $("scenes").innerHTML =
    list
      .map((g) => {
        const { id, name } = g.scene;
        return (
          '<button class="scene" data-scene="' +
          id +
          '" aria-current="' +
          (graph === g) +
          '" title="' +
          xml(id + " " + name) +
          '"><span class="sid">' +
          id +
          '</span><span class="name">' +
          xml(name) +
          '</span><span class="qty">' +
          (g.counts.invoke || 0) +
          "</span></button>"
        );
      })
      .join("") || '<div class="empty">未找到场景</div>';
}
$("sceneFilter").oninput = scenes;
$("scenes").onclick = (e) => {
  const btn = e.target.closest("[data-scene]");
  if (!btn) return;
  if (btn.dataset.scene !== graph.scene.id) location.hash = btn.dataset.scene;
  if (mobile.matches) setNav(false);
};
function openScene() {
  graph = graphs.find((g) => g.scene.id === location.hash.slice(1).toUpperCase()) || graphs[0];
  root = graph.root;
  selection = null;
  $("detail").hidden = true;
  $("sceneTag").textContent = graph.scene.id;
  $("sceneTitle").textContent = graph.scene.name;
  $("sceneTitle").title = graph.scene.name;
  $("irVersion").textContent = graph.scene.schema;
  document.title = graph.scene.id + " · " + graph.scene.name + " | 工艺控制树";
  const calls = graph.counts.invoke || 0;
  actions = graph.all.filter((n) => n.kind === "invoke");
  $("jump").innerHTML =
    '<option value="">定位动作</option>' +
    actions
      .map(
        (n) =>
          '<option value="' +
          n.index +
          '">L' +
          n.raw.source.line +
          " · " +
          xml(n.label) +
          " · " +
          xml(n.id) +
          "</option>",
      )
      .join("");
  $("totals").innerHTML = [
    [calls, "动作节点"],
    [graph.all.length - calls, "控制节点"],
    [graph.devices.size, "台设备"],
    [graph.levels, "层"],
  ]
    .map(([x, k]) => "<span><b>" + x + "</b>" + k + "</span>")
    .join("");
  scenes();
  $("scenes").querySelector("[aria-current=true]")?.scrollIntoView({ block: "nearest" });
  resetSearch();
  draw();
}
window.addEventListener("hashchange", openScene);

function draw() {
  $("trail").hidden = root === graph.root;
  $("trailText").textContent = root.id;
  $("saveView").disabled = root === graph.root;
  rendered = diagram(graph, { root, interactive: true });
  paper.innerHTML = rendered.svg;
  $("viewStatus").textContent =
    rendered.graph.nodes.length + " 个动作 · 点击方框查看参数和控制路径";
  highlight();
  fit("auto");
}
function sizeTo(s) {
  scale = Math.max(0.002, Math.min(s, 5));
  const w = Math.round(rendered.width * scale),
    h = Math.round(rendered.height * scale);
  const svg = paper.firstElementChild;
  svg.setAttribute("width", w);
  svg.setAttribute("height", h);
  paper.style.width = w + 38 + "px";
  paper.style.height = h + 38 + "px";
  $("scale").textContent = Math.round(scale * 100) + "%";
}
function fit(how = "auto") {
  if (!rendered || !canvas.clientWidth) return;
  autoSize = how;
  const w = (canvas.clientWidth - 55) / rendered.width;
  const h = (canvas.clientHeight - 49) / rendered.height;
  const s = Math.min(w, h, 1.45);
  // A long program is a continuous vertical scroll, never a micro-thumbnail.
  const preview = rendered.graph.rows.length <= 9 ? s : Math.min(w, 1);
  sizeTo(how === "full" ? s : how === "width" ? w : Math.max(preview, 0.2));
  canvas.scrollLeft = Math.max(0, (canvas.scrollWidth - canvas.clientWidth) / 2);
  canvas.scrollTop = 0;
}
function zoom(s, clientX, clientY) {
  const rect = canvas.getBoundingClientRect();
  const x = clientX ?? rect.left + rect.width / 2,
    y = clientY ?? rect.top + rect.height / 2;
  const el = paper.firstElementChild,
    prev = el.getBoundingClientRect();
  const fx = (x - prev.left) / prev.width,
    fy = (y - prev.top) / prev.height;
  autoSize = false;
  sizeTo(s);
  const next = el.getBoundingClientRect();
  canvas.scrollLeft += next.left + next.width * fx - x;
  canvas.scrollTop += next.top + next.height * fy - y;
}
function showNode(n) {
  if (!n || !rendered) return;
  const el =
    paper.querySelector('[data-node="' + n.index + '"],[data-loop="' + n.index + '"] text') ||
    paper.querySelector('[data-node="' + graph.terminals[n.start]?.index + '"]');
  if (!el) return;
  const c = canvas.getBoundingClientRect(),
    r = el.getBoundingClientRect();
  if (r.left < c.left + 12 || r.right > c.right - 12)
    canvas.scrollLeft += (r.left + r.right - c.left - c.right) / 2;
  if (r.top < c.top + 52 || r.bottom > c.bottom - 16)
    canvas.scrollTop += (r.top + r.bottom - c.top - c.bottom) / 2;
}
new ResizeObserver(() => {
  if (autoSize) fit(autoSize);
  if (selection) showNode(selection);
}).observe(canvas);
$("more").onclick = () => zoom(scale * 1.2);
$("less").onclick = () => zoom(scale / 1.2);
$("scale").onclick = () => zoom(1);
$("fit").onclick = () => fit("full");
$("width").onclick = () => fit("width");
canvas.addEventListener(
  "wheel",
  (e) => {
    if (!e.ctrlKey && !e.metaKey) return;
    e.preventDefault();
    zoom(scale * (e.deltaY < 0 ? 1.15 : 1 / 1.15), e.clientX, e.clientY);
  },
  { passive: false },
);
let drag;
canvas.onpointerdown = (e) => {
  if (e.pointerType === "touch" || e.target.closest("[data-node],[data-loop]") || e.button !== 0)
    return;
  drag = [e.clientX + canvas.scrollLeft, e.clientY + canvas.scrollTop];
  canvas.classList.add("panning");
  canvas.setPointerCapture(e.pointerId);
};
canvas.onpointermove = (e) => {
  if (drag) {
    canvas.scrollLeft = drag[0] - e.clientX;
    canvas.scrollTop = drag[1] - e.clientY;
  }
};
canvas.onlostpointercapture = () => {
  drag = null;
  canvas.classList.remove("panning");
};

function highlight() {
  const visible = (n) => n && n.start >= root.start && n.end <= root.end;
  const matching = new Set(matches.map((n) => n.index));
  for (const el of paper.querySelectorAll("[data-node],[data-loop]")) {
    const i = Number(el.dataset.node ?? el.dataset.loop);
    el.classList.toggle("active", selection?.index === i);
    el.classList.toggle("match", matching.has(i));
    el.setAttribute("aria-pressed", String(selection?.index === i));
  }
  $("jump").value = selection?.kind === "invoke" ? String(selection.index) : "";
  const current = visible(selection) ? actions.indexOf(selection) : -1;
  $("prev").disabled = current <= 0;
  $("next").disabled = !actions.length || current === actions.length - 1;
}
function snippet(n) {
  const lines = graph.scene.source.split("\n"),
    start = n.raw.source.line - 1;
  const first = lines[start];
  const indent = first.search(/\S/);
  const out = [first.slice(indent)];
  if (!first.trimEnd().endsWith(":")) {
    for (const line of lines.slice(start + 1)) {
      if (line.trim() && line.search(/\S/) <= indent && !line.trim().startsWith(")")) break;
      out.push(line.slice(indent));
      if (line.trimEnd().endsWith(":")) break;
    }
  }
  return out.join("\n").trimEnd();
}

function inspect(n) {
  selection = n;
  const { raw } = n;
  const chain = pathOf(n);
  const params = parameters(raw);
  const list = (data) =>
    data
      .map(
        ([k, v]) =>
          '<div class="field"><span>' + xml(k) + "</span><code>" + xml(v) + "</code></div>",
      )
      .join("");
  const about = [
    ["工步 ID", n.id],
    ["层级", n.depth + 1],
    ["源码", "process.py · L" + raw.source.line],
  ];
  if (raw.kind === "invoke") {
    const device = raw.device.name;
    about.push([
      "执行设备",
      device + " · " + (types[graph.scene.deviceTypes[device]] || graph.scene.deviceTypes[device]),
    ]);
  } else if (n.children.length) {
    about.push(["直接子节点", n.children.length], ["子树叶节点", n.end - n.start]);
    if (n.times?.length) about.push(["循环次数", n.times.join(" / ")]);
  }
  if (n.parent?.kind === "seq") about.push(["顺序位置", n.edge + " / " + n.parent.children.length]);
  if (n.parent?.kind === "par")
    about.push(["并行支路", n.edge + " / " + n.parent.children.length + " · 全部汇合"]);
  if (n.parent?.kind === "branch") about.push(["分支条件", n.edge]);
  $("info").innerHTML =
    '<span class="kind">' +
    kinds[n.kind] +
    " · " +
    xml(n.kind) +
    "</span><h2>" +
    xml(n.label) +
    "</h2>" +
    (n.help ? '<p class="desc">' + xml(n.help) + "</p>" : "") +
    list(about) +
    (n.children.length && n !== root ? '<button id="focus">只看这棵子树</button>' : "") +
    (params.length ? "<h3>参数与绑定</h3>" + list(params) : "") +
    '<h3>控制路径</h3><ol class="path">' +
    chain
      .map(
        (c) =>
          '<li class="' +
          (c === n ? "current" : "") +
          '"><button data-visit="' +
          c.index +
          '">' +
          xml(c.kind === "invoke" ? kinds.invoke : c.label) +
          " · " +
          xml(c.id) +
          "</button></li>",
      )
      .join("") +
    "</ol><details open><summary>源程序 · 第 " +
    raw.source.line +
    " 行</summary><pre>" +
    xml(snippet(n)) +
    "</pre></details>" +
    "<details><summary>节点 IR</summary><pre>" +
    xml(JSON.stringify(raw, null, 2)) +
    "</pre></details>";
  $("info").scrollTop = 0;
  $("detail").hidden = false;
  highlight();
  requestAnimationFrame(() => showNode(n));
}
function closeInfo() {
  $("detail").hidden = true;
  selection = null;
  highlight();
}
$("close").onclick = closeInfo;
function activate(el) {
  inspect(graph.all[Number(el.dataset.node ?? el.dataset.loop)]);
}
paper.onclick = (e) => {
  const el = e.target.closest("[data-node],[data-loop]");
  if (el) activate(el);
};
paper.onkeydown = (e) => {
  const el = e.target.closest("[data-node],[data-loop]");
  if (el && ["Enter", " "].includes(e.key)) {
    e.preventDefault();
    activate(el);
  }
};
function goIndex(n) {
  if (!pathOf(n).includes(root)) {
    root = graph.root;
    draw();
  }
  if (scale < 0.6) zoom(0.85);
  inspect(n);
}
function focus(n) {
  root = n;
  resetSearch();
  closeInfo();
  draw();
}
$("info").onclick = (e) => {
  const link = e.target.closest("[data-visit]");
  if (link) goIndex(graph.all[Number(link.dataset.visit)]);
  else if (e.target.id === "focus") focus(selection);
};
$("back").onclick = () => focus(graph.root);
$("jump").onchange = (e) => {
  const target = e.target.value;
  resetSearch();
  if (target) goIndex(graph.all[Number(target)]);
  else closeInfo();
};
function step(by) {
  const pos = actions.indexOf(selection);
  const n = actions[pos + by];
  if (n) {
    resetSearch();
    goIndex(n);
  }
}
$("prev").onclick = () => step(-1);
$("next").onclick = () => step(1);
function resetSearch() {
  $("query").value = "";
  matches = [];
  hit = 0;
  $("matches").hidden = true;
  highlight();
}
function find(delta) {
  if (!matches.length) return;
  hit = (hit + matches.length + delta) % matches.length;
  $("matchInfo").textContent = hit + 1 + " / " + matches.length;
  goIndex(matches[hit]);
}
$("query").oninput = () => {
  const q = $("query").value.trim().toLowerCase();
  if (!q) {
    resetSearch();
    closeInfo();
    return;
  }
  matches = graph.all.filter((n) =>
    [n.label, n.sub, n.id, n.kind, kinds[n.kind]].some((s) => s.toLowerCase().includes(q)),
  );
  hit = 0;
  $("matches").hidden = false;
  $("nextMatch").disabled = $("lastMatch").disabled = matches.length < 2;
  if (matches.length) find(0);
  else {
    $("matchInfo").textContent = "未找到节点";
    closeInfo();
  }
};
$("query").onkeydown = (e) => {
  if (e.key === "Enter") find(e.shiftKey ? -1 : 1);
};
$("nextMatch").onclick = () => find(1);
$("lastMatch").onclick = () => find(-1);
$("stopSearch").onclick = () => {
  resetSearch();
  closeInfo();
};
function menu(open) {
  $("menu").hidden = !open;
  $("export").setAttribute("aria-expanded", String(open));
}
$("export").onclick = () => menu($("menu").hidden);
document.addEventListener("click", (e) => {
  if (!e.target.closest("#export")) menu(false);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    menu(false);
    resetSearch();
    closeInfo();
    if (mobile.matches) setNav(false);
    return;
  }
  if (["INPUT", "SELECT"].includes(e.target.tagName) || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === "/") {
    e.preventDefault();
    $("query").focus();
  }
  if (e.key.toLowerCase() === "f") fit("full");
  if (e.key === "+" || e.key === "=") zoom(scale * 1.2);
  if (e.key === "-") zoom(scale / 1.2);
});
function download(name, content, type = "image/svg+xml") {
  const a = document.createElement("a");
  a.download = graph.scene.id + name;
  a.href = URL.createObjectURL(new Blob([content], { type: type + ";charset=UTF-8" }));
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
$("saveAll").onclick = () => download("-full.svg", diagram(graph).svg);
$("saveView").onclick = () => download("-view.svg", diagram(graph, { root }).svg);
$("saveJson").onclick = () => {
  const { schema, language, id, task, body } = graph.scene;
  download(
    "-process.json",
    JSON.stringify({ schema_version: schema, language, scene_id: id, task, body }, null, 2),
    "application/json",
  );
};
function printPages(index, branch) {
  const g = layout(branch);
  const pages = pageWindows(g);
  return pages
    .map((part, i) => {
      const caption = xml(index.scene.id + " · " + index.scene.name);
      const label = branch === index.root ? "完整工艺" : branch.id;
      return (
        '<div class="printPage"><div class="printHead">' +
        (i === 0 ? "<h1>" + caption + "</h1>" : "<b>" + caption + "</b>") +
        "<span>" +
        xml(label) +
        "　" +
        (i + 1) +
        " / " +
        pages.length +
        "</span></div>" +
        diagram(index, { root: branch, window: part, graph: g }).svg +
        "</div>"
      );
    })
    .join("");
}
let printAll = new URLSearchParams(location.search).get("print") === "all";
$("print").onclick = () => {
  printAll = false;
  window.print();
};
$("printAll").onclick = () => {
  printAll = true;
  window.print();
};
function preparePrint() {
  $("prints").innerHTML = printAll
    ? graphs.map((g) => printPages(g, g.root)).join("")
    : printPages(graph, root);
}
window.onbeforeprint = preparePrint;
window.onafterprint = () => {
  printAll = false;
  $("prints").replaceChildren();
};
openScene();

if (printAll) {
  document.title = "工艺控制树";
  preparePrint();
}
