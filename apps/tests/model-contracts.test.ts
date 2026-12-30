import { readFileSync } from "node:fs";
import { expect, it, vi, afterEach } from "vitest";
import { sceneModelIndexSchema } from "@/contracts/catalog";
import { createEmptyProject, instantiate } from "@/domain/catalog";
import { normalizeDeviceSpec } from "@/domain/normalizeDeviceSpec";
import { resolveDeviceAction } from "@/devices/registry";
import { carryingProperties } from "@/devices/workpiece/behavior";
import { compileRigidBody } from "@/domain/runtime/compileRigidBody";
import { compileRobotArm } from "@/domain/runtime/compileRobotArm";
import { validateRobotAsset } from "@/domain/runtime/validateRobotAsset";
import { RobotKinematics } from "@/runtime/kinematics/RobotKinematics";
import { RuntimeKernel } from "@/runtime/engine/RuntimeKernel";
import { createJoltBackend } from "@/runtime/physics/jolt/JoltPhysicsBackend";
import { compileGraspFrames } from "@/domain/runtime/materialGraspFrames";
import type { RuntimeBody } from "@/contracts/physics";
import {
  fetchSceneModelCatalog,
  fetchPublicDefinition,
} from "@/services/PublicModelCatalog";
import { parseProject, semanticIssues } from "@/validation/contracts";

const catalog = sceneModelIndexSchema.parse(
  JSON.parse(readFileSync("public/modles/scene-models.json", "utf8")),
);
const read = (url: string) => readFileSync("public" + url);
const spec = (url: string) =>
  normalizeDeviceSpec(JSON.parse(read(url).toString()));
afterEach(() => vi.unstubAllGlobals());

it("opens and round-trips every independent DeviceSpec through the public catalog", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string) => new Response(read(path))),
  );
  const entries = await fetchSceneModelCatalog();
  expect(new Set(entries.map((e) => e.schemaUrl)).size).toBe(entries.length);
  const project = createEmptyProject();
  for (const e of entries) {
    const d = await fetchPublicDefinition(e);
    expect(d.template, e.id).toBe(false);
    expect(d.source?.device_spec_id).toBe(e.specId);
    expect(d.asset.rootNode).toBe(e.id);
    expect(d.asset.sha256).toBe(e.modelSha256);
    expect(d.spatialInterfaces!.length, e.id).toBeGreaterThan(1);
    expect(d.spatialInterfaces!.every((p) => p.local_frame)).toBe(true);
    expect(semanticIssues(d), e.id).toEqual([]);
    for (const b of d.behaviors.filter((b) => b.schedulable)) {
      expect(
        () => resolveDeviceAction(d.source!, b.id),
        e.id + "." + b.id,
      ).not.toThrow();
    }
    const instance = instantiate(d, project.instances.length);
    if (d.source?.contract_version === "1.3") {
      const { body } = compileRigidBody(d, instance);
      expect(body.role).toBe(
        d.deviceType === "conveyor" ? "conveying_support" : "material",
      );
      if (d.typeSpecificContract.carrying)
        expect(carryingProperties(d.source!)?.slots.length).toBeGreaterThan(0);
    }
    project.definitions.push(d);
    project.instances.push(instance);
  }
  expect(
    parseProject(JSON.parse(JSON.stringify(project))).instances,
  ).toHaveLength(entries.length);
}, 30000);

it.each(catalog.entries.filter((e) => e.deviceType === "robot_arm"))(
  "checks actual GLB pivots, tool position and joint execution for $id",
  (e) => {
    const d = spec(e.schemaUrl);
    const instance = instantiate(d, 0);
    instance.transform.position = [0, 0, 0];
    const scene = compileRobotArm(d, instance, 1);
    validateRobotAsset(scene, Uint8Array.from(read(e.modelUrl)).buffer);
    const tcp = new RobotKinematics(scene).forward([0, 0, 0, 0, 0, 0]).tcp
      .position;
    const tip = d.spatialInterfaces!.find(
      (p) => p.interface_id !== "mount_base",
    )!.local_frame!.position;
    expect(Math.hypot(...tip.map((x, i) => x - tcp[i]))).toBeLessThan(1e-5);
    const kernel = new RuntimeKernel(scene);
    try {
      kernel.submitAction({
        requestId: 1,
        instanceId: instance.instanceId,
        behaviorId: "move_joints",
        steps: [{ kind: "move_joints", q: [0.2, 0, 0, 0, 0, 0] }],
      });
      for (let tick = 0; tick < 180; tick++) kernel.step(1 / 60);
      expect(kernel.snapshot().request?.status).toBe("succeeded");
      expect(kernel.snapshot().robot?.q[0]).toBeCloseTo(0.2, 4);
    } finally {
      kernel.stop();
    }
  },
);

it("settles every workpiece on a common floor and resolves its named grasp in the body frame", async () => {
  const stock = catalog.entries
    .filter((e) => e.deviceType === "workpiece")
    .map((e, i) => {
      const d = spec(e.schemaUrl),
        item = instantiate(d, i);
      item.instanceId = e.id;
      item.transform.position = [(i % 6) * 6, 0.02, Math.floor(i / 6) * 6];
      const { body, bodyLocal } = compileRigidBody(d, item);
      const frames = compileGraspFrames(
        d.typeSpecificContract.grasping,
        bodyLocal.clone().invert(),
      );
      expect(frames.preferred).toBeTruthy();
      expect(frames.points[frames.preferred!]).toBeDefined();
      return body;
    });
  const floor: RuntimeBody = {
    id: "floor",
    instanceId: "floor",
    role: "ground",
    motionType: "static",
    size: [40, 0.1, 40],
    position: [15, -0.05, 15],
    rotation: [0, 0, 0, 1],
    friction: 0.6,
    restitution: 0,
  };
  const physics = await createJoltBackend({
    bodies: [floor, ...stock],
    surfaces: [],
    targetBodyId: stock[0].id,
    surfacePosition: floor.position,
    rotation: floor.rotation,
    surfaceSize: floor.size,
    materialPosition: stock[0].position,
    materialSize: stock[0].size,
    mass: stock[0].mass!,
    friction: floor.friction,
  });
  try {
    for (let tick = 0; tick < 120; tick++) physics.step(1 / 60);
    for (const part of stock) {
      const pose = physics.readBody!(part.id);
      expect(
        Math.abs(pose.position[1] - part.size[1] / 2),
        part.id,
      ).toBeLessThan(0.003);
      expect(Math.hypot(...pose.velocity), part.id).toBeLessThan(0.01);
    }
  } finally {
    physics.dispose();
  }
});
