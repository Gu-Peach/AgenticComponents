/** Replay the published reference program against its independent order for comparison. */
import { createHash } from "node:crypto";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { sceneBundleSchema } from "../../../../apps/src/contracts/scene-package";
import { compileSceneRuntime } from "../../../../apps/src/domain/runtime/compileSceneRuntime";
import { assembleSceneRuntime } from "../../../../apps/src/runtime/assembly/SceneRuntimeAssembler";

const [scene, output] = process.argv.slice(2);
if (!/^S(0[1-9]|1[0-8])$/.test(scene) || !output)
  throw new Error("Expected a scene ID and an output directory (run from apps)");
const source = resolve("public/scene", scene);
const bundle = sceneBundleSchema.parse(JSON.parse(readFileSync(join(source, ".generated/scene.bundle.json"), "utf8")));
const goal = JSON.parse(readFileSync(join(source, "task-spec.json"), "utf8"));
const raw = readFileSync(join("public", decodeURIComponent(bundle.model_url)));
if (bundle.id !== scene || goal.scene_id !== scene ||
    createHash("sha256").update(raw).digest("hex") !== bundle.model_sha256)
  throw new Error("Fixture identity mismatch");
const compiled = compileSceneRuntime(bundle, raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.byteLength) as ArrayBuffer,
  goal, "validation");
const { program } = await assembleSceneRuntime(scene, "test2-reference", compiled);
try {
  program.start();
  let ticks = 0;
  while (program.needsStep() && ticks < 500000) {
    program.advance(1 / 60);
    ticks++;
  }
  const state = program.snapshot();
  const report = {
    scene_id: scene, model_sha256: bundle.model_sha256, source_hashes: bundle.source_hashes,
    program: "published reference DSL", goal_id: goal.id ?? goal.scene_id,
    status: state.status, ticks: state.tick, error: state.error ?? null,
    expected_materials: goal.expected.material_count, expected_pallets: goal.expected.pallet_count,
    goal_succeeded: state.status === "succeeded",
  };
  mkdirSync(output, { recursive: true });
  writeFileSync(join(output, "reference-replay.json"), JSON.stringify(report, null, 2) + "\n");
  console.log(scene, report.status, report.ticks, report.error);
} finally {
  program.dispose();
}
