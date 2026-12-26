"use strict";
// Standalone reader. It does not fetch the working tree, calculate verdicts, or run controllers.
const D = JSON.parse(document.getElementById("dataset").textContent);
const $ = (id) => document.getElementById(id);
const escapeText = (v) =>
  String(v ?? "—")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
const fmt = (v) => (Number.isFinite(v) ? v.toLocaleString("en-US") : "—");
const text = (v) => escapeText(v);
const table = (heads, lines, css = "") =>
  '<div class="tablebox"><table class="' +
  css +
  '"><thead><tr>' +
  heads.map((k) => "<th>" + k + "</th>").join("") +
  "</tr></thead><tbody>" +
  lines.join("") +
  "</tbody></table></div>";
const tr = (members, sty = "") =>
  '<tr class="' +
  sty +
  '">' +
  members.map((k) => "<td>" + k + "</td>").join("") +
  "</tr>";
const pill = (s, cls = "pass") =>
  '<span class="pill ' + cls + '">' + text(s) + "</span>";
const stages = {
  shape: "基础字段检查",
  binding: "静态绑定",
  syntax: "语法解析",
  prepare: "运行准备",
  finished: "已进入物理回放",
  assembly: "场景装配",
};
const partNames = {
  delivered: "交付 tick",
  op_count: "加工次数",
  transferred: "交接 tick",
  tick: "时刻",
  evidence: "加工证据",
  indexed: "分度检查",
  authorized: "卸料请求 tick",
  taken: "卸料交接 tick",
  target: "目标",
  handler: "搬运者",
  processed: "加工",
  departed: "随盘出线",
  source: "来源",
  slot: "槽位",
  axis_down: "倒置符合",
  released: "放行 tick",
  members: "成员",
  levels: "分层正确",
  film: "包装膜",
  arrival: "到达 tick",
  machine: "机床",
  finished: "成品",
  stored: "入库 tick",
  retrieved: "出库 tick",
  release: "交付 tick",
  parts: "分件",
  robot: "机器人",
};
const val = (t) =>
  t == null
    ? "未发生"
    : Array.isArray(t)
      ? text(t.join("、"))
      : typeof t === "boolean"
        ? t
          ? "是"
          : "否"
        : Number.isFinite(t)
          ? fmt(t)
          : text(t);
const styles = {
  delivered: "pass",
  filtered: "pass",
  "stop-confirmed": "pass",
  "expected-stop": "block",
  "rejected-before-replay": "block",
  guarded: "block",
  "fail-closed": "warn",
  "held-for-attention": "warn",
  indirect: "warn",
  "device-or-api": "warn",
  "false-match": "fail",
  "incorrect-effect": "fail",
  "wrong-stop": "fail",
  "positive-failure": "fail",
  "task-only": "fail",
  "not-triggered": "idle",
  unresolved: "idle",
};
const names = D.labels;
const cases = D.variants;
const main = $("main"),
  nav = $("nav"),
  detail = $("detail"),
  drawer = $("drawer");
const sections = {
  overview: "实验设置",
  orders: "编译与整单仿真",
  diagnosis: "六方法比较",
  ablations: "三项消融",
  matrix: "逐例查询",
};
const primary = Object.values(D.evidence).map((e) => e.summary)
  .filter((r) => r.batch === "confirmed");
const cache = new Map(primary.map((r) => [r.scene + "-" + r.case + "-" + r.method, r]));
const find = (s, c, m) => cache.get(s + "-" + c + "-" + m);
const label = (m) => D.methods[m] || m;
const ratio = (n, d) => (d ? String(n) + " / " + String(d) : "—");
const keyCell = (r, title = "查看") =>
  r
    ? '<button class="linkbtn" data-e="' +
      text(r.trace_id) +
      '">' +
      text(title) +
      "</button>"
    : "—";
const cell = (x) =>
  x
    ? '<button class="cell ' +
      styles[x.verdict] +
      '" title="' +
      text(
        x.scene +
          "-" +
          x.case +
          " · " +
          x.method +
          " · " +
          D.stages[x.diagnosis],
      ) +
      '" data-e="' +
      text(x.trace_id) +
      '">' +
      text(D.verdicts[x.verdict]) +
      "</button>"
    : '<span class="muted">—</span>';
