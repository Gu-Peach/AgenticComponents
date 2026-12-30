import { readFileSync } from "node:fs";
import { expect, it } from "vitest";
import { sceneModelIndexSchema } from "@/contracts/catalog";
import type { Vec3 } from "@/contracts/device";
import { instantiate, createEmptyProject } from "@/domain/catalog";
import { normalizeDeviceSpec } from "@/domain/normalizeDeviceSpec";
import { placeMaterial } from "@/domain/runtime/placeMaterial";
import { compileRobotExperiment } from "@/domain/runtime/compileRobotExperiment";
import { compileDeclarativeScene } from "@/domain/runtime/compileDeclarativeScene";
import { compileTransferWorkcell } from "@/domain/runtime/compileTransferWorkcell";
import {
  compileMountedWorkcell,
  mountedProcess,
} from "@/domain/runtime/compileMountedWorkcell";
import { placeOnFloor } from "@/editor/catalogPlacement";
import {
  reconcileConnections,
  validateConnections,
} from "@/domain/spatial/connections";
import {
  assembleMountedWorkcell,
  type MountedReading,
} from "@/runtime/assembly/MountedWorkcell";
import {
  assembleTransferWorkcell,
  type CellReading,
} from "@/runtime/assembly/TransferWorkcell";
import { disposeWorkcellProgram } from "@/runtime/engine/TransferSession";
import { RuntimeKernel } from "@/runtime/engine/RuntimeKernel";
import { SimulationSession } from "@/runtime/engine/SimulationSession";
import { createJoltBackend } from "@/runtime/physics/jolt/JoltPhysicsBackend";
import { parseProject } from "@/validation/contracts";

const { entries } = sceneModelIndexSchema.parse(
  JSON.parse(readFileSync("public/modles/scene-models.json", "utf8")),
);
function cell(...ids: string[]) {
  const project = createEmptyProject();
  const assets = new Map<string, ArrayBuffer>();
  ids.forEach((id, i) => {
    const entry = entries.find((e) => e.id === id)!;
    const d = normalizeDeviceSpec(
      JSON.parse(readFileSync("public" + entry.schemaUrl, "utf8")),
    );
    const item = instantiate(d, i);
    item.transform.position = [0, 0, 0];
    item.instanceId = "unit-" + i;
    project.definitions.push(d);
    project.instances.push(item);
    assets.set(
      item.instanceId,
      Uint8Array.from(readFileSync("public" + entry.modelUrl)).buffer,
    );
  });
  return { project, assets };
}
const belt = "flat-belt-1500x626",
  part = "stepped-bored-lathe-part",
  arm = "ur10-pedestal";
