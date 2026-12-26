// Usage: node build.mjs [--scene S08] [--out output] [--check]
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
import { createHash } from "node:crypto";
import { indexScene } from "./model.mjs";
import { diagram } from "./diagram.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const project = path.resolve(here, "../../..");
const published = path.join(project, "apps/public/scene");
const frozen = path.resolve(here, "../dataset/scenes");
const text = (p) => fs.readFileSync(p, "utf8").replace(/^\uFEFF/, "");
const json = (p) => JSON.parse(text(p));
const digest = (p) => createHash("sha256").update(fs.readFileSync(p)).digest("hex");
const check = (ok, message) => {
  if (!ok) throw Error(message);
};

export function loadScene(root, id, snapshot) {
  check(/^S[0-9]{2}$/.test(id), "场景编号应为 S01、S02 等");
  const dir = path.join(root, id);
  const bundleFile = path.join(dir, ".generated", "scene.bundle.json");
  const src = path.join(dir, "process.py");
  check(
    fs.existsSync(bundleFile),
    id + " 缺少 .generated/scene.bundle.json，请先运行现有场景编译器。",
  );
  const b = json(bundleFile),
    ir = b.process;
  check(
    b.id === id &&
      ir?.scene_id === id &&
      ir.schema_version === "ac-coordination-ir/0.4" &&
      ir.language === "ac-declarative/0.4" &&
      ir.body,
    id + " 场景标识或控制树版本不符",
  );
  const sourceHash = digest(src),
    bundleHash = digest(bundleFile);
  check(
    b.source_hashes?.["process.py"] === sourceHash,
    id + " 的工艺程序已修改，需用工作台重新编译。",
  );
  if (snapshot) {
    check(
      snapshot.bundle_sha256 === bundleHash &&
        snapshot.source_files["process.py"] === sourceHash &&
        digest(path.join(frozen, id, "process.py")) === sourceHash,
      id + " 与 test1 归档不符。如需查看另一套已编译场景，请显式指定 --root 和 --out。",
    );
  }
  const deviceTypes = Object.create(null);
  const contracts = new Map(b.devices.map((d) => [d.instance_id, d.contract]));
  const name = String(b.name || id).replace(new RegExp("^" + id + "[：:]\\s*"), "");
  const scene = {
    id,
    name,
    language: ir.language,
    schema: ir.schema_version,
    sourceHash,
    bundleHash,
    deviceTypes,
    body: ir.body,
    task: ir.task,
    source: text(src).replace(/\r\n?/g, "\n"),
  };
  const idx = indexScene(scene);
  const lines = scene.source.split("\n");
  const calls = idx.all.filter((n) => n.kind === "invoke");
  check(calls.length === b.calls.length, id + " 的动作总数与编译清单不符");
  for (const n of idx.all) {
    const pos = n.raw.source;
    check(
      pos?.file === "process.py" && Number.isInteger(pos.line) && lines[pos.line - 1]?.trim(),
      id + " / " + n.id + " 缺少有效的源码位置",
    );
  }
  for (const [i, n] of calls.entries()) {
    const d = n.raw.device.name,
      call = b.calls[i],
      contract = contracts.get(d);
    check(
      call.node === n.id && call.device === d && call.behavior === n.raw.behavior,
      id + " 的第 " + (i + 1) + " 个调用与编译清单不一致",
    );
    check(
      contract?.transport_behaviors?.some((x) => x.behavior_id === n.raw.behavior),
      id + " / " + n.id + " 未找到已声明的设备行为 " + n.label,
    );
    deviceTypes[d] = contract.device_type;
  }
  return idx;
}

// Escaping the opening angle bracket prevents DSL strings closing the JSON script tag.
export function offlineHTML(scenes) {
  const readSource = (f) => text(path.join(here, f)).replace(/\r\n?/g, "\n");
  const parts = {
    STYLE: readSource("style.css"),
    DATA: JSON.stringify(scenes).replaceAll("<", "\\u003c"),
    SCRIPT: ["model.mjs", "diagram.mjs", "viewer.js"].map(readSource).join("\n"),
  };
  return readSource("viewer.html").replace(/<!--(STYLE|DATA|SCRIPT)-->/g, (_, key) => parts[key]);
}

function main() {
  const { values } = parseArgs({
    options: {
      scene: { type: "string" },
      root: { type: "string" },
      out: { type: "string" },
      check: { type: "boolean" },
      help: { type: "boolean", short: "h" },
    },
  });
  if (values.help) {
    console.log(
      "node build.mjs [--scene S08] [--out 文件夹] [--check]\n" +
        "默认读取 18 个归档对应的发布包。--root 指定其他已编译场景根目录，必须另给 --out。",
    );
    return;
  }
  const root = values.root ? path.resolve(values.root) : published;
  const baseline = values.root ? null : json(path.join(frozen, "manifest.json"));
  if (values.root) check(values.out, "自定义 --root 时请指定独立的 --out 目录");
  const available = baseline
    ? baseline.map((row) => row.scene)
    : fs
        .readdirSync(root)
        .filter((n) => /^S\d\d$/.test(n))
        .sort();
  const ids = values.scene ? [values.scene.toUpperCase()] : available;
  check(
    ids.length && ids.every((id) => available.includes(id)),
    "未找到指定场景 " + (values.scene || root),
  );
  const out = values.out
    ? path.resolve(values.out)
    : path.join(here, "output", values.scene ? ids[0] : "");
  const graphs = ids.map((id) =>
    loadScene(
      root,
      id,
      baseline?.find((row) => row.scene === id),
    ),
  );
  const files = new Map(),
    summary = [];
  for (const g of graphs) {
    files.set("svg/" + g.scene.id + ".svg", diagram(g).svg + "\n");
    const { seq = 0, par = 0, repeat = 0, branch = 0, invoke = 0 } = g.counts;
    summary.push([
      g.scene.id,
      g.scene.name,
      g.levels,
      g.all.length,
      seq,
      par,
      repeat,
      branch,
      invoke,
      g.devices.size,
    ]);
  }
  files.set("index.html", offlineHTML(graphs.map((g) => g.scene)));
  const quote = (s) => '"' + String(s).replaceAll('"', '""') + '"';
  files.set(
    "summary.csv",
    "\uFEFFscene,name,levels,nodes,seq,par,repeat,branch,invoke,devices\n" +
      summary.map((row) => row.map((x, i) => (i === 1 ? quote(x) : x)).join(",")).join("\n") +
      "\n",
  );
  const wrong = [];
  for (const [name, data] of files) {
    const dest = path.join(out, name);
    if (fs.existsSync(dest) && fs.readFileSync(dest, "utf8") === data) continue;
    if (values.check) {
      wrong.push(name);
      continue;
    }
    fs.mkdirSync(path.dirname(dest), { recursive: true });
    fs.writeFileSync(dest, data, "utf8");
  }
  check(!wrong.length, "文件缺失或需重新生成：" + wrong.join(", "));
  const nodes = graphs.reduce((sum, g) => sum + g.all.length, 0);
  const actions = graphs.reduce((sum, g) => sum + (g.counts.invoke || 0), 0);
  console.log(
    (values.check ? "已校验" : "已生成") +
      " " +
      ids.length +
      " 个场景，" +
      nodes +
      " 个节点，" +
      actions +
      " 个静态调用。",
  );
  console.log(path.join(out, "index.html"));
}
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    main();
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  }
}
