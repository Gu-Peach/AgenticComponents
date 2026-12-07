import { writeFileSync } from "node:fs";
import { expect, it } from "vitest";
import { sceneFixture } from "./fixtures";
import { compileSceneRuntime } from "../../src/domain/runtime/compileSceneRuntime";
import { assembleSceneRuntime } from "../../src/runtime/assembly/SceneRuntimeAssembler";

type Receipt = {
  material?: string;
  device: string;
  behavior: string;
  station?: string;
  started: number;
  tick: number;
  angle?: number;
  members?: string[];
  dwellTicks?: number;
};
type World = {
  records: Receipt[];
  occupancy: (string | null)[];
  deliveredCount: number;
  overlap: Record<string, number>;
  bodies: Record<string, { active: boolean; pose?: { position: number[] } }>;
};

it("feeds four independent belts, overlaps all five workstations and drains five rigid assemblies", async () => {
  const { bundle, bytes, goal } = sceneFixture("S12");
  const c = compileSceneRuntime(bundle, bytes, goal, "validation");
  const { program } = await assembleSceneRuntime(
    "indexed-wheel",
    "wheel-run",
    c,
  );
  try {
    program.start();
    let s = program.snapshot();
    while (s.tick < 40000 && program.needsStep()) s = program.step(1 / 60);
    const world = s.observations.samples["world/state"].value as World;
    expect(
      s.status,
      JSON.stringify({
        tick: s.tick,
        error: s.error,
        active: s.process.activations
          .filter((a) => !["succeeded", "pending"].includes(a.state))
          .slice(-8),
        last: world.records.slice(-5),
        occupancy: world.occupancy,
        overlap: world.overlap,
        positions: Object.fromEntries(
          Object.entries(world.bodies)
            .filter(([, b]) => b.active)
            .map(([id, b]) => [id, b.pose?.position]),
        ),
      }),
    ).toBe("succeeded");
    const turns = world.records.filter(
      (r) => r.behavior === "rotate_to_station",
    );
    expect(turns).toHaveLength(8);
    for (const [i, r] of turns.entries()) {
      expect(r.angle).toBeCloseTo(((i + 1) * 72) % 360, 0);
      expect(
        world.records.filter(
          (e) =>
            /^(H|R)/.test(e.device) && e.started < r.tick && e.tick > r.started,
        ),
      ).toHaveLength(0);
    }
    const sets = goal.all[0].sets as string[][];
    for (const set of sets) {
      const events = world.records.filter((r) => set.includes(r.material!));
      expect(events.filter((r) => r.station?.endsWith(".pick"))).toHaveLength(
        4,
      );
      expect(
        events
          .filter((r) => r.station?.startsWith("T1."))
          .map((r) => [r.device, r.station, r.material]),
      ).toEqual([
        ["H1", "T1.load", set[0]],
        ["H1", "T1.load", set[1]],
        ["R1", "T1.wheel", set[2]],
        ["H2", "T1.gear", set[3]],
        ["R2", "T1.fasten", set[3]],
        ["R3", "T1.unload", set[3]],
      ]);
      expect(
        events.find((r) => r.station === "T1.fasten")!.dwellTicks,
      ).toBeGreaterThan(0);
      const placements = events.filter((r) =>
        ["T1.load", "T1.wheel", "T1.gear"].includes(r.station ?? ""),
      );
      expect(placements.map((r) => r.members)).toEqual(
        set.map((_, i) => set.slice(0, i + 1)),
      );
      expect(
        events.find((r) => r.behavior === "release_material")!.members,
      ).toEqual(set);
      for (const part of set)
        expect(world.bodies[part + "/body"].active).toBe(false);
    }
    const feeds = world.records.filter(
      (r) => r.station?.endsWith(".pick") && sets[0].includes(r.material!),
    );
    expect(Math.max(...feeds.map((r) => r.started))).toBeLessThan(
      Math.min(...feeds.map((r) => r.tick)),
    );
    // In steady production all four lanes can replenish while the table indexes.
    expect(
      turns.some((turn) => {
        const activeFeeds = world.records.filter(
          (r) =>
            r.station?.endsWith(".pick") &&
            r.started < turn.tick &&
            r.tick > turn.started,
        );
        return (
          new Set(activeFeeds.map((r) => r.device)).size === 4 &&
          Math.max(turn.started, ...activeFeeds.map((r) => r.started)) <
            Math.min(turn.tick, ...activeFeeds.map((r) => r.tick))
        );
      }),
    ).toBe(true);
    expect(world.deliveredCount).toBe(5);
    expect(world.occupancy).toEqual(Array(5).fill(null));
    expect(world.overlap["H1+H2+R1+R2+R3"]).toBeGreaterThan(0);
    expect(s.process.resources).toEqual({});
    if (process.env.AC_WHEEL_PIPELINE_REPORT)
      writeFileSync(
        process.env.AC_WHEEL_PIPELINE_REPORT,
        JSON.stringify(
          {
            scene: bundle.id,
            model_sha256: bundle.model_sha256,
            source_hashes: bundle.source_hashes,
            status: s.status,
            ticks: s.tick,
            delivered: world.deliveredCount,
            occupancy: world.occupancy,
            overlap: world.overlap,
            records: world.records,
          },
          null,
          2,
        ) + "\n",
      );
  } finally {
    program.dispose();
  }
}, 120000);

it("keeps the first two parts together when stopped during the first index", async () => {
  const { bundle, bytes, goal } = sceneFixture("S12");
  const { program } = await assembleSceneRuntime(
    "wheel-stop",
    "stop",
    compileSceneRuntime(bundle, bytes, goal, "validation"),
  );
  try {
    program.start();
    let s = program.snapshot();
    const state = () =>
      s.observations.samples["world/state"].value as World & { angle: number };
    while (s.tick < 3500 && program.needsStep() && state().angle < 30)
      s = program.step(1 / 60);
    expect(state().angle).toBeGreaterThanOrEqual(30);
    program.stop();
    while (s.tick < 5000 && program.needsStep()) s = program.step(1 / 60);
    expect(s.status, s.error).toBe("cancelled");
    const world = state(),
      base = world.bodies["Spacer01/body"],
      disc = world.bodies["Disc01/body"];
    expect(world.occupancy.filter(Boolean)).toEqual(["Spacer01"]);
    expect(base.active && disc.active).toBe(true);
    expect(
      Math.hypot(
        ...disc.pose!.position.map((v, i) => v - base.pose!.position[i]),
      ),
    ).toBeCloseTo(0.02, 3);
    expect(world.deliveredCount).toBe(0);
    expect(world.records.some((r) => r.station === "T1.wheel")).toBe(false);
  } finally {
    program.dispose();
  }
}, 20000);
