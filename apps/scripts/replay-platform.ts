/** Replay a platform-generated bundle in the real renderer-independent Jolt runtime. */
import { watchProgram, useJournal } from "@/services/runtimeJournal";
import type { SceneBundle } from "@/contracts/scene-package";
import {
  mkdirSync,
  readFileSync,
  writeFileSync,
  existsSync,
  readdirSync,
} from "node:fs";
import { createHash, randomUUID } from "node:crypto";
import { join, resolve, sep } from "node:path";
import { compileSceneRuntime } from "@/domain/runtime/compileSceneRuntime";
import { sceneBundleSchema } from "@/contracts/scene-package";
import { assembleSceneRuntime } from "@/runtime/assembly/SceneRuntimeAssembler";
import { compileTransferWorkcell } from "@/domain/runtime/compileTransferWorkcell";
import {
  assembleTransferWorkcell,
  type CellReading,
} from "@/runtime/assembly/TransferWorkcell";
import { createEmptyProject, instantiate } from "@/domain/catalog";
import { normalizeDeviceSpec } from "@/domain/normalizeDeviceSpec";
import type { SceneRuntimeProgram } from "@/runtime/engine/SceneRuntimeProgram";
import type { DeviceInstance } from "@/contracts/device";
import type { JobResult } from "@/contracts/jobs";

const root = resolve(process.env.AC_CASE_DIR ?? ".agentic/generation");
const overlay = process.env.AC_OVERLAY_DIR
  ? resolve(process.env.AC_OVERLAY_DIR)
  : undefined;
const output = process.env.AC_OUTPUT_DIR
  ? resolve(process.env.AC_OUTPUT_DIR)
  : undefined;
