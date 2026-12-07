import { describe, expect, it } from "vitest";
import type {
  AssemblyDefinition,
  PhysicsConfig,
  RuntimeBody,
} from "../src/contracts/physics";
import { createJoltBackend } from "../src/runtime/physics/jolt/JoltPhysicsBackend";

function fixture(trigger: AssemblyDefinition["trigger"] = "on_confirmation") {
  const body = (
    id: string,
    x: number,
    role: RuntimeBody["role"] = "material",
  ): RuntimeBody => ({
    id,
    instanceId: id,
    role,
    motionType: role === "tool" ? "kinematic" : "dynamic",
    size: [0.18, 0.1, 0.18],
    position: [x, 0.05, 0],
    rotation: [0, 0, 0, 1],
    mass: id === "base" ? 2 : 1,
    friction: 0.7,
    restitution: 0,
    sensor: role === "tool",
  });
  const a: AssemblyDefinition = {
    root: "base",
    trigger,
    positionTolerance: 0.006,
    angleTolerance: 0.04,
    members: [{ body: "lid", position: [0.2, 0, 0], rotation: [0, 0, 0, 1] }],
  };
  const b = body("base", 0);
  const config: PhysicsConfig = {
    surfacePosition: [0, 0, 0],
    surfaceSize: [3, 0.1, 3],
    rotation: [0, 0, 0, 1],
    materialPosition: b.position,
    materialSize: b.size,
    mass: 2,
    friction: 0.7,
    bodies: [
      b,
      body("lid", 0.2),
      body("pallet", 1, "carrier"),
      body("hand", 0, "tool"),
      {
        ...body("floor", 0),
        role: "support",
        position: [0, -0.05, 0],
        size: [3, 0.1, 3],
        motionType: "static",
      },
    ],
    surfaces: [],
    assemblies: [a],
    targetBodyId: "base",
  };
  return config;
}

describe("rigid workpiece assembly", () => {
  it("rejects a poor fit, snaps once, then carries and picks the complete compound", async () => {
    const p = await createJoltBackend(fixture());
    try {
      const lid = p.readBody!("lid");
      p.deactivateBodies!(["lid"]);
      p.activateBodies!([
        { id: "lid", pose: { ...lid, position: [0.3, 0.05, 0] } },
      ]);
      expect(() => p.snapAssembly!("base")).toThrow(/对齐/);
      expect(p.assemblyRoot!("lid")).toBeUndefined();
      p.deactivateBodies!(["lid"]);
      p.activateBodies!([{ id: "lid", pose: lid }]);
      p.createGrasp!("g", "hand", "lid");
      expect(() => p.snapAssembly!("base")).toThrow(/释放/);
      p.removeGrasp!("g");
      p.snapAssembly!("base");
      p.snapAssembly!("base");
      expect(p.bodyMass!("lid")).toBeCloseTo(3);
      expect(p.assemblyRoot!("lid")).toBe("base");
      expect(p.isCarriedBy!("lid", "base")).toBe(false);
      p.bindLoad!("pallet", "base");
      expect(p.isCarriedBy!("lid", "pallet")).toBe(true);
      p.createGrasp!("g", "hand", "lid");
      expect(p.hasGraspForBody!("base")).toBe(true);
      expect(p.isCarriedBy!("base", "pallet")).toBe(false);
      p.removeGrasp!("g");
      expect(() => p.deactivateBodies!(["lid"])).toThrow();
      p.deactivateBodies!(["base"]);
      expect(p.isBodyActive!("lid")).toBe(false);
      expect(() => p.activateBodies!([{ id: "lid", pose: lid }])).toThrow();
      p.activateBodies!([
        {
          id: "base",
          pose: {
            position: [0, 1, 0],
            rotation: [0, Math.SQRT1_2, 0, Math.SQRT1_2],
            velocity: [0, 0, 0],
          },
        },
      ]);
      const part = p.readBody!("lid");
      expect(part.position[0]).toBeCloseTo(0);
      expect(part.position[1]).toBeCloseTo(1);
      expect(part.position[2]).toBeCloseTo(-0.2);
    } finally {
      p.dispose();
    }
  });
  it("passively snaps aligned free parts without adding a machine command", async () => {
    const p = await createJoltBackend(fixture("on_alignment"));
    try {
      for (let i = 0; i < 120 && !p.assemblyRoot!("lid"); i++) p.step(1 / 60);
      expect(p.assemblyRoot!("lid")).toBe("base");
      expect(p.bodyMass!("base")).toBeCloseTo(3);
    } finally {
      p.dispose();
    }
  });
});
