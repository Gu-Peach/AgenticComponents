import { expect, it } from "vitest";
import { writeFileSync } from "node:fs";
import { sceneFixture } from "./fixtures";
import { compileSceneRuntime } from "../../src/domain/runtime/compileSceneRuntime";
import { assembleSceneRuntime } from "../../src/runtime/assembly/SceneRuntimeAssembler";
import type { BodyPose } from "../../src/contracts/physics";
type Event = {
  device: string;
  behavior: string;
  started: number;
  tick: number;
  subject?: string;
  target?: string;
  position?: number[];
  members?: string[];
};
type State = {
  records: Event[];
  captures: { id: string; robot: string; tick: number }[];
  overlapTicks: number;
  pairOverlap: number[];
  parked: string[];
  pallets: Record<string, { stage: string; items: string[] }>;
  bodies: Record<string, { active: boolean; pose?: BodyPose }>;
};
it("cross-feeds an empty pallet in each pair, alternates real grasps and keeps all six-box stacks parked at the truck", async () => {
  const { bundle, bytes, goal } = sceneFixture("S18"),
    c = compileSceneRuntime(bundle, bytes, goal, "validation"),
    cfg = c.parallelLoading!;
  const { program } = await assembleSceneRuntime("pallet-line", "full", c);
  try {
    program.start();
    let s = program.snapshot();
    const state = () => s.observations.samples["world/state"].value as State;
    const travel = new Map<string, { slope: boolean; bend: boolean }>(),
      rails = new Map<string, number>();
    while (program.needsStep() && s.tick < 150000) {
      s = program.step(1 / 60);
      const w = state();
      for (const p of cfg.pallets) {
        const b = w.bodies[p.id + "/body"];
        if (!b.pose) continue;
        if (w.pallets[p.id].stage === "in_shuttle")
          rails.set(
            p.id,
            Math.max(
              rails.get(p.id) ?? 0,
              Math.abs(b.pose.position[0] - cfg.input.body.position[0]),
            ),
          );
        if (w.pallets[p.id].stage === "parking") {
          const tr = travel.get(p.id) ?? { slope: false, bend: false };
          tr.slope ||= b.pose.position[1] > 0.55 && b.pose.position[1] < 1.05;
          tr.bend ||=
            b.pose.position[0] > -1.5 &&
            b.pose.position[0] < 1.1 &&
            b.pose.position[2] < -10.5;
          travel.set(p.id, tr);
        }
      }
    }
    const w = state();
    expect(
      s.status,
      JSON.stringify({
        tick: s.tick,
        error: s.error,
        active: s.process.activations
          .filter((a) => !["succeeded", "pending"].includes(a.state))
          .slice(-5)
          .map((a) => [a.node, a.blockedBy.slice(0, 2)]),
        records: w.records.slice(-4),
        caps: w.captures.slice(-4),
        pallets: w.pallets,
        pos: Object.fromEntries(
          Object.entries(w.bodies)
            .filter(([, b]) => b.active)
            .map(([k, b]) => [k, b.pose?.position]),
        ),
      }),
    ).toBe("succeeded");
    expect(w.parked).toEqual(goal.expected.pallet_ids);
    expect(w.overlapTicks).toBeGreaterThan(0);
    expect(w.pairOverlap.every((t) => t > 0)).toBe(true);
    const robots = goal.all[1].robots as string[];
    expect(w.captures.map((x) => x.robot)).toEqual(
      w.captures.map((_, i) => robots[i % 2]),
    );
    expect(new Set(w.captures.map((x) => x.id)).size).toBe(
      goal.expected.material_count,
    );
    for (const [i, p] of cfg.pallets.entries()) {
      const g = goal.all[0].pallets[i];
      expect(w.pallets[p.id]).toEqual({ stage: "parked", items: g.items });
      expect(g.items).toHaveLength(6);
      expect(travel.get(p.id)).toEqual({ slope: true, bend: true });
      if (i % 2) expect(rails.get(p.id)).toBeGreaterThan(1.4);
      const parked = w.records.find(
        (r) => r.subject === p.id && r.target === g.target,
      )!;
      expect(parked.members).toEqual(g.items);
      expect(
        w.records
          .filter(
            (r) =>
              r.device === g.robot &&
              r.behavior === "pick_and_place" &&
              g.items.includes(r.subject),
          )
          .map((r) => r.subject),
      ).toEqual(g.items);
      for (const id of [p.id, ...g.items]) {
        expect(w.bodies[id + "/body"].active).toBe(true);
        expect(
          Math.hypot(...w.bodies[id + "/body"].pose!.velocity),
        ).toBeLessThan(0.018);
      }
    }
    expect(s.process.resources).toEqual({});
    if (process.env.AC_PARALLEL_LOAD_REPORT)
      writeFileSync(
        process.env.AC_PARALLEL_LOAD_REPORT,
        JSON.stringify(
          {
            scene: bundle.id,
            model_sha256: bundle.model_sha256,
            source_hashes: bundle.source_hashes,
            status: s.status,
            ticks: s.tick,
            simultaneous_loaded_arm_ticks: w.overlapTicks,
            simultaneous_ticks_per_pair: w.pairOverlap,
            captures: w.captures,
            parked: w.parked.map((id) => ({
              id,
              position: w.bodies[id + "/body"].pose!.position,
              velocity: w.bodies[id + "/body"].pose!.velocity,
              items: w.pallets[id].items,
            })),
            records: w.records,
          },
          null,
          2,
        ) + "\n",
      );
  } finally {
    program.dispose();
  }
}, 180000);

