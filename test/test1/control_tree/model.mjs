// This module is shared by the batch renderer and the offline browser.
// Descend only through IR control edges. Expressions (including select) are data.
export const kinds = {
  seq: "顺序",
  par: "并行",
  repeat: "循环",
  branch: "分支",
  invoke: "行为调用",
  "with-control": "持续控制",
  delay: "延时",
  fail: "终止",
};

export function expression(e) {
  switch (e.kind) {
    case "literal":
      return JSON.stringify(e.value);
    case "ref":
      return e.name;
    case "field":
      return expression(e.base) + "." + e.field;
    case "list":
      return "[" + e.items.map(expression).join(", ") + "]";
    case "map":
      return "{" + fields(e.items).join(", ") + "}";
    case "add":
    case "sub":
      return (
        "(" + expression(e.left) + (e.kind === "add" ? " + " : " - ") + expression(e.right) + ")"
      );
    case "quantity":
      return e.args.map(valueText).join(" ");
    default:
      if (!Array.isArray(e.args)) throw Error("无法显示表达式 " + e.kind);
      return e.kind + "(" + [...e.args.map(expression), ...fields(e.kwargs)].join(", ") + ")";
  }
}
function fields(obj) {
  return Object.entries(obj || {}).map(([k, v]) => k + "=" + expression(v));
}
function valueText(e) {
  return e.kind === "literal" ? String(e.value) : expression(e);
}

// Partial evaluation only for finite data already in process.task.
// An unknown collection is left symbolic. Never substitute a loop's limit for its size.
function resolveData(e, env) {
  if (e.kind === "literal") return e.value;
  if (e.kind === "ref") return Object.hasOwn(env, e.name) ? env[e.name] : undefined;
  if (e.kind === "field") {
    const value = resolveData(e.base, env);
    return value != null && Object.hasOwn(value, e.field) ? value[e.field] : undefined;
  }
  if (e.kind === "select") {
    const input = resolveData(e.args[0], env);
    const conditions = Object.entries(e.kwargs).map(([k, v]) => [k, resolveData(v, env)]);
    if (!Array.isArray(input) || conditions.some(([, v]) => v === undefined)) return;
    return input.filter((row) => conditions.every(([k, v]) => row[k] === v));
  }
}

function repeatInfo(raw, scopes) {
  const counts = new Set(),
    next = [];
  for (const env of scopes) {
    if (raw.count) {
      const n = resolveData(raw.count, env);
      if (!Number.isSafeInteger(n) || n < 0) return { scopes: [] };
      counts.add(n);
      if (n) next.push(env);
    } else {
      const list = resolveData(raw.over, env);
      if (!Array.isArray(list) || list.length + next.length > 20000) return { scopes: [] };
      counts.add(list.length);
      for (const value of list) next.push({ ...env, [raw.bind]: value });
    }
  }
  return { scopes: next, times: [...counts].sort((a, b) => a - b) };
}

function childrenOf(raw) {
  const single = (body) => [{ body, edge: "" }];
  switch (raw.kind) {
    case "seq":
    case "par":
      if (
        !Array.isArray(raw.children) ||
        !raw.children.length ||
        (raw.kind === "par" && (raw.join !== "all" || raw.children.length < 2))
      )
        throw Error("控制关系无效 " + raw.id);
      return raw.children.map((body, i) => ({ body, edge: String(i + 1) }));
    case "repeat":
    case "with-control":
      return single(raw.body);
    case "branch":
      return [
        ...raw.cases.map((c) => ({ body: c.body, edge: expression(c.condition) })),
        { body: raw.otherwise, edge: "otherwise" },
      ];
    case "invoke":
    case "delay":
    case "fail":
      return [];
    default:
      throw Error("未识别的控制节点 " + raw.kind);
  }
}