const card = (title, amount, note) =>
  '<div class="card"><div class="muted">' +
  title +
  '</div><div class="metric">' +
  amount +
  '</div><div class="note">' +
  note +
  "</div></div>";
const grid = (cards) => '<div class="row">' + cards.join("") + "</div>";
const box = (title, body) =>
  "<section><h2>" + title + "</h2>" + body + "</section>";
const hint = (s, warm = false) =>
  '<div class="hint' + (warm ? " warm" : "") + '">' + s + "</div>";
const dl = (pairs) =>
  '<dl class="details">' +
  pairs.map(([k, v]) => "<dt>" + k + "</dt><dd>" + v + "</dd>").join("") +
  "</dl>";
const note = (v) => '<p class="note">' + v + "</p>";
const count = (rows, key) => rows.filter((x) => x[key]).length;
const original = (m) => D.orders.filter((x) => x.method === m);
const mainOrder = ["S01", "S03", "S05", "S06", "S08", "S14"];
const parameters = { q: "", family: "", scene: "", ablated: true };
function overview() {
  const orders = original("M");
  const inv = D.inventory;
  return grid([
    card("代码编译通过率", D.compiled + " <small>/ 18 场</small>", "两个种子的编译结果与发布包一致"),
    card("任务完成率", count(orders, "complete") + " <small>/ 18 场</small>", "S06 第四件带载受阻，订单未完成"),
    card("配对输入", Object.keys(D.design).length + " <small>个</small>", "六个场景各有十个输入"),
    card("方法与输入组合", fmt(primary.length), "六方法 360 组，三项消融 96 组"),
  ]) +
    box("2.3.1　实验数据集构建",
      "<p>18 个场景各自绑定设备契约、参考工艺与独立任务书。按任务书核对实际交付、加工回执和停止状态，按 1/60 秒固定步长推进物理世界。</p>" +
      note("这些工艺共有 " + inv.calls + " 个静态调用点，使用 " + inv.typed +
        " 个设备行为声明，涉及 " + inv.signatures + " 种调用签名，其中 " + inv.reused + " 种跨场景复用。") +
      table(["配对场景", "原任务", "核验要求", "原任务回执"], mainOrder.map((s) =>
        tr([s, names[s], '<div class="wraptext">' + text(D.goals[s]) + '</div>', cell(find(s,"O","M"))]))) +
      note("每场含原任务 O、三项合法变更 Δ1 至 Δ3、四个程序缺陷 D1 至 D4、两个运行故障 F1 和 F2。归档键 V1、V2、V3 对应 Δ1、Δ2、Δ3。") +
      hint("76 组在静态检查时被拒绝，2 组在运行准备时被拒绝。其余 378 组进入仿真，三次回放结果逐组一致。每组只计一次。")) +
    box("对照方法与复核入口",
      "<p>B1 使用 SMACH 状态机，B2 使用 py_trees 行为树。B1+ 和 B2+ 分别手写了同等要求的放行检查。M0 为原工作台，M 加强请求身份核对与跨工步放行检查。</p>" +
      '<div class="tabletools"><button data-page="orders">查看 18 场原任务</button><a class="link" href="../openplc/index.html">2.3.3（2）　自动生成 ST 与 OpenPLC 双端验证 ↗</a><button data-page="matrix">查询配对记录</button></div>' +
      note("记录路径与摘要见每个用例的复核入口。按批次、用例、方法和轮次查找运行索引，可核对原始 gzip 回执。") +
      '<div class="tabletools">' +
      [["scenes.csv", "逐场明细"], ["matrix.csv", "配对矩阵"], ["runs.csv", "运行索引"],
       ["evidence.zip", "原始证据"], ["checksums.sha256", "校验值"]]
       .map(([file, name]) => '<a class="link" href="' + file + '">' + name + '</a>').join("") + "</div>");
}