it("stops the inlet rail during a loaded transfer and retains the empty pallet", async () => {
  const { bundle, bytes, goal } = sceneFixture("S18"),
    c = compileSceneRuntime(bundle, bytes, goal, "validation");
  const { program } = await assembleSceneRuntime(
    "loading-stop",
    "infeed-stop",
    c,
  );
  try {
    program.start();
    let s = program.snapshot();
    const world = () => s.observations.samples["world/state"].value as State;
    const carriage = c.parallelLoading!.input.body;
    while (
      program.needsStep() &&
      s.tick < 5000 &&
      world().bodies[carriage.id].pose!.position[0] > carriage.position[0] - 0.4
    )
      s = program.step(1 / 60);
    expect(world().pallets.P02.stage).toBe("in_shuttle");
    program.stop();
    while (program.needsStep() && s.tick < 8000) s = program.step(1 / 60);
    expect(s.status, s.error).toBe("cancelled");
    const w = world();
    const deck = w.bodies[carriage.id].pose!,
      pallet = w.bodies["P02/body"].pose!;
    expect(Math.abs(pallet.position[0] - deck.position[0])).toBeLessThan(0.008);
    expect(Math.hypot(...pallet.velocity)).toBeLessThan(0.018);
    expect(w.parked).toEqual([]);
    expect(w.captures).toEqual([]);
  } finally {
    program.dispose();
  }
}, 30000);

it("keeps an underfilled pallet at the loading station when the program asks to dispatch it", async () => {
  const { bundle, bytes, goal } = sceneFixture("S18"),
    c = compileSceneRuntime(bundle, bytes, goal, "validation");
  // Perturb only the program's iteration scope. The independent slot manifest still requires six.
  c.task = {
    ...c.task,
    pallets: c.task.pallets.map((p, i) =>
      i < 2 ? { ...p, items: p.items.slice(0, 5) } : p,
    ),
  };
  const { program } = await assembleSceneRuntime("loading-short", "partial", c);
  try {
    program.start();
    let s = program.snapshot();
    while (program.needsStep() && s.tick < 35000) s = program.step(1 / 60);
    expect(s.status).toBe("failed");
    expect(s.error).toContain("g1_merge_P01");
    const w = s.observations.samples["world/state"].value as State;
    expect(w.pallets.P01.stage).toBe("loading");
    expect(w.pallets.P01.items).toHaveLength(5);
    expect(w.pallets.P02.items).toHaveLength(5);
    expect(w.parked).toEqual([]);
    expect(w.records.some((r) => r.target === "Lane1.merge")).toBe(false);
  } finally {
    program.dispose();
  }
}, 30000);