const read = (path: string) => JSON.parse(readFileSync(path, "utf8"));
const digest = (b: Buffer) => createHash("sha256").update(b).digest("hex");
function verified(path: string, expected: string) {
  const data = readFileSync(path);
  if (!expected || digest(data) !== expected)
    throw Error("资源摘要不一致 " + path);
  return data;
}
function cell(snapshot: { sceneId: string; instances: DeviceInstance[] }) {
  const project = createEmptyProject();
  project.id = snapshot.sceneId;
  const catalog = read("public/modles/index.json").entries as {
    specId: string;
    schemaUrl: string;
    schemaSha256: string;
    modelUrl: string;
    modelSha256: string;
  }[];
  for (const row of snapshot.instances) {
    const entry = catalog.find((e) => e.specId === row.specId);
    if (!entry) throw Error("型号未登记 " + row.specId);
    const def = normalizeDeviceSpec(
      JSON.parse(
        verified(
          join("public", entry.schemaUrl),
          entry.schemaSha256,
        ).toString(),
      ),
    );
    verified(join("public", entry.modelUrl), entry.modelSha256);
    if (!project.definitions.some((d) => d.specId === def.specId))
      project.definitions.push(def);
    project.instances.push({
      ...instantiate(def, project.instances.length),
      ...row,
    });
  }
  return project;
}
async function replay(folder: string, result: JobResult) {
  const runId = randomUUID(),
    compiled = result.compiled!,
    sourceHash = compiled.hash;
  verified(join(folder, "process.py"), sourceHash);
  const tree = JSON.parse(
    verified(join(folder, "tree.json"), compiled.treeHash).toString(),
  );
  const points = read(join(folder, "points.json"));
  if (
    JSON.stringify(points) !== JSON.stringify(result.points) ||
    points.candidate_sha256 !== compiled.pointsHash
  )
    throw Error("点表与运行包版本不匹配");
  let runtimeBundle: SceneBundle | undefined;
  let subjects: Map<string, number> | undefined;
  const goal = JSON.parse(
    verified(join(folder, "task-spec.json"), compiled.goalHash).toString(),
  );
  let program: SceneRuntimeProgram;
  let evidence: (() => unknown) | undefined;
  let identity: string;
  let expectedStop = false;
  if (compiled.kind === "transfer") {
    const project = cell(read(join(folder, "snapshot.json")));
    identity = project.id;
    const compiledCell = compileTransferWorkcell(
      project,
      compiled.selection!,
      tree.body,
    );
    const goalPoint = result.points!.bindings.placement_center_m as number[];
    if (
      !compiledCell.robot.placementCenter?.every(
        (v, i) => Math.abs(v - goalPoint[i]) < 0.001,
      )
    )
      throw Error("放料点与冻结点表不一致");
    program = await assembleTransferWorkcell(compiledCell, identity, runId);
  } else {
    const bundle = sceneBundleSchema.parse(
      JSON.parse(
        verified(
          join(folder, "scene.bundle.json"),
          compiled.bundleHash!,
        ).toString(),
      ),
    );
    const source = join(
      bundle.id.startsWith("W") ? "public/workcells" : "public/scene",
      bundle.id,
    );
    for (const [key, value] of Object.entries(bundle.source_hashes)) {
      if (!["task-spec.json", "process.py"].includes(key))
        verified(join(source, key), value);
    }
    const bytes = verified(
      join("public", decodeURIComponent(bundle.model_url)),
      bundle.model_sha256,
    );
    identity = bundle.id;
    if (
      bundle.source_hashes["process.py"] !== sourceHash ||
      bundle.source_hashes["task-spec.json"] !== compiled.goalHash
    )
      throw Error("运行包版本不一致");
    runtimeBundle = bundle;
    const compiledScene = compileSceneRuntime(
      bundle,
      Uint8Array.from(bytes).buffer,
      goal,
      "validation",
    );
    subjects = compiledScene.subjectIds;
    const built = await assembleSceneRuntime(identity, runId, compiledScene);
    program = built.program;
    if (
      "packagingEvidence" in built &&
      typeof built.packagingEvidence === "function"
    )
      evidence = built.packagingEvidence as () => unknown;
    expectedStop = process.env.AC_EXPECT_STOP === "1";
  }
  watchProgram(program, runtimeBundle, result, undefined, subjects);
  let overlap = 0,
    arrived = 0,
    held = 0,
    released = 0,
    settled = 0,
    lastHeld = false;

  const started = performance.now();
  program.start();
  for (let step = 1; step <= 400000 && program.needsStep(); step++) {
    program.advance(1 / 60);
    if (compiled.kind === "transfer") {
      const w = program.visualSnapshot().observations.samples["cell/state"]
        ?.value as CellReading | undefined;
      if (!w) continue;
      if (!arrived && w.atExit && w.supported) arrived = step;
      if (!held && w.held) held = step;
      if (w.held === false && lastHeld) released = step;
      lastHeld = w.held;
      if (released && w.targetSupported && w.stationary && !settled)
        settled = step;
    } else if (compiled.kind === "sort") {
      const samples = program.signals.snapshot(step).samples;
      if (
        samples[identity + "/R1/busy"]?.value === true &&
        samples[identity + "/R2/busy"]?.value === true
      )
        overlap++;
    }
  }
  const last = program.snapshot();
  const samples = last.observations.samples;
  const w = samples["world/state"]?.value as
    Record<string, unknown> | undefined;
  const proof: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(samples))
    if (k.endsWith("/state") && v.value && typeof v.value === "object") {
      const stats = Object.fromEntries(
        Object.entries(v.value).filter(
          ([key]) =>
            ![
              "bodies",
              "poses",
              "visuals",
              "robots",
              "joints",
              "stocks",
            ].includes(key),
        ),
      );
      proof[k] = stats;
    }
  if (evidence) proof.packaging = evidence();
  const receipts = w?.receipts as
    { kind: string; material?: string; pallet?: string }[] | undefined;
  let ok =
    last.status === "succeeded" &&
    Object.keys(last.process.resources).length === 0 &&
    !program.needsStep();
  if (compiled.kind === "transfer") {
    const value = samples["cell/state"].value as CellReading;
    ok =
      ok &&
      arrived > 0 &&
      held >= arrived &&
      released > held &&
      settled >= released &&
      value.targetSupported &&
      !value.held;
  }
  if (compiled.kind === "sort") {
    const items = goal.all.find(
      (g: { kind: string }) => g.kind === "category_deliveries",
    ).items;
    const deliveries = w?.deliveries as
      Record<string, { handler: string; target: string }> | undefined;
    ok =
      ok &&
      overlap > 0 &&
      items.every(
        (i: { material: string; target: string; handler: string }) =>
          deliveries?.[i.material]?.handler === i.handler &&
          deliveries?.[i.material]?.target === i.target,
      ) &&
      receipts?.filter((r) => r.kind === "material_delivered").length ===
        items.length;
  }
  if (expectedStop) ok = last.status !== "succeeded" && !program.needsStep();
  const journal = useJournal.getState().current!;
  if (
    !expectedStop &&
    (!journal.verified ||
      journal.runId !== runId ||
      journal.programHash !== sourceHash)
  )
    ok = false;
  const record = {
    runId,
    scene: identity,
    sourceHash,
    goalHash: compiled.goalHash,
    candidate: result.points?.candidate_sha256,
    verified: ok,
    status: last.status,
    ticks: last.tick,
    seconds: (performance.now() - started) / 1000,
    error: last.error,
    telemetry: {
      total: journal.total,
      delivered: journal.delivered,
      unit: journal.unit,
      verified: journal.verified,
      events: journal.events.length,
    },
    resources: last.process.resources,
    overlap,
    arrived,
    held,
    released,
    settled,
    activations: last.process.activations.slice(-8),
    proof,
  };
  if (!program.needsStep()) {
    if (last.status === "attention_required") program.discard();
    else program.dispose();
  }
  return record;
}
const cases = (process.env.AC_CASES?.split(",") ?? readdirSync(root)).sort();
let failed = 0;
for (const id of cases) {
  if (!/^[a-zA-Z0-9_-]+$/.test(id)) throw Error("Invalid case identifier");
  const group =
    overlay && existsSync(join(overlay, id, "result.json")) ? overlay : root;
  const folder = resolve(group, id);
  if (
    !folder.startsWith(group + sep) ||
    !existsSync(join(folder, "result.json"))
  ) {
    if (process.env.AC_CASES) {
      failed++;
      console.error(id, "missing result");
    }
    continue;
  }
  const out = output ? join(output, id) : folder;
  mkdirSync(out, { recursive: true });
  const result = read(join(folder, "result.json")) as JobResult;
  if (!result.compiled) {
    const expected =
      result.sceneId === "S06" &&
      result.error?.code === "TARGET_UNREACHABLE" &&
      result.error.material === "M04" &&
      result.error.stage === "points" &&
      !result.program &&
      !existsSync(join(folder, "process.py"));
    if (!expected) failed++;
    console.log(
      id,
      expected ? "expected block" : "missing program",
      result.status,
      result.error?.code,
    );
    continue;
  }
  try {
    const info = await replay(folder, result);
    const journal = useJournal.getState().current!;
    writeFileSync(
      join(out, "runtime.jsonl"),
      journal.events.map((r) => JSON.stringify(r)).join("\n") + "\n",
    );
    if (!journal.verified) console.log(id, "telemetry", info.telemetry);
    writeFileSync(join(out, "acceptance.json"), JSON.stringify(info, null, 2));
    if (!info.verified) failed++;
    console.log(
      id,
      info.status,
      info.ticks,
      info.seconds.toFixed(2) + "s",
      info.verified ? "PASS" : "FAIL",
      info.error ?? "",
    );
  } catch (error) {
    failed++;
    const msg = error instanceof Error ? error.message : String(error);
    writeFileSync(
      join(out, "acceptance.json"),
      JSON.stringify({ status: "error", verified: false, error: msg }),
    );
    console.error(id, "ERROR", msg.slice(0, 450));
  }
}
if (failed) process.exitCode = 1;
