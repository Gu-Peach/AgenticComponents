import { expect, it } from "vitest";
import { writeFileSync } from "node:fs";
import { compileSceneRuntime } from "../../src/domain/runtime/compileSceneRuntime";
import { assembleSceneRuntime } from "../../src/runtime/assembly/SceneRuntimeAssembler";
import {
  unloadingSlotExposed,
  type SceneConditionWorld,
} from "../../src/runtime/assembly/SceneConditionBindings";
import { sceneFixture } from "./fixtures";

it("unloads the upper twelve parts, the cover and the lower twelve before the pallet exits", async () => {
  const { bundle, bytes, goal } = sceneFixture("S04");
  const compiled = compileSceneRuntime(bundle, bytes, goal, "validation");
  const { program } = await assembleSceneRuntime(
    "s04-test",
    "s04-run",
    compiled,
  );
  try {
    program.start();
    let last = program.snapshot();
    const initial = last.observations.samples["world/state"]
      .value as SceneConditionWorld;
    expect(
      unloadingSlotExposed(compiled, initial, "P01", "P01.A01", "M01_01"),
    ).toBe(true);
    expect(
      unloadingSlotExposed(compiled, initial, "P01", "P01.cover01", "M01_13"),
    ).toBe(false);
    expect(
      unloadingSlotExposed(compiled, initial, "P01", "P01.B01", "M01_14"),
    ).toBe(false);
    while (last.tick < 90000 && program.needsStep())
      last = program.step(1 / 60);
    const world = last.observations.samples["world/state"]
      .value as SceneConditionWorld;
    expect(
      last.status,
      JSON.stringify({
        tick: last.tick,
        error: last.error,
        steps: last.process.activations.slice(-6),
        receipts: world.receipts.slice(-2),
      }),
    ).toBe("succeeded");
    const delivered = world.receipts.filter(
      (r) => r.kind === "material_delivered",
    );
    const expectedHandlers = [
      ...Array(12).fill("R1"),
      "R2",
      ...Array(12).fill("R3"),
    ];
    expect(delivered.map((r) => world.deliveries[r.subjectId].handler)).toEqual(
      expectedHandlers,
    );
    expect(delivered.map((r) => r.subjectId).sort()).toEqual(
      [...compiled.goals.material_ids].sort(),
    );
    for (const d of compiled.goals.deliveries)
      expect(world.deliveries[d.material]).toMatchObject({
        handler: d.handler,
        target: d.target,
      });
    expect(world.receipts.at(-1)).toMatchObject({
      kind: "carrier_departed",
      subjectId: "P01",
    });
    expect(last.process.resources).toEqual({});
    if (process.env.AC_SCENE_REPORT) {
      writeFileSync(
        process.env.AC_SCENE_REPORT,
        JSON.stringify(
          {
            scene: bundle.id,
            model_sha256: bundle.model_sha256,
            source_hashes: bundle.source_hashes,
            status: last.status,
            ticks: last.tick,
            receipts: world.receipts,
            deliveries: world.deliveries,
          },
          null,
          2,
        ) + "\n",
      );
    }
  } finally {
    program.dispose();
  }
}, 300000);
