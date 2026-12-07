import { it, expect } from "vitest";
import { writeFileSync } from "node:fs";
import { sceneFixture } from "./fixtures";
import { compileSceneRuntime } from "../../src/domain/runtime/compileSceneRuntime";
import { assembleSceneRuntime } from "../../src/runtime/assembly/SceneRuntimeAssembler";
import { FloorNavigation } from "../../src/devices/agv/planRoute";
import type { TransportRoute } from "../../src/devices/agv/behavior";
import type { Vec3 } from "../../src/contracts/physics";
type Event = {
  device: string;
  behavior: string;
  material?: string;
  members?: string[];
  source?: string;
  target?: string;
  started: number;
  tick: number;
};
type State = {
  records: Event[];
  routes: TransportRoute[];
  deposits: { bin: string; material: string; count: number; tick: number }[];
  handoffs: {
    group: string;
    phase: string;
    members: string[];
    base: Vec3;
    tick: number;
  }[];
  contours: { sheet: string; part: string; points: Vec3[]; tick: number }[];
  scrap: string[];
  delivered: string[];
  inventory: Record<string, string[]>;
  groups: Record<string, string>;
  stage: string;
  held?: string;
  bodies: Record<string, { active: boolean; pose?: { position: Vec3 } }>;
};
it("cuts five sheets, sorts their three shapes, returns every skeleton and transfers three intact groups to the terminal conveyor", async () => {
  const { bundle, bytes, goal } = sceneFixture("S17"),
    c = compileSceneRuntime(bundle, bytes, goal, "validation"),
    cfg = c.sheetCutting!;
  const { program } = await assembleSceneRuntime("sheet-line", "batch", c);
  try {
    program.start();
    let s = program.snapshot();
    const world = () => s.observations.samples["world/state"].value as State;
    while (program.needsStep() && s.tick < 140000) s = program.step(1 / 60);
    const w = world();
    expect(
      s.status,
      JSON.stringify({
        tick: s.tick,
        error: s.error,
        stage: w.stage,
        held: w.held,
        active: s.process.activations
          .filter((a) => !["succeeded", "pending"].includes(a.state))
          .map((a) => [a.node, a.blockedBy.slice(0, 2)])
          .slice(-6),
        last: w.records.slice(-4),
        bins: w.inventory,
        positions: Object.fromEntries(
          Object.entries(w.bodies)
            .filter(([, v]) => v.active)
            .map(([k, v]) => [k, v.pose?.position]),
        ),
      }),
    ).toBe("succeeded");
    expect(w.scrap).toEqual(goal.all[0].sheets);
    expect(w.contours).toHaveLength(15);
    expect(new Set(w.delivered).size).toBe(15);
    expect(w.routes).toHaveLength(3);
    const nav = new FloorNavigation(cfg.nav);
    for (const sheet of cfg.sheets) {
      const cut = w.records.find(
        (r) => r.device === cfg.laser && r.material === sheet.id,
      )!;
      expect(cut.members).toEqual(sheet.parts);
      const arrival=w.records.find(r=>r.device===cfg.table&&r.material===sheet.id&&r.target===cfg.gauges.cut)!;
      const returned=w.records.find(r=>r.device===cfg.table&&r.material===sheet.id&&r.target===cfg.gauges.sort)!;
      expect(arrival.tick).toBeLessThan(cut.started);
      expect(returned.started).toBeGreaterThan(cut.tick);
      for (const p of sheet.parts) {
        const outline = w.contours.find((v) => v.part === p)!;
        expect(outline.sheet).toBe(sheet.id);
        expect(outline.points).toHaveLength(5);
        const area=Math.abs(outline.points.slice(1).reduce((sum,p,i)=>sum+outline.points[i][0]*p[2]-p[0]*outline.points[i][2],0))/2;
        const size=c.bodyMap.get(p+"/body")!.size;
        expect(area).toBeCloseTo(size[0]*size[2],3);
        expect(
          Math.hypot(
            ...outline.points[0].map((v, i) => v - outline.points.at(-1)![i]),
          ),
        ).toBeLessThan(0.001);
      }
      const waste = w.records.find(
        (e) =>
          e.device === cfg.waste &&
          e.behavior === "release_material" &&
          e.material === sheet.id,
      )!;
      for (const id of sheet.parts) {
        const sorted = w.records.find(
          (e) => e.device === cfg.robot && e.material === id,
        )!;
        expect(sorted.started).toBeGreaterThan(returned.tick);
        expect(sorted.tick).toBeLessThan(waste.started);
      }
    }
    for (const bin of cfg.bins) {
      const ids = goal.all[1].groups[bin.group],
        agv = w.records.find(
          (e) => e.device === cfg.agv && e.source === bin.pickup,
        )!;
      expect(agv.members).toEqual(ids);
      const sorted = w.records.filter(
        (r) => r.device === cfg.robot && r.target === bin.point,
      );
      expect(sorted.map((r) => r.material)).toEqual(ids);
      const deposits = w.deposits.filter((d) => d.bin === bin.id);
      expect(deposits.map((d) => d.count)).toEqual([1, 2, 3, 4, 5]);
      expect(agv.started).toBeGreaterThanOrEqual(deposits[4].tick);
      const exchanges = w.handoffs.filter((h) => h.group === bin.group);
      expect(exchanges.map((h) => h.phase)).toEqual(["pickup", "dropoff"]);
      for (const h of exchanges) expect(h.members).toEqual(ids);
      expect(exchanges[0].tick).toBeGreaterThanOrEqual(agv.started);
      expect(exchanges[1].tick).toBeLessThanOrEqual(agv.tick);
      const route = w.routes.find((r) => r.group === bin.group)!;
      expect(route.loaded.length).toBeGreaterThan(2);
      for (const path of [route.approach, route.loaded])
        for (let i = 1; i < path.length; i++)
          expect(nav.clear(path[i - 1], path[i], cfg.radius)).toBe(true);
      expect(
        w.records.find(
          (e) =>
            e.device === cfg.terminal &&
            e.behavior === "release_material" &&
            e.material === ids[0],
        )?.members,
      ).toEqual(ids);
      expect(w.inventory[bin.id]).toEqual([]);
    }
    expect(s.process.resources).toEqual({});
    if (process.env.AC_SHEET_REPORT)
      writeFileSync(
        process.env.AC_SHEET_REPORT,
        JSON.stringify(
          {
            scene: bundle.id,
            model_sha256: bundle.model_sha256,
            source_hashes: bundle.source_hashes,
            status: s.status,
            ticks: s.tick,
            delivered: w.delivered,
            scrap: w.scrap,
            routes: w.routes,
            handoffs: w.handoffs,
            deposits: w.deposits,
            contours: w.contours,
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

it("dispatches whichever bin fills first and retains all five members on a loaded AGV stop", async () => {
  const { bundle, bytes, goal } = sceneFixture("S17"),
    c = compileSceneRuntime(bundle, bytes, goal, "validation");
  if (c.root.kind !== "par")
    throw new Error("Expected parallel manufacturing and logistics");
  const sheets = c.root.children.find((n) => n.id === "sheets");
  if (sheets?.kind !== "repeat" || sheets.body.kind !== "seq")
    throw new Error("Expected sheet cycle");
  const steps = sheets.body.children,
    ia = steps.findIndex((n) => n.id === "sort_A"),
    ib = steps.findIndex((n) => n.id === "sort_B");
  [steps[ia], steps[ib]] = [steps[ib], steps[ia]];
  const { program } = await assembleSceneRuntime(
    "cutting-stop",
    "loaded-stop",
    c,
  );
  try {
    program.start();
    let s = program.snapshot();
    const state = () => s.observations.samples["world/state"].value as State;
    const cfg = c.sheetCutting!,
      dock = c.devices.get("BinB")!.locations["BinB.pickup"].position;
    const base = () => state().bodies[cfg.mobileBase.id].pose!.position;
    while (program.needsStep() && s.tick < 85000) {
      s = program.step(1 / 60);
      if (
        state().groups.GB === "on_vehicle" &&
        Math.hypot(base()[0] - dock[0], base()[2] - dock[2]) > 0.3
      )
        break;
    }
    expect(state().routes[0]?.group).toBe("GB");
    expect(state().groups.GB).toBe("on_vehicle");
    const atStop = [...base()];
    program.stop();
    while (program.needsStep() && s.tick < 90000) s = program.step(1 / 60);
    expect(s.status, s.error).toBe("cancelled");
    const w = state();
    expect(w.handoffs).toHaveLength(1);
    expect(w.handoffs[0].members).toEqual(goal.all[1].groups.GB);
    expect(w.groups.GB).toBe("on_vehicle");
    expect(w.delivered).toEqual([]);
    expect(Math.hypot(...base().map((v, i) => v - atStop[i]))).toBeLessThan(
      0.002,
    );
    for (const id of goal.all[1].groups.GB) {
      const p = w.bodies[id + "/body"].pose!.position;
      expect(Math.hypot(p[0] - base()[0], p[2] - base()[2])).toBeLessThan(
        0.018,
      );
    }
  } finally {
    program.dispose();
  }
}, 180000);
