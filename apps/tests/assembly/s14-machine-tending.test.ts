import { writeFileSync } from "node:fs";
import { expect, it } from "vitest";
import { sceneFixture } from "./fixtures";
import { compileSceneRuntime } from "../../src/domain/runtime/compileSceneRuntime";
import { assembleSceneRuntime } from "../../src/runtime/assembly/SceneRuntimeAssembler";
type Event = {
  request: string;
  device: string;
  behavior: string;
  started: number;
  tick: number;
  material?: string;
  source?: string;
  target?: string;
};
type State = {
  admissions: { material: string; tick: number }[];
  records: Event[];
  overlapTicks: number;
  running: string[];
  occupied: Record<string, string | null>;
  delivered: string[];
  bodies: Record<
    string,
    {
      active: boolean;
      materialState?: string;
      pose?: { position: number[]; rotation: number[]; velocity: number[] };
    }
  >;
};
it("alternates the lathes from MC2, tending completed parts first and conveying every finished identity out", async () => {
  const { bundle, bytes, goal } = sceneFixture("S14"),
    c = compileSceneRuntime(bundle, bytes, goal, "validation");
  const { program } = await assembleSceneRuntime("tending", "batch", c);
  try {
    program.start();
    let s = program.snapshot();
    const world = () => s.observations.samples["world/state"].value as State;
    const firstFinished = new Map<string, number>();
    while (program.needsStep() && s.tick < 80000) {
      s = program.step(1 / 60);
      for (const id of goal.expected.material_ids as string[]) {
        if (
          world().bodies[id + "/body"].materialState === "finished" &&
          !firstFinished.has(id)
        )
          firstFinished.set(id, s.tick);
      }
    }
    const w = world();
    expect(
      s.status,
      JSON.stringify({
        tick: s.tick,
        error: s.error,
        active: s.process.activations
          .filter((a) => !["succeeded", "pending"].includes(a.state))
          .map((a) => [a.node, a.blockedBy.slice(0, 2)])
          .slice(-10),
        last: w.records.slice(-5),
        occupied: w.occupied,
        admissions: w.admissions,
        poses: Object.fromEntries(
          Object.entries(w.bodies)
            .filter(([, v]) => v.active)
            .map(([id, v]) => [id, v.pose?.position]),
        ),
        arm: s.observations.samples["R1/robot_state"].value,
      }),
    ).toBe("succeeded");
    const operations = w.records.filter(
      (e) => e.behavior === "machine_material",
    );
    const transfers = w.records.filter((e) => e.behavior === "pick_and_place");
    const loads = transfers.filter((e) => e.source === "C1.pick"),
      unloads = transfers.filter((e) => e.target === "C2.place");
    const ids = goal.expected.material_ids as string[];
    expect(loads.map((e) => e.material)).toEqual(ids);
    expect(loads.map((e) => e.target)).toEqual([
      "MC2.chuck",
      "MC1.chuck",
      "MC2.chuck",
      "MC1.chuck",
      "MC2.chuck",
      "MC1.chuck",
    ]);
    expect(w.overlapTicks).toBeGreaterThan(0);
    expect(w.admissions.map((e) => e.material)).toEqual(ids);
    expect(
      w.admissions.some((a) =>
        operations.some((o) => o.started < a.tick && a.tick < o.tick),
      ),
    ).toBe(true);
    for (const [i, id] of ids.entries()) {
      const machine = goal.all[0].stations[i % 2];
      const op = operations.find((e) => e.material === id)!,
        unload = unloads.find((e) => e.material === id)!;
      expect(op.device).toBe(machine);
      expect(firstFinished.get(id)).toBeGreaterThanOrEqual(op.tick);
      expect(firstFinished.get(id)).toBeLessThanOrEqual(op.tick + 1);
      expect(
        c.visualBodies.find((b) => b.instanceId === id)?.finishedVariant
          ?.meshes,
      ).toEqual(
        c.devices.get(goal.all[0].finished_template)!.node_binding
          .owned_mesh_indices,
      );
      expect(op.tick - op.started).toBe(
        c.machineTending!.stations.get(machine)!.cycleTicks,
      );
      const prior = transfers.filter((e) => e.started < unload.started);
      const armAvailable = Math.max(op.tick, ...prior.map((e) => e.tick));
      expect(unload.started - armAvailable).toBeLessThanOrEqual(2);
      expect(unload.source).toBe(machine + ".chuck");
      expect(unload.started).toBeGreaterThanOrEqual(op.tick);
      expect(
        w.records.filter(
          (e) =>
            e.material === id &&
            e.behavior === "release_material" &&
            e.target === "C2.exit",
        ),
      ).toHaveLength(1);
      expect(w.bodies[id + "/body"].active).toBe(false);
      for (const load of loads)
        expect(load.started >= op.tick && load.started < unload.started).toBe(
          false,
        );
    }
    expect(w.delivered).toEqual(ids);
    expect(w.occupied).toEqual({ MC1: null, MC2: null });
    expect(s.process.resources).toEqual({});
    if (process.env.AC_TENDING_REPORT)
      writeFileSync(
        process.env.AC_TENDING_REPORT,
        JSON.stringify(
          {
            scene: bundle.id,
            model_sha256: bundle.model_sha256,
            source_hashes: bundle.source_hashes,
            status: s.status,
            ticks: s.tick,
            admissions: w.admissions,
            machine_overlap_ticks: w.overlapTicks,
            delivered: w.delivered,
            records: w.records,
          },
          null,
          2,
        ) + "\n",
      );
  } finally {
    program.dispose();
  }
}, 120000);

