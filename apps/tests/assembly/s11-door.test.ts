import { writeFileSync } from "node:fs";
import { expect, it } from "vitest";
import { compileSceneRuntime } from "../../src/domain/runtime/compileSceneRuntime";
import { assembleSceneRuntime } from "../../src/runtime/assembly/SceneRuntimeAssembler";
import { sceneFixture } from "./fixtures";
type Event = {
  device: string;
  behavior: string;
  tick: number;
  started: number;
  request: string;
  material?: string;
  station?: string;
  sector?: number;
  angle?: number;
  members?: string[];
  occupancy?: (string | null)[];
  dwellTicks?: number;
  error_m?: number;
};
it("fills and drains four indexing fixtures with ten physical three-piece door assemblies", async () => {
  const { bundle, bytes, goal } = sceneFixture("S11"),
    c = compileSceneRuntime(bundle, bytes, goal, "validation");
  const { program } = await assembleSceneRuntime("door-cell", "door-run", c);
  try {
    program.start();
    let s = program.snapshot();
    const world = () =>
      s.observations.samples["world/state"].value as {
        records: Event[];
        angle: number;
        occupancy: (string | null)[];
        overlap: Record<string, number>;
        deliveredCount: number;
        bodies: Record<
          string,
          { active: boolean; staged: boolean; pose?: { position: number[] } }
        >;
      };
    const unloadJoints = () =>
      (s.observations.samples["R3/robot_state"].value as { q: number[] }).q;
    const home = [...unloadJoints()];
    let firstMotionTick: number | undefined;
    while (s.tick < 130000 && program.needsStep()) {
      s = program.step(1 / 60);
      if (
        firstMotionTick === undefined &&
        unloadJoints().some((q, i) => Math.abs(q - home[i]) > 1e-6)
      )
        firstMotionTick = s.tick;
    }
    const w = world();
    const stockNames = bundle.nodes
      .filter((n) => n.name.match(/VCCar_DoorRight_09[a-n]n/))
      .map((n) => n.name);
    const used = new Set(
      bundle.devices.map(
        (d) => (d.node_binding.root as { name?: string })?.name,
      ),
    );
    expect(stockNames).toHaveLength(14);
    expect(stockNames.filter((n) => !used.has(n))).toEqual([
      "VCCar_DoorRight_09kn",
      "VCCar_DoorRight_09ln",
      "VCCar_DoorRight_09mn",
      "VCCar_DoorRight_09nn",
    ]);
    expect(
      s.status,
      JSON.stringify({
        tick: s.tick,
        error: s.error,
        active: s.process.activations
          .filter((a) => !["succeeded", "pending"].includes(a.state))
          .slice(-8),
        last: w.records.slice(-5),
        angle: w.angle,
        occupancy: w.occupancy,
        poses: Object.fromEntries(
          Object.entries(w.bodies)
            .filter(([, b]) => b.active)
            .map(([id, b]) => [id, b.pose?.position]),
        ),
      }),
    ).toBe("succeeded");
    const turns = w.records.filter((e) => e.behavior === "rotate_to_station"),
      delivered = w.records.filter((e) => e.behavior === "release_material");
    expect(turns).toHaveLength(12);
    expect(firstMotionTick).toBeGreaterThan(turns[2].tick);
    const unloadActions = w.records.filter((e) => e.device === "R3");
    expect(unloadActions.map((e) => e.behavior)).toEqual(
      Array.from({ length: 10 }, () => [
        "pick_and_place",
        "move_to_pose",
      ]).flat(),
    );
    for (const turn of turns) {
      expect(
        w.records.some(
          (e) =>
            e.behavior !== "rotate_to_station" &&
            e.started < turn.tick &&
            e.tick > turn.started,
        ),
      ).toBe(false);
    }
    for (const [i, e] of turns.entries())
      expect(
        Math.abs(((e.angle! - (i + 1) * 90 + 3600 + 180) % 360) - 180),
      ).toBeLessThan(0.5);
    expect(delivered.map((r) => r.material)).toEqual(
      goal.all[0].sets.map((ids: string[]) => ids[0]),
    );
    for (const [i, ids] of (goal.all[0].sets as string[][]).entries()) {
      const arrival = turns[i + 2],
        pick = unloadActions[2 * i];
      const sector = (3 - ((i + 3) % 4) + 4) % 4;
      expect(arrival.occupancy?.[sector]).toBe(ids[0]);
      expect(pick).toMatchObject({
        station: "T1.unload",
        sector,
        members: ids,
      });
      expect(pick.started).toBeGreaterThan(arrival.tick);
      if (i + 3 < turns.length)
        expect(unloadActions[2 * i + 1].tick).toBeLessThan(
          turns[i + 3].started,
        );
      const events = w.records.filter((e) => ids.includes(e.material!));
      expect(
        events
          .filter((e) => e.behavior === "carry_material")
          .map((e) => e.material),
      ).toEqual(ids);
      for (const op of goal.all[0].operations) {
        const proofs = events.filter(
          (e) =>
            e.behavior === "process_material" &&
            e.device === op.robot &&
            e.station === op.station &&
            e.material === ids[op.part],
        );
        expect(proofs).toHaveLength(1);
        expect(proofs[0].dwellTicks).toBeGreaterThan(0);
      }
      expect(delivered[i].members).toEqual(ids);
      for (const id of ids) expect(w.bodies[id + "/body"].active).toBe(false);
    }
    expect(w.deliveredCount).toBe(10);
    expect(w.occupancy).toEqual([null, null, null, null]);
    expect(w.overlap["H1+R1+R2+R3"]).toBeGreaterThan(0);
    expect(s.process.resources).toEqual({});
    if (process.env.AC_DOOR_REPORT)
      writeFileSync(
        process.env.AC_DOOR_REPORT,
        JSON.stringify(
          {
            scene: bundle.id,
            model_sha256: bundle.model_sha256,
            source_hashes: bundle.source_hashes,
            status: s.status,
            ticks: s.tick,
            first_unloader_motion_tick: firstMotionTick,
            stations: c.indexedPipeline!.stations.map((id) => ({
              id,
              world_m: c.devices.get("T1")!.locations[id].position,
            })),
            delivered: w.deliveredCount,
            occupancy: w.occupancy,
            overlap: w.overlap,
            records: w.records,
          },
          null,
          2,
        ) + "\n",
      );
  } finally {
    program.dispose();
  }
}, 300000);

