import { expect, it } from "vitest";
import { writeFileSync } from "node:fs";
import { sceneFixture } from "./fixtures";
import { compileSceneRuntime } from "../../src/domain/runtime/compileSceneRuntime";
import { assembleLayerPackaging } from "../../src/runtime/assembly/LayerPackagingRuntime";
it("delivers eight wrapped pallets with alternating four-box picks and physical separator sheets", async () => {
  const { bundle, bytes, goal } = sceneFixture("S16"),
    c = compileSceneRuntime(bundle, bytes, goal, "validation");
  const { program, packagingEvidence } = await assembleLayerPackaging(
    "line",
    "batch",
    c,
  );
  program.start();
  let ticks = 0;
  while (program.needsStep() && ticks++ < 220000) program.advance(1 / 60);
  const snap = program.snapshot(),
    proof = packagingEvidence();
  expect(
    snap.status,
    JSON.stringify({
      tick: snap.tick,
      error: snap.error,
      active: snap.process.activations
        .filter((a) => !["pending", "succeeded"].includes(a.state))
        .slice(-4),
      picks: proof.groups.length,
      delivered: proof.delivered,
    }),
  ).toBe("succeeded");
  expect(proof.delivered).toEqual(goal.expected.pallet_ids);
  expect(proof.stopContact).toBe(true);
  expect(proof.routes.map((r) => r.group)).toEqual([
    "stack",
    ...goal.expected.pallet_ids,
  ]);
  expect(proof.wrapDegrees).toEqual(Array(8).fill(360));
  for (const lane of c.layerPackaging!.sides) {
    const boxes = proof.feeds[lane.source];
    expect(new Set(boxes.map((box) => box.id)).size).toBe(192);
    expect(boxes.map((box) => box.buffer)).toEqual(
      Array.from({ length: 192 }, (_, i) => lane.buffers[i % 2]),
    );
  }
  expect(new Set(proof.groups.flatMap((r) => r.members))).toEqual(
    new Set(goal.expected.material_ids),
  );
  for (const p of c.layerPackaging!.plans) {
    const groups = proof.groups.filter((g) => g.pallet === p.id);
    expect(groups.map((g) => g.members.length)).toEqual([
      4, 4, 4, 4, 1, 4, 4, 4, 4, 1, 4, 4, 4, 4,
    ]);
    expect(
      groups.filter((g) => g.members.length === 4).map((g) => g.source),
    ).toEqual(
      Array.from(
        { length: 12 },
        (_, i) => c.layerPackaging!.sides[p.lane].buffers[i % 2] + ".pick",
      ),
    );
  }
  if (process.env.AC_PACKAGING_REPORT)
    writeFileSync(
      process.env.AC_PACKAGING_REPORT,
      JSON.stringify(
        {
          model_sha256: bundle.model_sha256,
          source_hashes: bundle.source_hashes,
          ticks: snap.tick,
          status: snap.status,
          ...proof,
        },
        null,
        2,
      ) + "\n",
    );
  program.dispose();
}, 360000);

it("keeps the pallet stack on the forklift after a loaded stop", async () => {
  const { bundle, bytes, goal } = sceneFixture("S16"),
    c = compileSceneRuntime(bundle, bytes, goal, "validation");
  const { program, packagingEvidence } = await assembleLayerPackaging(
    "line",
    "stop",
    c,
  );
  program.start();
  const state = () =>
    program.visualSnapshot().observations.samples["world/state"].value as {
      held?: string;
      bodies: Record<string, { pose: { position: number[] } }>;
    };
  for (let i = 0; i < 3000 && program.needsStep(); i++) {
    program.advance(1 / 60);
    if (
      state().held === "stack" &&
      state().bodies["Fork/body"].pose.position[2] > 0.3
    )
      break;
  }
  expect(state().held).toBe("stack");
  const held = state().bodies["P08/body"].pose.position;
  program.stop();
  for (let i = 0; i < 300 && program.needsStep(); i++) program.advance(1 / 60);
  expect(program.snapshot().status).toBe("cancelled");
  expect(state().held).toBe("stack");
  expect(state().bodies["P08/body"].pose.position).toEqual(held);
  expect(packagingEvidence().delivered).toEqual([]);
  program.dispose();
}, 60000);