it("dispatches by real completion time when the second blank finishes first", async () => {
  const { bundle, bytes, goal } = sceneFixture("S14");
  const fast = bundle.devices.find((d) => d.instance_id === "MC1")!,
    slow = bundle.devices.find((d) => d.instance_id === "MC2")!;
  (fast.parameters as Record<string, number>).cycle_time_s = 3;
  (slow.parameters as Record<string, number>).cycle_time_s = 35;
  const { program } = await assembleSceneRuntime(
    "tending",
    "unequal",
    compileSceneRuntime(bundle, bytes, goal, "validation"),
  );
  try {
    program.start();
    let s = program.snapshot();
    while (program.needsStep() && s.tick < 80000) s = program.step(1 / 60);
    expect(s.status, s.error).toBe("succeeded");
    const w = s.observations.samples["world/state"].value as State;
    const unload = w.records.filter(
      (e) => e.behavior === "pick_and_place" && e.target === "C2.place",
    );
    expect(unload[0]).toMatchObject({ material: "M02", source: "MC1.chuck" });
    expect(w.delivered[0]).toBe("M02");
    expect(
      w.records.filter((e) => e.source === "C1.pick").map((e) => e.material),
    ).toEqual(goal.expected.material_ids);
    expect([...w.delivered].sort()).toEqual(goal.expected.material_ids);
  } finally {
    program.dispose();
  }
}, 120000);

it("retains a clamped raw blank when the cell stops during spindle rotation", async () => {
  const { bundle, bytes, goal } = sceneFixture("S14");
  const { program } = await assembleSceneRuntime(
    "tending",
    "stop",
    compileSceneRuntime(bundle, bytes, goal, "validation"),
  );
  try {
    program.start();
    let s = program.snapshot();
    const world = () => s.observations.samples["world/state"].value as State;
    while (
      program.needsStep() &&
      s.tick < 6000 &&
      !world().running.includes("MC2")
    )
      s = program.step(1 / 60);
    expect(world().occupied.MC2).toBe("M01");
    const first = world().bodies["M01/body"].pose!.rotation;
    for (let i = 0; i < 240; i++) s = program.step(1 / 60);
    const spin = world().bodies["M01/body"].pose!.rotation;
    expect(
      Math.abs(first.reduce((n, v, i) => n + v * spin[i], 0)),
    ).toBeLessThan(0.995);
    program.stop();
    while (program.needsStep() && s.tick < 9000) s = program.step(1 / 60);
    expect(s.status, s.error).toBe("cancelled");
    const w = world();
    expect(w.occupied.MC2).toBe("M01");
    expect(w.bodies["M01/body"].materialState).toBe("raw");
    expect(w.running).toEqual([]);
    expect(w.delivered).toEqual([]);
    expect(w.records.some((e) => e.behavior === "machine_material")).toBe(
      false,
    );
  } finally {
    program.dispose();
  }
}, 30000);