function diagnoses() {
  const bad = D.findings.map((r) => r.method)
    .map((method) => {
      const x = find("S05", "D4", method),
        y = find("S08", "D4", method);
      const a = x?.bad_units || 0,
        b = y?.bad_units || 0;
      if (!x || !y) return "";
      return (
        '<div class="barline"><b>' +
        label(method) +
        '</b><div class="track"><i style="width:' +
        (a / 13) * 100 +
        '%"></i><i style="width:' +
        (b / 13) * 100 +
        '%"></i></div>' +
        keyCell(y, a + b + " 件") +
        "</div>"
      );
    })
    .join("");
  const event = (value, desc) =>
    '<li><div class="num">' + fmt(value) + "</div><div>" + desc + "</div></li>";
  const before = find("S08", "D4", "M0"),
    after = find("S08", "D4", "M");
  const comparison = box(
    "2.3.3（3）　六种方法的缺陷检出与错误交付",
    note("表 2-12　每种方法均运行 60 个输入。24 个合法输入中，22 个完成交付，S06 原任务及其改名版本均按预期停止。") +
    table(["方法", "直接检出的缺陷", "直接检出率", "错交件数"], D.findings.map((r) =>
      tr([r.method, ratio(r.direct, r.defects), r.direct_percent + "%",
          r.incorrect ? pill(r.incorrect + " 件", "fail") : pill("0 件")]))) +
    note("静态检查、运行准备或放行检查明确指出缺陷时，计为直接检出。等待或终验超时不计入。") +
    '<a href="defect-detection.csv">下载表 2-12 数据 ↗</a>');
  const chart = box(
    "漏加工件实际出线数",
    note(
      "同一份错误工艺，比较 S05 未加工发盘和 S08 漏焊交付。每个输入仅计一次。",
    ) +
      '<div class="key"><span><i></i>S05 单盘机加工</span><span><i style="background:#e0a049"></i>S08 分度焊接</span></div>' +
      bad +
      hint(
        "M、B1+、B2+ 都在放行前核对加工凭证。三种方法均拦住了 S05 的 9 件毛坯与 S08 的 4 件未焊工件。",
      ),
  );
  const timeline = box(
    "S08 · 删除焊接工步之后",
    note("从设备回执中提取的仿真 tick。两条记录来自同一输入、不同控制器。") +
      '<ol class="stages">' +
      event(
        after?.first_tick,
        '<b class="em">M 拒绝首件卸料</b><br><span class="muted">加工凭证缺失。M01 仍由转台支承。</span>',
      ) +
      event(
        before?.first_bad,
        '<b class="bad">M0 错交首件</b><br><span class="muted">首件已到目标，实际焊接数为 0。</span>',
      ) +
      event(
        before?.first_tick,
        '<b>M0 终验超时</b><br><span class="muted">4 件已经到达终点，4 件均无加工证据。</span>',
      ) +
      "</ol>" +
      '<div class="tabletools">' +
      keyCell(before, "查看 M0 原始判据") +
      " · " +
      keyCell(after, "查看 M 放行记录") +
      "</div>" +
      note(
        "M0 从首件错误交付到终验失败相隔 " +
          fmt((before?.first_tick ?? 0) - (before?.first_bad ?? 0)) +
          " tick。",
      ),
  );
  return (
    comparison +
    '<div class="twocol">' + chart + timeline + "</div>" +
    box("从原始回执复核放行时刻",
      note("S05 按整盘出线记录交付时刻，S08 逐件记录卸料和交付。表中按工件数统计错交。") +
      table(["输入", "M0 原始回执", "M 放行判定"], ["S05","S08"].map((s) =>
        tr([s + "-D4", cell(find(s, "D4", "M0")), cell(find(s, "D4", "M"))]))) +
      '<a href="case-evidence.json">查看图 2-16 的交付时序 ↗</a>')
  );
}
function orders() {
  const result = D.orderTable;
  const rows = original("M0");
  const pairs = rows.map((x) => {
    const y = original("M").find((j) => j.scene === x.scene);
    const open = (row) => (row ? cell(D.evidence[row.trace_id].summary) : "—");
    return tr([
      x.scene,
      x.calls,
      x.requests,
      fmt(x.ticks),
      open(x),
      open(y),
      y?.guard_calls ?? "—",
      x.consistent && y?.consistent ? "一致" : "复核",
    ]);
  });
  return (
    '<section class="orders"><h2>2.3.3（1）　工艺程序的编译与仿真执行结果</h2>' +
    "<p>" + text(result.summary) + "</p>" +
    "<p>" + text(result.method) + "</p>" +
    '<div class="order-table"><table><caption>' + text(result.caption) + "</caption><thead><tr>" +
    result.columns.map((title) => '<th scope="col">' + text(title) + "</th>").join("") +
    "</tr></thead><tbody>" + result.rows.map((row) => tr(row.map(text))).join("") +
    '</tbody></table></div><p class="order-note">' + text(result.note) + "</p>" +
    '<details><summary>逐场回放记录与物理回执</summary>' +
    note("原工作台 M0 与完整方法 M 在同一场景的请求数、仿真步数和物理结果一致。每种方法每轮共提交 " +
      fmt(rows.reduce((a, x) => a + x.requests, 0)) + " 个设备请求。点击判定查看原始证据。") +
    table(["场景", "调用点", "请求", "M0 仿真步数", "M0", "M", "M 放行检查", "三轮"], pairs) +
    note("检查次数只统计逐件放行规则的实际求值。未命中跨步放行规则的场景，只能支持当前任务的兼容性结论。") +
    "</details></section>"
  );
}
function matrix() {
  return box(
    "逐例比较",
    note(
      "每行是一份共同输入，单元格按独立验收或故障处置判定。选择单元格展开事件、证据和原始记录索引。",
    ) +
      '<div class="tabletools"><select id="sceneFilter" aria-label="筛选场景"><option value="">全部场景</option>' +
      mainOrder
        .map(
          (s) =>
            '<option value="' + s + '">' + s + " " + names[s] + "</option>",
        )
        .join("") +
      "</select>" +
      '<select id="kindFilter" aria-label="筛选类型"><option value="">全部类型</option><option value="O">原任务</option><option value="V">合法变更</option><option value="D">程序缺陷</option><option value="F">运行注入</option></select>' +
      '<input id="caseText" type="search" placeholder="搜索编号、工步、物料…" aria-label="搜索用例"><label><input type="checkbox" id="ablate" checked>显示三项消融</label><button id="reset">重置</button><b id="rowNum"></b></div>' +
      '<div class="key">' +
      pill("交付或符合") +
      pill("阻止或预期停止", "block") +
      pill("等待或人工处置", "warn") +
      pill("错误效果或错配", "fail") +
      '　— 未安排该对照</div><div id="cells"></div>' +
      note(
        "B1 使用 SMACH，B2 使用 py_trees。加号表示手写放行规则。M−A1 移除部分领域绑定，M−A2 削弱成功反馈的身份匹配，M−A3 移除跨工步放行。",
      ),
  );
}
function populate() {
  const methods = D.groups.filter((m) => parameters.ablated || !m.startsWith("M-A"));
  const rows = [];
  for (const s of mainOrder) {
    let first = true;
    for (const [k, name] of Object.entries(cases)) {
      const id = s + "-" + k,
        rule = D.design[id];
      if (
        (parameters.scene && parameters.scene !== s) ||
        !k.startsWith(parameters.family)
      )
        continue;
      if (
        !(id + " " + names[s] + " " + name + " " + rule)
          .toLowerCase()
          .includes(parameters.q.toLowerCase().trim())
      )
        continue;
      rows.push(
        tr(
          [
            keyCell(find(s, k, "M"), id),
            name,
            ...methods.map((m) => cell(find(s, k, m))),
          ],
          first ? "divider" : "",
        ),
      );
      first = false;
    }
  }
  $("rowNum").textContent = rows.length + " / 60";
  $("cells").innerHTML = rows.length
    ? table(["用例", "类型", ...methods.map(label)], rows, "matrix")
    : hint("未找到匹配输入，请调整场景或关键词。");
}
function initMatrix() {
  for (const [name, key] of [
    ["caseText", "q"],
    ["sceneFilter", "scene"],
    ["kindFilter", "family"],
    ["ablate", "ablated"],
  ]) {
    const el = $(name),
      field = name === "ablate" ? "checked" : "value";
    el[field] = parameters[key];
    el.addEventListener("input", () => {
      parameters[key] = el[field];
      populate();
    });
  }
  $("reset").onclick = () => {
    Object.assign(parameters, { q: "", family: "", scene: "", ablated: true });
    render("matrix");
  };
  populate();
}
function ablations() {
  const info = {
    "M-A1": ["A1　领域绑定", "D1 与 D2", "直接检出"],
    "M-A2": ["A2　请求身份核对", "F1", "错误关联"],
    "M-A3": ["A3　跨工步放行", "D4", "错交件数"],
  };
  const rows = D.ablations.map((r) => {
    const value = (n) => r.metric === "bad_units" ? n + " 件" : ratio(n, r.cases);
    return tr([...info[r.method], value(r.M), value(r.ablated)]);
  });
  const paired = (m, variants) => table(["共同输入", "M", label(m)],
    mainOrder.flatMap((s) => variants.map((v) =>
      tr([s + "-" + v, cell(find(s, v, "M")), cell(find(s, v, m))]))));
  return box("2.3.3（4）　三项机制消融",
      note("表 2-13　每次只改动一项机制。各消融都保留 24 个合法输入，表内只对相同场景、相同缺陷或故障做比较。") +
      table(["机制", "受测输入", "判据", "M", "移除机制后"], rows) +
      '<a href="ablations.csv">下载表 2-13 数据 ↗</a>') +
    box("A1　参数或接口错配",
      note("弱化领域绑定后，基础字段检查仍拒绝了 4 个输入。S01-D2 虽然完成交付，实际载荷引用了错误的实例签名。") +
      paired("M-A1", ["D1","D2"])) +
    '<div class="twocol">' +
    box("A2　反馈身份不符",
      note("仅按活动设备匹配时，有 5 个输入发生错误关联。没有观察到后继动作提前提交。") +
      paired("M-A2", ["F1"])) +
    box("A3　漏加工与错库位",
      note("提交前拦截由 3/6 降为 0/6。S05 和 S08 出现错交，S06 的错库位仍被设备交接层阻止。") +
      paired("M-A3", ["D4"])) + "</div>";
}

