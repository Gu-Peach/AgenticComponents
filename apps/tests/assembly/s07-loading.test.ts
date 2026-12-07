import { writeFileSync } from "node:fs";
import { expect, it } from "vitest";
import { compileSceneRuntime } from "../../src/domain/runtime/compileSceneRuntime";
import { assembleSceneRuntime } from "../../src/runtime/assembly/SceneRuntimeAssembler";
import type { SceneConditionWorld } from "../../src/runtime/assembly/SceneConditionBindings";
import { sceneFixture } from "./fixtures";

it("docks the empty pallet, loads nine distinct blocks at rest and hands off the full pallet", async () => {
  const { bundle, bytes, goal } = sceneFixture("S07");
  const compiled = compileSceneRuntime(bundle, bytes, goal, "validation");
  const { program } = await assembleSceneRuntime(
    "s07-cell",
    "s07-run",
    compiled,
  );
  try {
    let snap = program.snapshot();
    const world = () =>
      snap.observations.samples["world/state"].value as SceneConditionWorld;
    expect(world().bodies["P01/body"].supports).toContain("F2/surface");
    expect(world().bodies["M01_01/body"].supports).toContain("F1/surface");
    expect(world().loading?.slots).toEqual({});
    const station = compiled.devices.get("C3")!.locations["C3.load"].position;
    const placements: { material: string; slot: string; tick: number }[] = [];
    const pickups = new Map<string, number>();
    let dockedTick = 0,
      maxDockError = 0,
      maxPalletSpeed = 0;
    program.start();
    while (snap.tick < 60000 && program.needsStep()) {
      snap = program.step(1 / 60);
      if (
        !dockedTick &&
        snap.process.activations.some(
          (a) => a.node === "dock_empty_pallet" && a.state === "succeeded",
        )
      )
        dockedTick = snap.tick;
      const w = world();
      for (const material of compiled.goals.material_ids) {
        if (w.bodies[material + "/body"].held && !pickups.has(material))
          pickups.set(material, snap.tick);
      }
      if (Object.keys(w.deliveries).length > placements.length) {
        const material = goal.expected.material_ids[placements.length];
        const slot = "P01.slot" + (placements.length + 1);
        expect(w.loading?.slots[slot]).toBe(material);
        expect(w.deliveries[material]).toEqual({
          handler: "R1",
          receiver: "P01",
          target: slot,
        });
        placements.push({ material, slot, tick: snap.tick });
      }
      if (dockedTick && placements.length < 9) {
        const pose = w.bodies["P01/body"].pose!;
        maxDockError = Math.max(
          maxDockError,
          Math.hypot(
            pose.position[0] - station[0],
            pose.position[2] - station[2],
          ),
        );
        maxPalletSpeed = Math.max(maxPalletSpeed, Math.hypot(...pose.velocity));
      }
    }
    const w = world();
    expect(
      snap.status,
      JSON.stringify({
        tick: snap.tick,
        error: snap.error,
        steps: snap.process.activations.slice(-5),
        receipts: w.receipts.slice(-2),
      }),
    ).toBe("succeeded");
    expect(placements).toHaveLength(9);
    expect([...pickups.keys()]).toEqual(goal.expected.material_ids);
    expect(dockedTick).toBeGreaterThan(0);
    for (const p of placements) {
      const pickupTick = pickups.get(p.material)!;
      expect(dockedTick).toBeLessThan(pickupTick);
      expect(pickupTick).toBeLessThan(p.tick);
    }
    expect(maxDockError).toBeLessThan(0.025);
    expect(maxPalletSpeed).toBeLessThan(0.03);
    const departure = w.receipts.filter((r) => r.kind === "carrier_departed");
    expect(departure).toHaveLength(1);
    expect(departure[0].subjectId).toBe("P01");
    expect(departure[0].bodyIds).toEqual([
      "P01/body",
      ...placements.map((p) => p.material + "/body"),
    ]);
    expect(departure[0].tick).toBeGreaterThan(placements[8].tick);
    expect(snap.process.resources).toEqual({});
    if (process.env.AC_S07_REPORT)
      writeFileSync(
        process.env.AC_S07_REPORT,
        JSON.stringify(
          {
            scene: bundle.id,
            model_sha256: bundle.model_sha256,
            source_hashes: bundle.source_hashes,
            status: snap.status,
            ticks: snap.tick,
            docked_tick: dockedTick,
            max_docked_horizontal_error_m: maxDockError,
            max_docked_speed_mps: maxPalletSpeed,
            placements: placements.map((p) => ({
              ...p,
              pickup_tick: pickups.get(p.material),
            })),
            receipts: w.receipts,
          },
          null,
          2,
        ) + "\n",
      );
  } finally {
    program.dispose();
  }
}, 180000);