it("uses a revised candidate point on the measured pad and retains the first assembly on a mid-index stop", async () => {
  const { bundle, bytes, goal } = sceneFixture("S11");
  const table = bundle.devices.find((d) => d.instance_id === "T1")!;
  const points = table.locations as Record<string, { position: number[] }>;
  points["T1.load"].position[0] += 0.03;
  const compiled = compileSceneRuntime(bundle, bytes, goal, "validation");
  const { program } = await assembleSceneRuntime(
    "door-stop",
    "door-stop-run",
    compiled,
  );
  try {
    program.start();
    let s = program.snapshot();
    const world = () =>
      s.observations.samples["world/state"].value as {
        angle: number;
        records: Event[];
        deliveredCount: number;
        bodies: Record<
          string,
          { active: boolean; staged: boolean; pose?: { position: number[] } }
        >;
      };
    expect(world().bodies["Door01/body"].staged).toBe(true);
    const x = points["T1.load"].position[0];
    while (
      s.tick < 6500 &&
      program.needsStep() &&
      world().records.filter((e) => e.behavior === "carry_material").length < 3
    )
      s = program.step(1 / 60);
    expect(world().bodies["Door01/body"].pose!.position[0]).toBeCloseTo(x, 2);
    while (s.tick < 8000 && program.needsStep() && world().angle < 25)
      s = program.step(1 / 60);
    expect(world().angle).toBeGreaterThanOrEqual(25);
    program.stop();
    for (let i = 0; i < 2000 && program.needsStep(); i++)
      s = program.step(1 / 60);
    expect(s.status, s.error).toBe("cancelled");
    expect(world().deliveredCount).toBe(0);
    for (const id of ["Door01", "Left01", "Right01"])
      expect(world().bodies[id + "/body"].active).toBe(true);
    expect(world().bodies["Door02/body"].staged).toBe(true);
    expect(world().records.some((e) => e.behavior === "process_material")).toBe(
      false,
    );
  } finally {
    program.dispose();
  }
});

it("rejects a candidate outside its physical fixture", () => {
  const { bundle, bytes, goal } = sceneFixture("S11");
  const table = bundle.devices.find((d) => d.instance_id === "T1")!;
  (table.locations as Record<string, { position: number[] }>)[
    "T1.second"
  ].position[0] += 1;
  expect(() => compileSceneRuntime(bundle, bytes, goal, "validation")).toThrow(
    /超出本工装/,
  );
});
