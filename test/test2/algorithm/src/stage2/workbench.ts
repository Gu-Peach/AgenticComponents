/** 隔离回放执行器。候选冻结后才读取发布程序和验收任务书；不将运行结果返回搜索器。 */
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync, existsSync, renameSync } from "node:fs";
import { resolve, join } from "node:path";
import { performance } from "node:perf_hooks";
import { sceneBundleSchema } from "../../../../../apps/src/contracts/scene-package";
import { compileSceneRuntime } from "../../../../../apps/src/domain/runtime/compileSceneRuntime";
import { assembleSceneRuntime } from "../../../../../apps/src/runtime/assembly/SceneRuntimeAssembler";
import { inject, compiledBindings } from "./injection";

type Row = Record<string, any>;
const digest = (value: string | Buffer) =>
  createHash("sha256").update(value).digest("hex");
const read = (p: string) => JSON.parse(readFileSync(p, "utf8"));
function store(path: string, content: unknown) {
  const temp = path + ".part";
  writeFileSync(temp, JSON.stringify(content) + "\n");
  renameSync(temp, path);
}
function summary(values: Row) {
  // 逐拍证据仅留关联观测，终态另存完整的接收、分组、库存和交付回执。
  const out: Row = {};
  for (const [k, x] of Object.entries(values)) {
    if (k === "bodies" || k === "tick" || k === "time" || k === "transforms")
      continue;
    if (Array.isArray(x) && x.length > 3)
      out[k] = { count: x.length, last: x.at(-1) };
    else if (typeof x !== "object" || !x || JSON.stringify(x).length < 520)
      out[k] = x;
  }
  return out;
}
function frame(program: any, tick: number, full = false) {
  const obs = program.visualSnapshot().observations.samples;
  const result: Row = {};
  for (const [key, entry] of Object.entries<Row>(obs)) {
    const item = entry.value;
    if (!item || typeof item !== "object") continue;
    if (
      key === "world/state" ||
      key.endsWith("/state") ||
      key.endsWith("/robot_state") ||
      key.endsWith("/arm_state") ||
      key.endsWith("/axis_state") ||
      key.endsWith("/transport") ||
      key.endsWith("/loads")
    ) {
      result[key] = full ? item : summary(item);
      if (!full && item.bodies) {
        const poses: Row = {};
        for (const [id, body] of Object.entries<Row>(item.bodies)) {
          if (body.active && body.pose && !id.endsWith("/surface"))
            poses[id] = {
              p: body.pose.position,
              r: body.pose.rotation,
              v: body.pose.velocity,
              held: body.heldBy,
            };
        }
        result[key].activePoses = poses;
      }
    }
  }
  return { tick, samples: result, keys: full ? Object.keys(obs) : undefined };
}

