import { writeFileSync } from "node:fs";
import { expect, it } from "vitest";
import { sceneFixture } from "./fixtures";
import { compileSceneRuntime } from "../../src/domain/runtime/compileSceneRuntime";
import { assembleSceneRuntime } from "../../src/runtime/assembly/SceneRuntimeAssembler";
import type { Vec3 } from "../../src/contracts/physics";

it("holds a partially loaded pallet when the process requests departure after only two rows", async () => {
  const { bundle, bytes, goal } = sceneFixture("S13");
  const c = compileSceneRuntime(bundle, bytes, goal, "validation");
  if (c.root.kind !== "seq") throw new Error("Expected loading sequence");
  c.root.children = c.root.children.filter(
    (n) =>
      !["stage_row_3", "push_row_3", "retract_3", "raise_loaded_deck"].includes(
        n.id,
      ),
  );
  const { program } = await assembleSceneRuntime("early-exit", "short", c);
  try {
    program.start();
    let s = program.snapshot();
    while (program.needsStep() && s.tick < 20000) s = program.step(1 / 60);
    const w = s.observations.samples["world/state"].value as State;
    expect(s.status).toBe("failed");
    expect(s.error).toContain("convey_full_pallet");
    expect(w.loaded).toEqual(goal.expected.material_ids.slice(0, 8));
    expect(w.docked).toBe(true);
    expect(w.delivered).toBe(false);
    expect(w.records.some((r) => r.target === "Deck.exit")).toBe(false);
  } finally {
    program.dispose();
  }
}, 30000);
type State = {
  records: {
    device: string;
    started: number;
    tick: number;
    behavior: string;
    subject?: string;
    target?: string;
    members?: string[];
    positions?: Vec3[];
    simultaneousPushTicks?: number;
    palletPosition?: Vec3;
  }[];
  loaded: string[];
  delivered: boolean;
  overlapTicks: number;
  stroke: number;
  height: number;
  docked: boolean;
  staged: string[];
  bodies: Record<
    string,
    {
      active: boolean;
      pose?: { position: Vec3; rotation: number[]; velocity: Vec3 };
    }
  >;
};
it("stages three fours on the roller, pushes them sideways onto a stationary pallet, then releases it at the far outfeed", async () => {
  const { bundle, bytes, goal } = sceneFixture("S13"),
    c = compileSceneRuntime(bundle, bytes, goal, "validation"),
    { program } = await assembleSceneRuntime("s13", "full", c);
  try {
    program.start();
    let s = program.snapshot(),
      maxDrift = 0,
      maxDockError = 0;
    let firstDockPosition: Vec3 | undefined;
    const bufferedDuringPush = new Set<string>();
    const cfg = c.rowLoading!,
      state = () => s.observations.samples["world/state"].value as State;
    while (program.needsStep() && s.tick < 50000) {
      s = program.step(1 / 60);
      const w = state();
      if (w.docked) {
        const p = w.bodies["P01/body"].pose!.position;
        const dock = c.devices.get("Deck")!.locations["Deck.dock"].position;
        maxDockError = Math.max(
          maxDockError,
          Math.hypot(p[0] - dock[0], p[2] - dock[2]),
        );
        firstDockPosition ??= [...p];
        maxDrift = Math.max(
          maxDrift,
          Math.hypot(p[0] - firstDockPosition[0], p[2] - firstDockPosition[2]),
        );
        if (w.stroke > 0.35 && w.staged.length === 4 && w.loaded.length < 8) {
          const next = goal.expected.material_ids[w.loaded.length + 4],
            waiting = w.bodies[next + "/body"];
          if (waiting.active && waiting.pose!.position[0] > -5.702)
            bufferedDuringPush.add(next);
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
          .filter((a) => !["pending", "succeeded"].includes(a.state))
          .map((a) => [a.node, a.blockedBy.slice(0, 2)])
          .slice(-5),
        records: w.records.slice(-4),
        stroke: w.stroke,
        height: w.height,
        staged: w.staged,
        positions: Object.fromEntries(
          Object.entries(w.bodies)
            .filter(([, b]) => b.active)
            .map(([k, b]) => [k, b.pose?.position]),
        ),
      }),
    ).toBe("succeeded");
    expect(w.overlapTicks).toBeGreaterThan(0);
    expect(maxDockError).toBeLessThan(0.023);
    expect(maxDrift).toBeLessThan(0.002);
    expect([...bufferedDuringPush]).toEqual(["M01_05", "M01_09"]);
    const rows = w.records.filter((e) => e.device === "Push" && e.members);
    expect(rows.map((r) => r.members)).toEqual(goal.all[0].rows);
    for (const [index, row] of rows.entries()) {
      expect(row.simultaneousPushTicks).toBeGreaterThan(0);
      const members = row.members!;
      const arrivals = w.records.filter(
        (e) => e.device === "Roller" && members.includes(e.subject!),
      );
      expect(arrivals.map((e) => e.subject)).toEqual(members);
      expect(arrivals.every((e) => e.tick <= row.started)).toBe(true);
      for (const [col, id] of members.entries()) {
        const p = row.positions![col],
          slot = cfg.slots.get(id)!,
          base = row.palletPosition!;
        expect(Math.abs(p[0] - base[0] - slot[0])).toBeLessThan(0.034);
        expect(Math.abs(p[2] - base[2] - slot[2])).toBeLessThan(0.034);
        expect(p[2]).toBeLessThan(arrivals[col].positions![0][2] - 0.4);
      }
      if (index) expect(row.started).toBeGreaterThan(rows[index - 1].tick);
    }
    const departure = w.records.find(
      (r) =>
        r.device === "Deck" &&
        r.behavior === "transport_to_position" &&
        r.target === "Deck.exit",
    )!;
    expect(departure.started).toBeGreaterThan(rows[2].tick);
    expect(w.records.at(-1)?.members).toEqual(goal.expected.material_ids);
    expect(w.delivered).toBe(true);
    expect(w.bodies["P01/body"].active).toBe(false);
    expect(s.process.resources).toEqual({});
    if (process.env.AC_ROW_REPORT)
      writeFileSync(
        process.env.AC_ROW_REPORT,
        JSON.stringify(
          {
            scene: bundle.id,
            model_sha256: bundle.model_sha256,
            source_hashes: bundle.source_hashes,
            status: s.status,
            ticks: s.tick,
            overlap_ticks: w.overlapTicks,
            max_dock_drift_m: maxDrift,
            max_dock_position_error_m: maxDockError,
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

it("stops during a sideways stroke without recording the unfinished row or releasing the docked pallet", async () => {
  const { bundle, bytes, goal } = sceneFixture("S13");
  const { program } = await assembleSceneRuntime(
    "row-stop",
    "stop",
    compileSceneRuntime(bundle, bytes, goal, "validation"),
  );
  try {
    program.start();
    let s = program.snapshot();
    const world = () => s.observations.samples["world/state"].value as State;
    while (s.tick < 6000 && program.needsStep() && world().stroke < 0.45)
      s = program.step(1 / 60);
    expect(world().stroke).toBeGreaterThanOrEqual(0.45);
    program.stop();
    while (s.tick < 8000 && program.needsStep()) s = program.step(1 / 60);
    expect(s.status, s.error).toBe("cancelled");
    const w = world();
    expect(w.docked).toBe(true);
    expect(w.delivered).toBe(false);
    expect(w.loaded).toEqual([]);
    expect(w.staged).toEqual(goal.all[0].rows[0]);
    expect(
      w.records.some((r) => r.behavior === "release_material" || r.members),
    ).toBe(false);
    expect(w.bodies["P01/body"].active).toBe(true);
  } finally {
    program.dispose();
  }
}, 30000);
