import type { CompiledSceneRuntime, Vec3 } from "@/contracts/scene-execution";
import type { RuntimeBody } from "@/contracts/physics";
import { createJoltBackend } from "@/runtime/physics/jolt/JoltPhysicsBackend";
import type { WarehouseJob } from "@/runtime/adapters/scene/WarehouseActionAdapter";
import { frame, pose, sum } from "./packagingMotion";

/** The moving roller bed pushes the whole stack into a fixed vertical face.
 * Require both contacts and settled velocity before handing it to the dispenser. */
export async function packagingGate(c: CompiledSceneRuntime) {
  const cfg = c.layerPackaging!,
    p = cfg.plans[0],
    bottom = c.bodyMap.get(p.id + "/body")!,
    upper = cfg.plans.at(-1)!;
  const height = upper.initial[1] - p.initial[1] + bottom.size[1],
    dy = (height - bottom.size[1]) / 2;
  const stop = c.physics.bodies!.find((b) => b.id === "Stop/face")!;
  const entry = c.devices.get("Main")!.locations["Main.entry"].position,
    end = c.devices.get("Gate")!.locations[cfg.stack_stop].position;
  const lo = entry[0] - bottom.size[0],
    hi = stop.position[0] + 0.12;
  const bed: RuntimeBody = {
    ...stop,
    id: "Gate/bed",
    role: "conveying_support",
    position: [(lo + hi) / 2, end[1] - 0.035, end[2]],
    size: [hi - lo, 0.07, 1.5],
  };
  const stack: RuntimeBody = {
    ...bottom,
    id: "Gate/stack",
    size: [bottom.size[0], height, bottom.size[2]],
    mass: bottom.mass! * cfg.plans.length,
    initiallyActive: false,
  };
  const support = "Gate/rollers";
  const physics = await createJoltBackend({
    ...c.physics,
    bodies: [bed, stack, stop],
    surfaces: [
      { id: support, bodyId: bed.id, direction: [1, 0, 0], normal: [0, 1, 0] },
    ],
    assemblies: [],
    carrierBindings: [],
    targetBodyId: stack.id,
  });
  let active = false;
  return {
    physics,
    step(dt: number) {
      if (active) physics.step(dt);
    },
    job(
      initial: Vec3,
      observe: (p: Vec3) => void,
      accept: () => void,
    ): WarehouseJob {
      let settled = 0,
        done = false,
        cancelled = false;
      const speed = Number(c.devices.get("Gate")!.parameters.speed_mps);
      const sample = () => physics.readBody!(stack.id);
      return {
        begin() {
          physics.activateBodies!([
            { id: stack.id, pose: pose(frame(sum(initial, [0, dy, 0]))) },
          ]);
          active = true;
          physics.setSurfaceSpeeds!({ [support]: speed });
        },
        before() {},
        after() {
          if (!active || cancelled) return;
          const f = sample(),
            contact = physics.bodiesInContact!(stack.id, stop.id);
          observe(sum(f.position, [0, -dy, 0]));
          if (contact) physics.setSurfaceSpeeds!({ [support]: 0 });
          settled =
            contact &&
            physics.hasContactSupport!(stack.id, support) &&
            Math.hypot(...f.velocity) < 0.025 &&
            Math.hypot(...f.angularVelocity!) < 0.035
              ? settled + 1
              : 0;
          if (settled >= 4) {
            accept();
            done = true;
            active = false;
            physics.deactivateBodies!([stack.id]);
          }
        },
        complete: () => done,
        stopped: () =>
          !active || (cancelled && Math.hypot(...sample().velocity) < 0.025),
        cancel() {
          cancelled = true;
          physics.setSurfaceSpeeds!({ [support]: 0 });
        },
      };
    },
  };
}
