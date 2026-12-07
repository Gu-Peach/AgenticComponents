import { writeFileSync } from "node:fs";
import { expect, it } from "vitest";
import { Quaternion, Vector3 } from "three";
import {
  sceneGraspFrames,
  worldGraspFrame,
} from "../../src/domain/runtime/materialGraspFrames";
import { compileSceneRuntime } from "../../src/domain/runtime/compileSceneRuntime";
import { assembleSceneRuntime } from "../../src/runtime/assembly/SceneRuntimeAssembler";
import type { SceneConditionWorld } from "../../src/runtime/assembly/SceneConditionBindings";
import { sceneFixture } from "./fixtures";

it("picks every original piston once, conveys it to the receiver and leaves the empty bin in place", async () => {
  const { bundle, bytes, goal } = sceneFixture("S10");
  const c = compileSceneRuntime(bundle, bytes, goal, "validation");
  const { program } = await assembleSceneRuntime("s10-cell", "s10-run", c);
  try {
    let s = program.snapshot();
    const world = () =>
      s.observations.samples["world/state"].value as SceneConditionWorld;
    const bin = "P01/body",
      start = world().bodies[bin].pose!;
    const rows = goal.expected.material_ids.map((material: string) => ({
      material,
      node: (
        bundle.devices.find((d) => d.instance_id === material)!.node_binding
          .root as { name: string }
      ).name,
      picked: 0,
      placed: 0,
      delivered: 0,
      grip_error_m: 0,
      placement_angle_deg: 0,
    })) as {
      material: string;
      node: string;
      picked: number;
      placed: number;
      delivered: number;
      grip_error_m: number;
      placement_angle_deg: number;
    }[];
    expect(new Set(rows.map((r) => r.node))).toEqual(
      new Set(
        bundle.nodes
          .filter((n) => /BINPICK.piston.*#\d+/.test(n.name))
          .map((n) => n.name),
      ),
    );
    expect(rows.length).toBe(12);
    for (const row of rows)
      expect(world().bodies[row.material + "/body"].supports).toContain(bin);
    program.start();
    let previous: string | undefined;
    while (s.tick < 85000 && program.needsStep()) {
      s = program.step(1 / 60);
      const w = world();
      const held = rows.find((r) => w.bodies[r.material + "/body"].held);
      if (held && held.material !== previous) {
        expect(held.picked).toBe(0);
        held.picked = s.tick;
        const wrist = w.bodies["R1/tool"].pose!;
        const lip = new Vector3(0, 0, 0.025)
          .applyQuaternion(new Quaternion(...wrist.rotation))
          .add(new Vector3(...wrist.position));
        const actual = worldGraspFrame(
          sceneGraspFrames(c.devices.get(held.material)!),
          "grip",
          w.bodies[held.material + "/body"].pose!,
          0,
        );
        held.grip_error_m = lip.distanceTo(actual.contact);
      }
      previous = held?.material;
      for (const row of rows) {
        const b = w.bodies[row.material + "/body"];
        if (
          !row.placed &&
          row.picked &&
          b.active &&
          !b.held &&
          b.supports.includes("C1/surface")
        ) {
          row.placed = s.tick;
          row.placement_angle_deg =
            (new Quaternion(...b.pose!.rotation).angleTo(
              new Quaternion(
                ...c.devices.get("C1")!.locations["C1.place"].material_pose!
                  .orientation_quaternion,
              ),
            ) *
              180) /
            Math.PI;
        }
      }
    }
    const w = world();
    expect(
      s.status,
      JSON.stringify({
        error: s.error,
        tick: s.tick,
        active: s.process.activations.slice(-4),
        receipts: w.receipts.slice(-2),
        rows,
      }),
    ).toBe("succeeded");
    const deliveries = w.receipts.filter(
      (r) => r.kind === "material_delivered",
    );
    expect(deliveries.map((r) => r.subjectId).sort()).toEqual(
      rows.map((r) => r.material).sort(),
    );
    for (const row of rows) {
      row.delivered = deliveries.find(
        (r) => r.subjectId === row.material,
      )!.tick;
      expect(row.picked).toBeGreaterThan(0);
      expect(row.placed).toBeGreaterThan(row.picked);
      expect(row.delivered).toBeGreaterThan(row.placed);
      expect(row.grip_error_m).toBeLessThan(0.01);
      expect(row.placement_angle_deg).toBeLessThan(5);
      expect(w.deliveries[row.material]).toMatchObject({
        handler: "R1",
        target: "C2.exit",
      });
      expect(w.bodies[row.material + "/body"].active).toBe(false);
    }
    expect(w.bodies[bin].active).toBe(true);
    expect(w.bodies[bin].pose).toEqual(start);
    expect(w.receipts.some((r) => r.kind === "carrier_departed")).toBe(false);
    expect(
      w.receipts
        .filter((r) => r.kind === "bin_emptied")
        .map((r) => r.subjectId),
    ).toEqual(["P01"]);
    expect(s.process.resources).toEqual({});
    if (process.env.AC_S10_REPORT)
      writeFileSync(
        process.env.AC_S10_REPORT,
        JSON.stringify(
          {
            scene: bundle.id,
            source_hashes: bundle.source_hashes,
            model_sha256: bundle.model_sha256,
            status: s.status,
            ticks: s.tick,
            parts: rows,
            receipts: w.receipts,
            bin_at_end: w.bodies[bin],
          },
          null,
          2,
        ) + "\n",
      );
  } finally {
    program.dispose();
  }
}, 240000);

it("retains the other eleven pistons in the fixed bin when stopped after one delivery", async () => {
  const { bundle, bytes, goal } = sceneFixture("S10");
  const c = compileSceneRuntime(bundle, bytes, goal, "validation");
  const { program } = await assembleSceneRuntime("s10-stop", "stop-run", c);
  try {
    program.start();
    let snap = program.snapshot();
    const world = () =>
      snap.observations.samples["world/state"].value as SceneConditionWorld;
    while (
      snap.tick < 8000 &&
      program.needsStep() &&
      !world().receipts.some((r) => r.kind === "material_delivered")
    ) {
      snap = program.step(1 / 60);
    }
    program.stop();
    while (snap.tick < 10000 && program.needsStep())
      snap = program.step(1 / 60);
    expect(snap.status, snap.error).toBe("cancelled");
    expect(
      world().receipts.filter((r) => r.kind === "material_delivered"),
    ).toHaveLength(1);
    expect(world().receipts.some((r) => r.kind === "bin_emptied")).toBe(false);
    for (const id of c.goals.material_ids.slice(1))
      expect(world().bodies[id + "/body"].supports).toContain("P01/body");
  } finally {
    program.dispose();
  }
});