function snap(first: string, second: string, port: string) {
  const { project, assets } = cell(first, second);
  const [a, b] = project.instances;
  const [source, child] = project.definitions;
  const p = source.spatialInterfaces!.find((s) => s.interface_id === port)!
    .local_frame!.position;
  const entry = child.spatialInterfaces!.find(
    (s) =>
      s.interface_id ===
      (port === "carriage_mount" ? "mount_base" : "end_negative_x"),
  )!.local_frame!.position;
  const near = p.map((n, i) => n - entry[i] + (i === 0 ? 0.04 : 0)) as Vec3;
  project.instances = [a];
  const { instance, candidate } = placeOnFloor(project, child, b, near, true);
  expect(candidate?.targetInterface).toBe(port);
  expect(placeOnFloor(project, child, b, near, false).candidate).toBeNull();
  project.instances.push(instance);
  const linked = reconcileConnections(project, instance, candidate).project;
  const restored = parseProject(JSON.parse(JSON.stringify(linked)));
  validateConnections(restored);
  expect(restored.connections).toHaveLength(1);
  return { project: restored, assets };
}
it("snaps two distinct ordinary conveyors using the belt plane instead of the guard height", () => {
  const { project } = snap(belt, "guided-belt-1500x323", "end_positive_x");
  expect(project.instances[1].transform.position[0]).toBeCloseTo(1.501, 5);
  expect(project.instances[1].transform.position[1]).toBeCloseTo(0, 5);
  expect(project.instances[1].transform.position[2]).toBeCloseTo(-0.0005, 5);
});
it.each(entries.filter((e) => e.deviceType === "conveyor"))(
  "checks the declared contact transport or non-linear path of $id",
  async (e) => {
    const { project } = cell(e.id, part);
    const [line, cargo] = project.instances;
    const d = project.definitions[0];
    if (
      ["inclined-pallet-conveyor", "curved-pallet-roller-90"].includes(e.id)
    ) {
      const [start, end] = ["end_negative_x", "end_positive_x"].map(
        (id) =>
          d.spatialInterfaces!.find((s) => s.interface_id === id)!.local_frame!,
      );
      if (e.id.startsWith("curved")) expect(end.forward).toEqual([0, 0, 1]);
      else expect(end.position[1] - start.position[1]).toBeCloseTo(1);
      expect(() =>
        compileDeclarativeScene(project, line.instanceId, cargo.instanceId),
      ).toThrow("1.3");
      return;
    }
    line.transform.rotation[1] = Math.PI / 3;
    cargo.transform = placeMaterial(project, line.instanceId, cargo.instanceId);
    const c = compileDeclarativeScene(
      project,
      line.instanceId,
      cargo.instanceId,
    );
    const physics = await createJoltBackend(c.physics);
    const k = new RuntimeKernel(c, physics);
    const s = new SimulationSession(k);
    try {
      k.tasks.submit("transport", cargo.instanceId);
      k.signals.command("runTag", true);
      s.start();
      let state = s.snapshot();
      for (let i = 0; i < 1000 && state.request?.status !== "succeeded"; i++)
        state = s.step(1 / 60);
      expect(state.request?.status, JSON.stringify(state.request)).toBe(
        "succeeded",
      );
      expect(state.supported && state.atExit).toBe(true);
    } finally {
      s.stop();
    }
  },
  30000,
);
it.each([
  ["stacker-single-rail-5062", "stacker-platform-lift", -0.55, 1],
  ["stacker-single-rail-5062", "stacker-twin-fork-lift", -0.55, 1],
  ["kes-shuttle-rail", "kes-dual-load-stacker", 0.2, 1],
  ["pallet-shuttle-rail-2367", "kes-pallet-dispenser", -0.2, 1],
  ["speedfeeder-60-t2-gantry", "scissor-layer-loading-lift", 0.2, 1],
  ["laser-gantry-bridge", "stacker-platform-lift", 0.2, 1],
  ["row-forming-pusher", "stacker-platform-lift", 0.2, 1],
])(
  "checks mounted axis commands for %s and %s",
  async (track, lift, position, height) => {
    const { project, assets } = snap(track, lift, "carriage_mount");
    const [rail, table] = project.instances.map((i) => i.instanceId);
    const compiled = compileMountedWorkcell(
      project,
      rail,
      assets,
      mountedProcess(position, height),
    );
    const program = await assembleMountedWorkcell(
      compiled,
      project.id,
      "models",
    );
    try {
      program.start();
      let s = program.snapshot();
      for (let i = 0; i < 3600 && program.needsStep(); i++)
        s = program.step(1 / 60);
      expect(s.status, JSON.stringify(s.error)).toBe("succeeded");
      const w = s.observations.samples["mount/state"].value as MountedReading;
      expect(w.positions[rail]).toBeCloseTo(position, 2);
      expect(w.positions[table]).toBeCloseTo(height, 2);
    } finally {
      disposeWorkcellProgram(program);
    }
  },
  30000,
);
it("completes transport and pick/place using only regular library models", async () => {
  const { project } = cell(belt, part, arm);
  const [line, cargo, robot] = project.instances;
  line.transform.position = [-0.27, 0, -0.56];
  cargo.transform.position = [-0.42, 0.7, -0.56];
  const selection = {
    conveyor: line.instanceId,
    material: cargo.instanceId,
    robot: robot.instanceId,
    support: line.instanceId,
  };
  const c = compileTransferWorkcell(project, selection);
  const run = await assembleTransferWorkcell(c, "model-transfer", "run");
  try {
    run.start();
    let s = run.snapshot(),
      held = false;
    for (let i = 0; i < 10000 && run.needsStep(); i++) {
      s = run.step(1 / 60);
      held ||= (s.observations.samples["cell/state"].value as CellReading).held;
    }
    expect(
      s.status,
      JSON.stringify([s.error, s.tick, s.process.activations.slice(-2)]),
    ).toBe("succeeded");
    expect(held).toBe(true);
    expect(
      (s.observations.samples["cell/state"].value as CellReading)
        .targetSupported,
    ).toBe(true);
  } finally {
    run.dispose();
  }
}, 30000);
it("keeps a process tool out of physical pick and place", () => {
  const { project } = cell("fanuc-arc-2000i-weld-gun", part, belt);
  const [tool, cargo, support] = project.instances;
  expect(() =>
    compileRobotExperiment(project, tool.instanceId, {
      materialId: cargo.instanceId,
      supportId: support.instanceId,
    }),
  ).toThrow("抓放");
});
