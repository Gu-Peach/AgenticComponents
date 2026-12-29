import { expect, it, vi } from "vitest";
import { compileSceneRuntime } from "@/domain/runtime/compileSceneRuntime";
import { assembleSceneRuntime } from "@/runtime/assembly/SceneRuntimeAssembler";
import { TableIndexAdapter } from "@/devices/rotary_table/behavior";
import { sceneFixture } from "./fixtures";
import { watchProgram, useJournal } from "@/services/runtimeJournal";
import { useWorkspace } from "@/stores/workspace";
import type { CellState } from "@/runtime/assembly/IndexedProcessingRuntimeAssembler";

it("a missing T1 acceptance times out and the workshop must not release welding", async () => {
  useWorkspace.getState().initialize();
  const { bundle, bytes, goal } = sceneFixture("S08");
  const compiled = compileSceneRuntime(bundle, bytes, goal, "validation");
  const drain = TableIndexAdapter.prototype.drainFeedback;
  const failure = vi
    .spyOn(TableIndexAdapter.prototype, "drainFeedback")
    .mockImplementation(function (this: TableIndexAdapter) {
      return drain
        .call(this)
        .filter((r) => r.status === "stopped" || r.status === "failed");
    });
  try {
    const { program } = await assembleSceneRuntime(
      "S08-incident",
      "injection-1",
      compiled,
    );
    watchProgram(program, bundle);
    program.start();
    for (let i = 0; i < 6500 && program.needsStep(); ++i)
      program.advance(1 / 60);
    const snapshot = program.snapshot();
    const run = useJournal.getState().current!;
    expect(snapshot.status).toBe("failed");
    expect(snapshot.error).toMatch(/Deadline exceeded.*index_to_robot/);
    expect(run.fault).toMatchObject({
      actor: "T1",
      node: "index_to_robot",
      level: "error",
      material: "M01",
    });
    expect(run.events.some((e) => e.behavior === "process_material")).toBe(
      false,
    );
    expect(
      (snapshot.observations.samples["indexing/state"].value as CellState)
        .delivered,
    ).toEqual([]);
    expect(snapshot.process.resources).toEqual({});
    expect(run.verified).toBe(false);
    program.dispose();
  } finally {
    failure.mockRestore();
  }
}, 60000);
