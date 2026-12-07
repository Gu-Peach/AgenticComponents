import { writeFileSync } from "node:fs";
import { expect, it } from "vitest";
import { Vector3, Quaternion } from "three";
import { sceneFixture } from "./fixtures";
import { compileSceneRuntime } from "../../src/domain/runtime/compileSceneRuntime";
import { SceneGeometryReader } from "../../src/domain/runtime/SceneGeometryReader";
import { assembleSceneRuntime } from "../../src/runtime/assembly/SceneRuntimeAssembler";
import type { BodyPose } from "../../src/contracts/physics";
type Receipt = {
  device: string;
  behavior: string;
  started: number;
  tick: number;
  material?: string;
  target?: string;
  members?: string[];
  tool?: string;
  point?: string;
  dwellStart?: number;
  dwellEnd?: number;
  error_m?: number;
  angle_error_deg?: number;
};
type State = {
  joined: boolean;
  docked: boolean;
  delivered: boolean;
  records: Receipt[];
  bodies: Record<string, { active: boolean; pose?: BodyPose }>;
};
it("fits one roof to the incoming shell, welds both seams concurrently and sends the joined body to the sink", async () => {
  const { bundle, bytes, goal } = sceneFixture("S15"),
    c = compileSceneRuntime(bundle, bytes, goal, "validation");
  const { program } = await assembleSceneRuntime("roof-line", "roof-run", c);
  try {
    // Compare the material model frames to the separate fitted example in the VC export.
    const geometry = new SceneGeometryReader(bytes);
    const referenceFrame = (name: string) =>
      geometry.nodePose(bundle.nodes.find((n) => n.name === name)!.index);
    const sampleShell = referenceFrame("sledge_00cn"),
      sampleRoof = referenceFrame("Roof_00Hn");
    const relativeToShell = new Quaternion(...sampleShell.rotation).invert();
    const referenceOffset = new Vector3(...sampleRoof.position)
      .sub(new Vector3(...sampleShell.position))
      .applyQuaternion(relativeToShell);
    const referenceRotation = relativeToShell
      .clone()
      .multiply(new Quaternion(...sampleRoof.rotation));
    function modelFrame(id: string, pose: BodyPose) {
      const model = c.devices.get(id)!.geometry,
        rotation = new Quaternion(...pose.rotation);
      return {
        position: new Vector3(...model.world_position)
          .sub(new Vector3(...c.bodyMap.get(id + "/body")!.position))
          .applyQuaternion(rotation)
          .add(new Vector3(...pose.position)),
        rotation: rotation.multiply(new Quaternion(...model.world_rotation)),
      };
    }
    program.start();
    let s = program.snapshot(),
      fitSamples = 0,
      movingSamples = 0,
      maxFitError = 0,
      maxAngularError = 0,
      maxReferenceDistance = 0,
      maxReferenceAngle = 0;
    const state = () => s.observations.samples["world/state"].value as State;
    while (program.needsStep() && s.tick < 30000) {
      s = program.step(1 / 60);
      const w = state(),
        root = w.bodies["Shell/body"].pose,
        roof = w.bodies["Roof/body"].pose;
      if (w.joined && root && roof) {
        const shellFrame = modelFrame("Shell", root),
          roofFrame = modelFrame("Roof", roof);
        const relative = roofFrame.position
          .clone()
          .sub(shellFrame.position)
          .applyQuaternion(shellFrame.rotation.clone().invert());
        maxReferenceDistance = Math.max(
          maxReferenceDistance,
          relative.distanceTo(referenceOffset),
        );
        maxReferenceAngle = Math.max(
          maxReferenceAngle,
          shellFrame.rotation
            .clone()
            .invert()
            .multiply(roofFrame.rotation)
            .angleTo(referenceRotation),
        );
        fitSamples++;
        if (Math.abs(root.velocity[0]) > 0.05) movingSamples++;
        const fit = c.conveyorAssembly!.fit,
          expected = new Vector3(...fit.position)
            .applyQuaternion(new Quaternion(...root.rotation))
            .add(new Vector3(...root.position));
        maxFitError = Math.max(
          maxFitError,
          expected.distanceTo(new Vector3(...roof.position)),
        );
        maxAngularError = Math.max(
          maxAngularError,
          new Quaternion(...root.rotation)
            .multiply(new Quaternion(...fit.rotation))
            .angleTo(new Quaternion(...roof.rotation)),
        );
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
          .map((a) => [a.node, a.blockedBy.slice(0, 2)])
          .slice(-4),
        records: w.records,
        docked: w.docked,
        bodies: w.bodies,
        loader: s.observations.samples["R1/robot_state"].value,
      }),
    ).toBe("succeeded");
    const mount = w.records.find((r) => r.behavior === "pick_and_place")!,
      resume = w.records.find(
        (r) => r.target === "C2.exit" && r.behavior === "transport_to_position",
      )!;
    expect(mount).toMatchObject({
      device: "R1",
      material: "Roof",
      members: ["Shell", "Roof"],
    });
    const welds = w.records.filter((r) => r.behavior === "process_material");
    expect(welds).toHaveLength(2);
    for (const [robot, point] of [
      ["R2", "infeed_seam"],
      ["R3", "outfeed_seam"],
    ]) {
      const op = welds.find((r) => r.device === robot)!;
      expect(op.point).toBe(point);
      expect(op.material).toBe("Roof");
      expect(op.started).toBeGreaterThan(mount.tick);
      expect(op.dwellEnd! - op.dwellStart! + 1).toBeGreaterThanOrEqual(180);
      expect(op.error_m).toBeLessThan(0.009);
      expect(op.angle_error_deg).toBeLessThan(3);
      expect(resume.started).toBeGreaterThan(op.tick);
    }
    const overlap =
      Math.min(...welds.map((r) => r.dwellEnd!)) -
      Math.max(...welds.map((r) => r.dwellStart!)) +
      1;
    expect(overlap).toBeGreaterThan(0);
    expect(movingSamples).toBeGreaterThan(60);
    expect(maxFitError).toBeLessThan(0.001);
    expect(maxAngularError).toBeLessThan(0.002);
    expect(maxReferenceDistance).toBeLessThan(0.002);
    expect(maxReferenceAngle).toBeLessThan(0.002);
    expect(w.records.at(-1)).toMatchObject({
      behavior: "release_material",
      material: "Shell",
      members: ["Shell", "Roof"],
      target: "C2.exit",
    });
    expect(w.delivered).toBe(true);
    expect(w.bodies["Shell/body"].active || w.bodies["Roof/body"].active).toBe(
      false,
    );
    expect(s.process.resources).toEqual({});
    if (process.env.AC_ROOF_REPORT)
      writeFileSync(
        process.env.AC_ROOF_REPORT,
        JSON.stringify(
          {
            scene: bundle.id,
            model_sha256: bundle.model_sha256,
            source_hashes: bundle.source_hashes,
            status: s.status,
            ticks: s.tick,
            fit_samples: fitSamples,
            moving_assembly_ticks: movingSamples,
            max_fit_error_m: maxFitError,
            max_rotation_error_rad: maxAngularError,
            max_reference_distance_m: maxReferenceDistance,
            max_reference_angle_rad: maxReferenceAngle,
            overlap_dwell_ticks: overlap,
            records: w.records,
          },
          null,
          2,
        ) + "\n",
      );
  } finally {
    program.dispose();
  }
}, 90000);

