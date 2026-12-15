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
  overview: "结果概览",
  orders: "18 场原任务",
  matrix: "60 例矩阵",
  diagnosis: "发现与预防",
  cost: "变更与复用",
  supplement: "补充对照",
  audit: "复核证据",
};
const cache = new Map(
  D.primary.map((x) => [x.scene + "-" + x.case + "-" + x.method, x]),
);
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
const original = (m) => D.scenes.filter((x) => x.method === m);
const summary = (m) => D.totals[m] || {};
const mainOrder = ["S01", "S03", "S05", "S06", "S08", "S14"];
const parameters = { q: "", family: "", scene: "", extra: true };
function overview() {
  const o = original("M0"),
    m = summary("M"),
    ori = summary("M0");
  const bad = ["M0", "M", "B1", "B1+", "B2", "B2+", "M-A3"]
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
  const summaryCards = grid([
    card(
      "原订单完整交付",
      count(o, "complete") + " <small>/ 18 场</small>",
      "另有 S06 在第四件受控停止",
    ),
    card(
      "三轮轨迹一致",
      count(o, "consistent") + " <small>/ 18 场</small>",
      "原任务在独立物理世界重放",
    ),
    card(
      "跨场复用签名",
      D.inventory.reused + " <small>/ " + D.inventory.signatures + "</small>",
      "至少出现在两个场景",
    ),
    card(
      "漏加工件出线",
      ori.bad_units +
        ' <small>→</small> <span class="em">' +
        m.bad_units +
        "</span> <small>件</small>",
      "M0 与 M 的缺陷输入比较",
    ),
  ]);
  const chart = box(
    "漏加工件实际出线数",
    note(
      "同一份错误工艺，比较 S05 未加工发盘和 S08 漏焊交付。每个输入仅计一次。",
    ) +
      '<div class="key"><span><i></i>S05 单盘机加工</span><span><i style="background:#e0a049"></i>S08 分度焊接</span></div>' +
      bad +
      hint(
        "M、B1+、B2+ 都能在放行前检查加工凭证。M−A3 保留局部检查和终验，移除了这项跨工步约束。",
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
        '<b class="bad">M0 已错误交付首件</b><br><span class="muted">首件已到目标，实际焊接数为 0。</span>',
      ) +
      event(
        before?.ticks,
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
          fmt((before?.ticks ?? 0) - (before?.first_bad ?? 0)) +
          " tick。",
      ),
  );
  return (
    summaryCards +
    '<div class="twocol">' +
    chart +
    timeline +
    "</div>" +
    box(
      "实验回答了什么",
      "<p><b>M0</b> 为原工作台，<b>M</b> 加入请求身份复核与跨工步放行检查。<b>B1</b> 使用 SMACH 状态机，<b>B2</b> 使用 py_trees 行为树，加号表示增加等强手写放行检查。</p><p>相同输入能否重放、任务是否完成、能否及时阻止违规是三个独立问题。原任务可重复，仍可能在删除工序后稳定地产生错误交付。</p>" +
        note(
          "先冻结场景、标定和订单，再以只读物理账本验收。增强状态机和增强行为树给出了等强的手写检查。六个父场景的 60 个输入存在相关性，不能按独立样本推断总体优势。",
        ) +
        '<div class="tabletools"><button data-page="matrix">打开逐例矩阵 →</button><button data-page="diagnosis">核对消融证据 →</button></div>',
    )
  );
}
function orders() {
  const rows = original("M0");
  const largest = Math.max(...rows.map((s) => s.ticks));
  const pairs = rows.map((x) => {
    const y = original("M").find((j) => j.scene === x.scene);
    const open = (row) => (row ? cell(D.evidence[row.trace_id].summary) : "—");
    return tr([
      x.scene,
      names[x.scene],
      x.calls,
      x.requests,
      fmt(x.ticks),
      '<div class="track compact"><i style="width:' +
        (100 * x.ticks) / largest +
        '%"></i></div>',
      x.delivered + " / " + x.required + " " + x.unit,
      open(x),
      open(y),
      y?.guard_calls ?? "—",
      x.consistent && y?.consistent ? "一致" : "复核",
    ]);
  });
  return (
    grid([
      card("独立构建一致", D.compiled + " / 18", "两轮产物与发布包逐字节核对"),
      card("静态调用点", fmt(D.inventory.calls), "按源码中的 invoke 计数"),
      card(
        "每轮设备请求",
        fmt(rows.reduce((a, x) => a + x.requests, 0)),
        "M0 在 18 个订单中的实际下发",
      ),
      card(
        "预期停止",
        count(rows, "stop") + " <small>场</small>",
        "按支承与存料状态独立验收",
      ),
    ]) +
    box(
      "逐场回放结果",
      note(
        "M0 为工作台原程序，M 为增强方法。点击判定查看证据。检查次数只统计逐件放行规则的实际求值。",
      ) +
        table(
          [
            "场景",
            "工艺",
            "调用点",
            "请求",
            "M0 tick",
            "相对时长",
            "交付量",
            "M0",
            "M",
            "M 放行检查",
            "三轮",
          ],
          pairs,
        ) +
        hint(
          "S06 前三件已入库，第四件带载净空不足。四件都没有出库。停止处置符合预期，订单交付仍为 0/4。",
          true,
        ) +
        note(
          "仿真时长与软件运行耗时分开。未命中跨步放行规则的场景，只能支持当前任务的兼容性结论。",
        ),
    )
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
      '<input id="caseText" type="search" placeholder="搜索编号、工步、物料…" aria-label="搜索用例"><label><input type="checkbox" id="plus" checked>等强手写检查</label><button id="reset">重置</button><b id="rowNum"></b></div>' +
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
  const methods = D.groups.filter((m) => parameters.extra || !m.endsWith("+"));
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
        !(id + " " + names[s] + " " + name + " " + rule.change)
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
    ["plus", "extra"],
  ]) {
    const el = $(name),
      field = name === "plus" ? "checked" : "value";
    el[field] = parameters[key];
    el.addEventListener("input", () => {
      parameters[key] = el[field];
      populate();
    });
  }
  $("reset").onclick = () => {
    Object.assign(parameters, { q: "", family: "", scene: "", extra: true });
    render("matrix");
  };
  populate();
}
function diagnoses() {
  const stats = D.groups.map((m) => {
    const x = summary(m);
    return tr([
      label(m),
      x.cases,
      ratio(x.delivered, x.positive),
      ratio(x.static, x.input_errors),
      ratio(x.early, x.input_errors),
      ratio(x.direct, x.input_errors),
      x.guarded,
      x.bad_units
        ? pill(x.bad_units + " 件", "fail")
        : x.input_errors
          ? "0"
          : "—",
      ratio(x.repeatable, x.triples),
    ]);
  });
  const f = D.groups
    .filter((m) => summary(m).f1 || summary(m).f2)
    .map((m) => {
      const x = summary(m);
      return tr([
        label(m),
        ratio(x.f1Triggered, x.f1),
        ratio(x.f1Good, x.f1Triggered),
        x.false_match ? pill(x.false_match, "fail") : 0,
        x.early_advance,
        ratio(x.f2Triggered, x.f2),
        x.f2 ? x.stopped : "—",
        x.f2 ? x.supervised : "—",
      ]);
    });
  const e = D.groups
    .filter((m) => m !== "M")
    .map((m) => {
      const paired = D.relations.filter(
        (r) => r.reference === m && r.variant.startsWith("D"),
      );
      if (!paired.length) return "";
      const tally = (k) => paired.filter((r) => r.comparison === k).length;
      return tr([
        label(m),
        paired.length,
        ...["均符合", "仅 M 符合", "仅对照符合", "均未符合", "不可比"].map(
          tally,
        ),
      ]);
    });
  return (
    box(
      "程序错误与诊断层次",
      note(
        "合法交付分母仅包括应完成的原任务及变更。静态包括字段和领域绑定；执行前另含运行准备。直接识别再加上明确拒绝放行的规则。",
      ) +
        table(
          [
            "方法",
            "组合",
            "合法交付",
            "静态拒绝",
            "执行前拒绝",
            "直接识别",
            "主动拦截",
            "错交件数",
            "三轮一致",
          ],
          stats,
        ) +
        hint(
          "超时只能说明流程没有按期完成。没有具体缺陷证据的等待超时、支承异常和终验超时均不计作直接识别。M−A1 的 S01-D2 即使交付成功，仍有实例签名错误。",
        ),
    ) +
    box(
      "运行反馈与处置",
      table(
        [
          "方法",
          "F1 触发",
          "身份处置符合",
          "错误关联",
          "提前下发",
          "F2 触发",
          "确认停止",
          "保留待处置",
        ],
        f,
      ) +
        note(
          "错误关联与物理上提前执行分开计数。S03、S05、S06 的取消试验要求保留持件或交接状态，并在缺少完整停止确认时转交人工。",
        ),
    ) +
    box(
      "M 与对照的逐对结果",
      table(
        [
          "对照",
          "缺陷配对",
          "双方直接识别",
          "仅 M",
          "仅对照",
          "双方未直接识别",
          "未决",
        ],
        e,
      ) + note("只在同一父场景、同一输入上配对。分母不同的消融不跨列排名。"),
    )
  );
}
function costs() {
  const a = D.inventory;
  const items = D.forms.map((x) =>
    tr([
      x.id,
      x.kind,
      '<div class="wraptext">' + text(x.description) + "</div>",
      x.control,
      x.parameters,
      x.configuration,
      x.order_rows,
      x.removed_goal_items,
      x.static_before + " → " + x.static_after,
      x.baseline_before + " → " + x.baseline_after,
      ratio(x.ok, x.checked),
    ]),
  );
  return (
    grid([
      card(
        "跨场复用",
        a.reused + " / " + a.signatures,
        "相同类型、动作和调用签名",
      ),
      card(
        "主动设备",
        a.active.length + " <small>类</small>",
        "不含仅提供物料、支承和库存的设备",
      ),
      card(
        "结构化条件",
        a.conditions.structured + " <small>/ " + a.units + "</small>",
        "按场景、实例和行为去重",
      ),
      card(
        "原生提供者",
        a.conditions.opaque + " <small>组</small>",
        "需单独审计实际实现",
      ),
    ]) +
    box(
      "18 项变更的维护范围",
      note(
        "静态控制声明和手写对照展开后的动作数各按自己的单位展示。一次字段变化按一项计，生成的重复节点不计为人工修改。",
      ) +
        table(
          [
            "用例",
            "类别",
            "需求",
            "控制项",
            "动作参数",
            "配置项",
            "订单行",
            "减少物料",
            "DSL 调用点",
            "对照展开动作",
            "四组通过",
          ],
          items,
        ) +
        hint(
          "没有参与者计时，也没有做跨型号的实机换型。数据可以说明现有库能否复用，不能换算为节省的编程人时。",
        ),
    ) +
    ((D.transfer || []).length
      ? box(
          "控制器冻结后的补充输入",
          note(
            "每项为一份额外订单或周期设置。单列这四个输入，避免与预先公开的 60 例重复计数。",
          ) +
            table(
              ["场景", "变更", "方法", "交付", "tick", "三轮"],
              D.transfer.map((x) =>
                tr([
                  x.scene,
                  text(x.edit),
                  label(x.method),
                  pill(
                    x.observed + " / " + x.required,
                    x.complete ? "pass" : "fail",
                  ),
                  fmt(x.ticks),
                  x.consistent ? "一致" : "复核",
                ]),
              ),
            ),
        )
      : "")
  );
}
function extras() {
  const groups = D.extra.map((x) =>
    tr([
      x.label === "single" ? "S08 单件" : x.scene,
      label(x.method),
      x.case,
      cell(x),
      fmt(x.ticks),
      x.stage === "finished" ? x.out + " / " + x.required : "—",
      text(D.stages[x.diagnosis]),
      x.identical ? "3/3" : x.attempts ? "复核" : "静态",
    ]),
  );
  return box(
    "限定范围的外部对照",
    note(
      "SkiROS2 使用原始技能核心、属性条件和顺序处理器，通过离线适配层连接工作台。ST 使用 Open-Industry 软件解释器与独立手写功能块。",
    ) +
      table(
        [
          "任务",
          "方法",
          "输入",
          "判定",
          "仿真 tick",
          "交付",
          "首次诊断",
          "重复",
        ],
        groups,
      ) +
      hint(
        "S01 的 ST 用例只使用一盘。S08 单件与原四件分组。没有启动 ROS 的远端世界模型、规划服务或硬件 PLC，不能据此评价这些系统的整个平台。",
        true,
      ),
  );
}
function audits() {
  const match = D.comparisons.filter((x) => !x.identical_decisions_and_world);
  return (
    grid([
      card(
        "微型语义例",
        count(D.micro, "pass") + " / " + D.micro.length,
        "源编译和调度边界",
      ),
      card(
        "验收负对照",
        count(D.challenges, "passed") + " / " + D.challenges.length,
        "只改物理账本副本",
      ),
      card(
        "两框架开环",
        count(D.open_loop, "ok") + " / " + D.open_loop.length,
        "确定性反馈序列",
      ),
      card(
        "回归核验",
        count(D.regression, "identical") + " / " + D.regression.length,
        "恢复原订单后逐项对照",
      ),
    ]) +
    box(
      "追踪到原始记录",
      "<p>在用例抽屉中查找对应记录的 SHA-256，再按 runs.csv 的 path 字段打开压缩包里的原始 JSON。相同内容只存一份，重复运行的登记逐次保留。</p>" +
        '<div class="tabletools">' +
        [
          ["diagnostics.svg", "诊断对比图"],
          ["runs.csv", "运行索引"],
          ["matrix.csv", "逐例数据"],
          ["pairwise.csv", "配对结果"],
          ["e1-inventory.json", "签名清单"],
          ["evidence.zip", "原始证据包"],
          ["checksums.sha256", "校验值"],
        ]
          .map(([f, n]) => '<a class="link" href="' + f + '">' + n + "</a>")
          .join("") +
        "</div>",
    ) +
    box(
      "两次执行的差异",
      note(
        "第一批发现重复帧处理与主轴故障触发时刻问题。修订后比较同一输入的帧摘要、物理末态、步数和终态。以下只列有变化的组合。",
      ) +
        table(
          ["用例", "方法", "首批 tick", "修订 tick", "首批状态", "修订状态"],
          match.map((x) =>
            tr([
              x.case,
              label(x.method),
              fmt(x.ticks_before),
              fmt(x.ticks_after),
              x.status_before,
              x.status_after,
            ]),
          ),
        ) +
        note(
          "S16 另按工作区更新后的两个装配模块重复三次。基线版本和更新版本的逐帧摘要、到达证据和终态均未发生变化。",
        ),
    ) +
    box(
      "语义小例",
      table(
        ["编号", "范围", "判据", "观测", "结果"],
        D.micro.map((x) =>
          tr([
            x.id,
            x.group,
            text(JSON.stringify(x.expected)),
            text(JSON.stringify(x.observed)),
            pill(x.pass ? "符合" : "差异", x.pass ? "pass" : "fail"),
          ]),
        ),
      ),
    )
  );
}
function show(id) {
  const ev = D.evidence[id];
  if (!ev) return;
  const x = ev.summary,
    a = ev.assessment,
    rule = D.design[x.scene + "-" + x.case];
  $("caseName").textContent =
    (x.label === "single" ? "S08 单件" : x.scene) +
    " · " +
    x.case +
    " · " +
    label(x.method);
  const report = (raw) =>
    "<pre>" + text(JSON.stringify(raw, null, 2)) + "</pre>";
  const details = Object.entries(a.units || {});
  let description = rule?.change;
  if (x.scope === "single")
    description =
      "仅用一件物料。" + (x.case === "O" ? "正常顺序加工。" : description);
  if (x.scope === "st-sort")
    description =
      "仅用第一盘 12 件物料。" + (x.case === "V2" ? "正常分拣。" : description);
  detail.innerHTML =
    box(
      names[x.scene],
      "<p>" +
        pill(D.verdicts[x.verdict], styles[x.verdict]) +
        "</p><p>" +
        text(description) +
        "</p>" +
        note(
          x.label === "single"
            ? "对应独立单件任务书。"
            : text(rule?.obligation || D.goals[x.scene]),
        ),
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
          : "") +
        (ev.extension
          ? "<details><summary>外部框架记录</summary>" +
            report(ev.extension) +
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
  if (!sections[page]) page = "overview";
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
      cost: costs,
      supplement: extras,
      audit: audits,
    }[page]() +
    '<p class="notice">结果适用于这批冻结的订单和仿真配置。每个方法与用例的三次重放只检验重复性。</p>';
  if (page === "matrix") initMatrix();
  window.scrollTo(0, 0);
}
document.addEventListener("click", (e) => {
  const target = e.target.closest("[data-e],[data-page]");
  if (!target) return;
  if (target.dataset.e) show(target.dataset.e);
  if (target.dataset.page) {
    location.hash = target.dataset.page;
    render(target.dataset.page);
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
