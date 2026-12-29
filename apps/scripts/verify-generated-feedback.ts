/** Offline fault trials for the same generated programs. No injection hooks in the server or UI. */
import { createHash, randomUUID } from "node:crypto";
import { join, resolve } from "node:path";
import { readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { TableIndexAdapter } from "@/devices/rotary_table/behavior";
import { compileSceneRuntime } from "@/domain/runtime/compileSceneRuntime";
import { sceneBundleSchema } from "@/contracts/scene-package";
import type { JobResult } from "@/contracts/jobs";
import type { ActionFeedback } from "@/contracts/scheduler";
import { assembleSceneRuntime } from "@/runtime/assembly/SceneRuntimeAssembler";
import type { CellState } from "@/runtime/assembly/IndexedProcessingRuntimeAssembler";
import { watchProgram, useJournal } from "@/services/runtimeJournal";

const root = resolve(
  process.env.AC_CASE_DIR ?? ".agentic/evaluation/verified/llm",
);
const variants = [
  "nominal",
  "delay-6-ticks",
  "no-acceptance",
  "previous-run",
  "wrong-request",
  "no-stop-confirmation",
] as const;
type Variant = (typeof variants)[number];
function verify(bytes: Buffer, hash?: string) {
  if (!hash || createHash("sha256").update(bytes).digest("hex") !== hash)
    throw Error("Source digest mismatch");
  return bytes;
}
const load = (file: string, hash: string) =>
  JSON.parse(verify(readFileSync(file), hash).toString());
async function trial(id: string, variant: Variant) {
  const folder = join(root, id);
  const result: JobResult = JSON.parse(
    readFileSync(join(folder, "result.json"), "utf8"),
  );
  const programInfo = result.program!,
    compiled = result.compiled!;
  const bundle = sceneBundleSchema.parse(
    load(join(folder, "scene.bundle.json"), compiled.bundleHash!),
  );
  const goal = load(join(folder, "task-spec.json"), compiled.goalHash);
  verify(readFileSync(join(folder, "process.py")), compiled.hash);
  if (
    bundle.id !== id ||
    programInfo.hash !== compiled.hash ||
    bundle.source_hashes["process.py"] !== compiled.hash ||
    compiled.pointsHash !== result.points?.candidate_sha256 ||
    bundle.source_hashes["task-spec.json"] !== compiled.goalHash
  )
    throw Error("Inconsistent program");
  const bytes = verify(
    readFileSync(join("public", decodeURIComponent(bundle.model_url))),
    bundle.model_sha256,
  );
  const config = compileSceneRuntime(
    bundle,
    Uint8Array.from(bytes).buffer,
    goal,
    "validation",
  );
  const runId = randomUUID();
  const original = TableIndexAdapter.prototype.drainFeedback;
  let clock = 0,
    changed = 0;
  const queue: { at: number; event: ActionFeedback }[] = [];
  TableIndexAdapter.prototype.drainFeedback = function () {
    const delivered: ActionFeedback[] = [];
    while (queue.length && queue[0].at <= clock)
      delivered.push(queue.shift()!.event);
    for (const event of original.call(this)) {
      if (
        variant === "no-stop-confirmation" ||
        (variant === "no-acceptance" && event.status !== "stopped")
      ) {
        changed++;
        continue;
      }
      if (variant === "delay-6-ticks" && event.status === "accepted") {
        queue.push({ at: clock + 6, event });
        changed++;
        continue;
      }
      if (variant === "previous-run" && event.status === "succeeded") {
        delivered.push({ ...event, runId: "previous-run" });
        changed++;
        continue;
      }
      if (variant === "wrong-request" && event.status === "succeeded") {
        delivered.push({ ...event, requestId: "previous-" + event.requestId });
        changed++;
        continue;
      }
      delivered.push(event);
    }
    return delivered;
  };
  try {
    const { program } = await assembleSceneRuntime(id, runId, config);
    watchProgram(program, bundle, result, undefined, config.subjectIds);
    program.start();
    for (clock = 1; clock < 22000 && program.needsStep(); clock++)
      program.advance(1 / 60);
    const last = program.snapshot(),
      log = useJournal.getState().current!;
    const current = last.observations.samples["indexing/state"]
      .value as CellState;
    const parts = current.delivered.map((item) => item.material);
    const expected: string[] = goal.expected.material_ids;
    const requests = log.events.filter(
      (e) => e.type === "submit" && e.behavior === "process_material",
    ).length;
    const finalStage =
      variant === "no-stop-confirmation"
        ? "attention_required"
        : ["nominal", "delay-6-ticks"].includes(variant)
          ? "succeeded"
          : "failed";
    let locked = false;
    if (finalStage !== "succeeded")
      try {
        program.start();
      } catch {
        locked = true;
      }
    const end = Object.keys(last.process.resources);
    const pass =
      last.status === finalStage &&
      !program.needsStep() &&
      (variant === "nominal" || changed > 0) &&
      (finalStage === "succeeded"
        ? log.verified &&
          requests === expected.length &&
          end.length === 0 &&
          JSON.stringify(parts) === JSON.stringify(expected)
        : !log.verified &&
          !!log.fault &&
          locked &&
          !requests &&
          !parts.length &&
          (finalStage === "attention_required" || end.length === 0));
    const row = {
      id,
      variant,
      runId,
      tick: last.tick,
      source: compiled.hash,
      points: compiled.pointsHash,
      task: compiled.goalHash,
      changed,
      status: last.status,
      expected: finalStage,
      successorRequests: requests,
      delivered: parts,
      resourceKeys: end,
      blockedRestart: locked,
      retainedForReview: false,
      incident: log.fault,
      passed: !!pass,
    };
    if (!program.needsStep()) {
      if (last.status === "attention_required") {
        // A missing stop acknowledgement must never be treated as permission to dispose.
        // The isolated CLI process retains the unconfirmed world until it exits.
        row.retainedForReview = true;
      } else program.dispose();
    }
    return row;
  } finally {
    TableIndexAdapter.prototype.drainFeedback = original;
  }
}
const rows = [];
for (const id of ["S08", "W02"])
  for (const variant of variants) {
    const r = await trial(id, variant);
    rows.push(r);
    console.log(
      id,
      variant,
      r.status,
      r.tick,
      r.changed,
      r.delivered.length,
      r.passed ? "OK" : "FAIL",
    );
  }
const output = resolve(".agentic/evidence");
mkdirSync(output, { recursive: true });
writeFileSync(
  join(output, "generated-feedback.json"),
  JSON.stringify({ schema: "generated-feedback/1", rows }, null, 2),
);
if (rows.some((r) => !r.passed)) process.exitCode = 1;