it("holds the joined frame at the cell if one welder has not processed its seam", async () => {
  const { bundle, bytes, goal } = sceneFixture("S15"),
    c = compileSceneRuntime(bundle, bytes, goal, "validation");
  if (c.root.kind !== "seq") throw new Error("Expected assembly sequence");
  const weld = c.root.children.find((n) => n.id === "weld_roof_joints");
  if (weld?.kind !== "par") throw new Error("Expected concurrent welds");
  c.root.children = c.root.children.map((n) =>
    n === weld ? weld.children[0] : n,
  );
  const { program } = await assembleSceneRuntime(
    "roof-line",
    "missing-weld",
    c,
  );
  try {
    program.start();
    let s = program.snapshot();
    while (program.needsStep() && s.tick < 25000) s = program.step(1 / 60);
    expect(s.status).toBe("failed");
    expect(s.error).toContain("convey_assembly");
    const w = s.observations.samples["world/state"].value as State;
    expect(
      w.records
        .filter((r) => r.behavior === "process_material")
        .map((r) => r.point),
    ).toEqual(["infeed_seam"]);
    expect(w.docked && w.joined).toBe(true);
    expect(w.delivered).toBe(false);
    expect(w.bodies["Shell/body"].active && w.bodies["Roof/body"].active).toBe(
      true,
    );
  } finally {
    program.dispose();
  }
}, 30000);

it("keeps the roof suction grip on an interrupted installation and produces no weld receipt", async () => {
  const { bundle, bytes, goal } = sceneFixture("S15");
  const { program } = await assembleSceneRuntime(
    "roof-line",
    "mid-pick-stop",
    compileSceneRuntime(bundle, bytes, goal, "validation"),
  );
  try {
    program.start();
    let s = program.snapshot();
    const holding = () =>
      (s.observations.samples["R1/robot_state"].value as { holding: boolean })
        .holding;
    while (program.needsStep() && s.tick < 10000 && !holding())
      s = program.step(1 / 60);
    expect(holding()).toBe(true);
    program.stop();
    while (program.needsStep() && s.tick < 12000) s = program.step(1 / 60);
    expect(s.status, s.error).toBe("cancelled");
    const w = s.observations.samples["world/state"].value as State;
    expect(holding()).toBe(true);
    expect(w.joined || w.delivered).toBe(false);
    expect(w.records.map((r) => r.behavior)).toEqual(["transport_to_position"]);
  } finally {
    program.dispose();
  }
}, 30000);