async function run(folder: string) {
  const path = (file: string) => join(folder, file);
  const input = path("request.json");
  const q = read(input);
  const id = q.scene;
  if (existsSync(path("replay.json"))) {
    const archived = read(path("replay.json"));
    if (archived.request_sha256 !== digest(readFileSync(input)))
      throw Error("拒绝覆盖不同指纹的既有回放");
    return;
  }
  if (!/^S(0[1-9]|1[0-8])$/.test(id)) throw Error("场景编号错误");
  const started = performance.now();
  const report: Row = {
    scene: id,
    candidate_sha256: q.candidate_sha256,
    request_sha256: digest(readFileSync(input)),
    input_hashes: q.input_hashes,
    profile: "workbench",
    status: "not_started",
    ticks: 0,
    geometry_feasible: q.geometry_feasible,
    dt_s: 1 / 60,
    validation_only: !q.geometry_feasible,
  };
  let program: any;
  let phase = "verify";
  const actions: Row[] = [];
  const checkpoints: Row[] = [];
  const links = new Map<string, Row>();
  let ticks = 0;
  try {
    for (const [name, hash] of Object.entries(q.frozen_files)) {
      if (digest(readFileSync(path(name))) !== hash)
        throw Error("候选冻结后被修改 " + name);
    }
    const src = resolve("public/scene", id);
    const source = join(src, ".generated/scene.bundle.json");
    const goalPath = join(src, "task-spec.json");
    const bundle = sceneBundleSchema.parse(read(source));
    const goal = read(goalPath);
    const raw = readFileSync(
      join("public", decodeURIComponent(bundle.model_url)),
    );
    if (
      bundle.id !== id ||
      goal.scene_id !== id ||
      digest(raw) !== bundle.model_sha256 ||
      q.input_hashes.model !== bundle.model_sha256
    )
      throw Error("模型或任务书版本错误");
    report.bundle_sha256 = digest(readFileSync(source));
    report.goal_sha256 = digest(readFileSync(goalPath));
    report.reference_program_sha256 = digest(JSON.stringify(bundle.process));
    report.expected = goal.expected;
    phase = "inject";
    const audit = inject(bundle, q);
    report.injection = audit;
    report.program_sha256 = digest(JSON.stringify(bundle.process));
    phase = "compile";
    const compiled = compileSceneRuntime(
      bundle,
      raw.buffer.slice(
        raw.byteOffset,
        raw.byteOffset + raw.byteLength,
      ) as ArrayBuffer,
      goal,
      "validation",
    );
    compiledBindings(compiled, q, audit);
    report.binding_verified = true;
    phase = "assemble";
    const assembled: any = await assembleSceneRuntime(
      id,
      "geometry-" + q.candidate_sha256.slice(0, 16),
      compiled,
    );
    program = assembled.program;
    const original = program.scheduler.advance.bind(program.scheduler);
    program.scheduler.advance = (...args: any[]) => {
      const effects = original(...args);
      for (const item of effects) {
        const r = item.request;
        if (item.kind === "submit") {
          const record = { tick: ticks, ...r };
          actions.push(record);
          links.set(r.requestId, record);
        }
      }
      return effects;
    };
    phase = "execute";
    program.start();
    while (program.needsStep() && ticks < 500000) {
      program.advance(1 / 60);
      ticks++;
      let changed = false;
      for (const f of program.feedback) {
        const row = links.get(f.requestId);
        if (!row) continue;
        if (f.status === "accepted") row.accepted = ticks;
        else if (row.status === "succeeded" && f.status === "stopped")
          row.stopped = ticks;
        else {
          row.status = f.status;
          row.end = ticks;
          row.reason = f.reason;
          changed = true;
        }
      }
      if (changed) checkpoints.push(frame(program, ticks));
    }
    const s = program.snapshot();
    report.ticks = ticks;
    report.status = s.status;
    report.error = s.error ?? null;
    report.goal_succeeded = s.status === "succeeded";
    report.last_phase = phase;
    const last = frame(program, ticks, true);
    if (assembled.packagingEvidence)
      last.samples.packaging = assembled.packagingEvidence();
    store(path("receipts.json"), last);
    report.receipt_keys = last.keys;
    report.final_state = Object.fromEntries(
      Object.entries(last.samples).map(([k, v]) => [k, summary(v as Row)]),
    );
  } catch (err) {
    report.status = phase + "_error";
    report.last_phase = phase;
    report.error = err instanceof Error ? err.message : String(err);
    report.stack =
      err instanceof Error ? err.stack?.split("\n").slice(0, 5) : undefined;
    report.ticks = ticks;
    report.goal_succeeded = false;
  } finally {
    // 异常终态先保存证据。仅对引擎确认停稳的失败世界调用 discard，禁止把未停稳当作有序退出。
    if (program) {
      try {
        if (program.needsStep()) {
          program.stop();
          for (let i = 0; i < 1200 && program.needsStep(); i++)
            program.advance(1 / 60);
        }
        if (report.status === "attention_required") program.discard();
        else program.dispose();
        report.cleanup = "closed";
      } catch (err) {
        report.cleanup = err instanceof Error ? err.message : String(err);
      }
    }
    report.actions = actions.length;
    report.completed = actions.filter((r) => r.status === "succeeded").length;
    report.measured_frames = checkpoints.length;
    report.wall_seconds = (performance.now() - started) / 1000;
    store(path("actions.json"), actions);
    store(path("observations.json"), checkpoints);
    report.artifact_sha256 = Object.fromEntries(
      ["actions.json", "observations.json", "receipts.json"]
        .filter((file) => existsSync(path(file)))
        .map((file) => [file, digest(readFileSync(path(file)))]),
    );
    store(path("replay.json"), report);
    console.log(
      id,
      report.status,
      report.ticks,
      report.completed + "/" + report.actions,
      report.wall_seconds.toFixed(2),
      report.error ?? "",
    );
  }
}
const queue = read(process.argv[2]);
for (const dir of queue) await run(dir);