function show(id) {
  const ev = D.evidence[id];
  if (!ev) return;
  const x = ev.summary,
    a = ev.assessment,
    rule = D.design[x.scene + "-" + x.case];
  $("caseName").textContent =
    x.scene +
    " · " +
    x.case +
    " · " +
    label(x.method);
  const report = (raw) =>
    "<pre>" + text(JSON.stringify(raw, null, 2)) + "</pre>";
  const details = Object.entries(a.units || {});
  const description = rule || "按原始任务书核对整单执行结果。";
  detail.innerHTML =
    box(
      names[x.scene],
      "<p>" +
        pill(D.verdicts[x.verdict], styles[x.verdict]) +
        "</p><p>" +
        text(description) +
        "</p>" +
        D.goals[x.scene] ? note("原任务要求　" + text(D.goals[x.scene])) : "",
    ) +
    box(
      "关键记录",
      dl([
        ["运行层次", text(stages[x.stage] || x.stage)],
        ["首次诊断", text(D.stages[x.diagnosis])],
        ["原因", text(x.reason || x.error || "无")],
        ["诊断 tick", fmt(x.first_tick)],
        ["结束 tick", x.stage === "finished" ? fmt(x.ticks) : "—"],
        [
          "实际交付",
          x.stage === "finished"
            ? x.out + " / " + x.required + " " + (D.units?.[x.scene] || "")
            : "未进入回放",
        ],
        ["设备请求", fmt(x.submitted)],
        ["实际错交", x.stage === "finished" ? fmt(x.bad_units) + " 件" : "—"],
        [
          "重复检查",
          x.attempts === 0
            ? "两次独立静态构建"
            : x.identical
              ? "三轮原始记录一致"
              : x.attempts < 3
                ? "仍在复跑"
                : "存在差异",
        ],
      ]) +
        (ev.boundary
          ? "<details open><summary>现场证据</summary>" +
            dl([
              [
                "放行规则",
                ev.boundary.inhibitor
                  ? text(
                      ev.boundary.inhibitor.rule +
                        " · " +
                        ev.boundary.inhibitor.subject,
                    )
                  : "无拒绝",
              ],
              ["物理世界", text(ev.boundary.physical)],
              ["剩余资源占用", fmt(ev.boundary.leases)],
              ...[
                ["fixture", "转台物料"],
                ["retained", "支承保持"],
                ["operations", "加工回执数"],
                ["machined", "加工回执数"],
                ["overlap", "重叠 tick"],
              ]
                .filter(([k]) => k in ev.boundary)
                .map(([k, t]) => [t, val(ev.boundary[k])]),
            ]) +
            "<details><summary>原始状态字段</summary>" +
            report(ev.boundary) +
            "</details></details>"
          : "") +
        (ev.input
          ? "<details open><summary>故障注入</summary>" +
            report(ev.input) +
            "</details>"
          : "") +
        (ev.stop || ev.correlation
          ? "<details open><summary>处置证据</summary>" +
            report(ev.stop || ev.correlation) +
            "</details>"
          : ""),
    ) +
    (details.length
      ? box(
          "逐件与逐套核验",
          note("未执行的剩余项显示为未完成。预期停止单独判定。") +
            table(
              ["身份", "完成", "依据"],
              details.map(([k, v]) =>
                tr([
                  text(k),
                  pill(v.ok ? "已验证" : "未完成", v.ok ? "pass" : "warn"),
                  '<div class="wraptext">' +
                    Object.entries(v)
                      .filter(([k]) => k !== "ok")
                      .map(([k, t]) => text(partNames[k] || k) + " " + val(t))
                      .join(" · ") +
                    "</div>",
                ]),
              ),
            ) +
            "<details><summary>验收条件</summary>" +
            report(a.checks) +
            "</details>",
        )
      : "") +
    box(
      "复核入口",
      dl([
        ["批次键", text(x.trace_id)],
        ["证据路径", "<code>raw/" + text(x.sha256) + ".json.gz</code>"],
      ]) +
        note(
          "静态拒绝保留构建诊断。物理运行保留原始回执、控制器所见反馈、资源和末态。",
        ),
    );
  if (!drawer.open) drawer.showModal();
  drawer.scrollTop = 0;
}
function render(page) {
  if (!Object.hasOwn(sections, page)) page = "overview";
  nav.innerHTML = Object.entries(sections)
    .map(
      ([k, name]) =>
        '<button class="' +
        (page === k ? "active" : "") +
        '" data-page="' +
        k +
        '">' +
        name +
        "</button>",
    )
    .join("");
  main.innerHTML =
    {
      overview,
      orders,
      matrix,
      diagnosis: diagnoses,
      ablations,
    }[page]() +
    '<p class="notice">结果适用于这批冻结的订单和仿真配置。同一组合的重复运行只用于核验一致性。</p>';
  if (page === "matrix") initMatrix();
  window.scrollTo(0, 0);
}
document.addEventListener("click", (e) => {
  const target = e.target.closest("[data-e],[data-page]");
  if (!target) return;
  if (target.dataset.e) show(target.dataset.e);
  if (target.dataset.page) {
    if (location.hash === "#" + target.dataset.page) render(target.dataset.page);
    else location.hash = target.dataset.page;
  }
});
$("close").onclick = () => drawer.close();
drawer.addEventListener("click", (e) => {
  if (e.target === drawer && e.clientX < drawer.getBoundingClientRect().left)
    drawer.close();
});
window.addEventListener("hashchange", () => {
  drawer.close();
  render(location.hash.slice(1));
});
render(location.hash.slice(1));