function describe(raw, times) {
  const id = raw.id;
  switch (raw.kind) {
    case "seq":
      return ["顺序", id, "按编号依次执行，前一项成功后才能进入下一项。"];
    case "par":
      return ["并行 · 全部汇合", id, "各支路独立推进，全部成功后汇合。支路编号只标识书写位置。"];
    case "repeat": {
      const n = times?.length
        ? " × " + (times.length === 1 ? times[0] : times[0] + "–" + times.at(-1))
        : "";
      let scope = raw.over ? expression(raw.over) : expression(raw.count);
      if (raw.over?.kind === "select") scope = fields(raw.over.kwargs).join(", ");
      return [
        "循环" + n,
        scope,
        raw.over
          ? "按集合顺序逐项执行同一子树。次数按当前外层迭代计算。"
          : "按指定次数执行同一子树。",
      ];
    }
    case "branch":
      return [
        raw.mode === "exclusive" ? "互斥选择" : "有序选择",
        id,
        raw.mode === "exclusive"
          ? "至多一个条件成立，否则报告冲突。全部为假时进入默认分支。"
          : "选择第一个成立的条件，全部为假时进入默认分支。",
      ];
    case "delay":
      return ["延时", expression(raw.duration), "等待指定的仿真时长。"];
    case "fail":
      return ["终止", raw.code, "中止正常推进并报告错误。"];
    case "with-control":
      return [expression(raw.device) + "." + raw.control, id, "持续控制期间执行子树。"];
    case "invoke": {
      const angle = raw.arguments?.angleTag;
      return [
        expression(raw.device) + "." + raw.behavior,
        id + (angle ? "  ·  " + expression(angle) : ""),
        "",
      ];
    }
  }
}

export function parameters(raw) {
  const pairs = [];
  const field = (name, expr) => pairs.push([name, expression(expr)]);
  if (raw.kind === "invoke") {
    for (const [key, v] of Object.entries(raw.arguments)) field(key, v);
    if (raw.payload) {
      field("payload", raw.payload.args[0]);
      for (const [key, v] of Object.entries(raw.payload.kwargs)) field(key, v);
    }
  } else if (raw.kind === "repeat") {
    if (raw.count) field("count", raw.count);
    else {
      field("over", raw.over);
      pairs.push(["bind", raw.bind]);
      field("limit", raw.limit);
    }
  } else if (raw.kind === "branch") {
    pairs.push(["mode", raw.mode]);
    field("timeout", raw.timeout);
    raw.cases.forEach(({ condition }, i) => field("case " + (i + 1), condition));
  } else if (raw.kind === "par") pairs.push(["join", raw.join]);
  else if (raw.kind === "with-control") field("setpoints", raw.setpoints);
  else if (raw.kind === "delay") field("duration", raw.duration);
  else if (raw.kind === "fail") pairs.push(["code", raw.code]);
  return pairs;
}

// Stable identity = source step, never device.behaviour. start/end are leaf intervals.
// The intervals identify which actions belong to a focused subtree.
export function indexScene(scene) {
  const all = [],
    byId = new Map(),
    terminals = [],
    devices = new Set(),
    counts = {};
  function visit(raw, parent, edge, scopes) {
    if (!raw || typeof raw.id !== "string" || !raw.id || byId.has(raw.id))
      throw Error(scene.id + " 缺失或重复的工步标识 " + raw?.id);
    const depth = parent ? parent.depth + 1 : 0;
    const loop = raw.kind === "repeat" ? repeatInfo(raw, scopes) : { scopes };
    if (!Object.hasOwn(kinds, raw.kind)) throw Error("未识别的控制节点 " + raw.kind);
    const [label, sub, help] = describe(raw, loop.times);
    const node = {
      raw,
      parent,
      edge,
      depth,
      label,
      sub,
      help,
      kind: raw.kind,
      id: raw.id,
      start: terminals.length,
      index: all.length,
      times: loop.times,
    };
    byId.set(node.id, node);
    all.push(node);
    counts[node.kind] = (counts[node.kind] || 0) + 1;
    if (raw.kind === "invoke") devices.add(expression(raw.device));
    node.children = childrenOf(raw).map((c) => visit(c.body, node, c.edge, loop.scopes));
    if (!node.children.length) terminals.push(node);
    node.end = terminals.length;
    return node;
  }
  const root = visit(scene.body, null, "", [{ task: scene.task }]);
  return {
    scene,
    root,
    all,
    byId,
    counts,
    terminals,
    devices,
    levels: 1 + Math.max(...all.map((n) => n.depth)),
  };
}

export function pathOf(node) {
  const path = [];
  for (let n = node; n; n = n.parent) path.unshift(n);
  return path;
}
