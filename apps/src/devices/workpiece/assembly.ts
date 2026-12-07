import { z } from "zod";
import { Quaternion, Vector3 } from "three";
import {
  sceneGraspFrames,
  selectGraspFrame,
} from "@/domain/runtime/materialGraspFrames";
import type { AssemblyDefinition, RuntimeBody } from "@/contracts/physics";
import type { SceneDevice } from "@/contracts/scene-execution";

export const assemblyProperty = z
  .object({
    mode: z.literal("rigid_compound"),
    frame: z.literal("root_body_local_m"),
    trigger: z
      .enum(["on_alignment", "on_confirmation"])
      .default("on_alignment"),
    position_tolerance_m: z.number().finite().positive(),
    angle_tolerance_deg: z.number().positive().max(180),
    members: z
      .array(
        z
          .object({
            material: z.string().min(1),
            position_m: z
              .tuple([
                z.number().finite(),
                z.number().finite(),
                z.number().finite(),
              ])
              .optional(),
            match: z
              .object({
                point: z.string().min(1),
                other_material: z.string().min(1),
                other_point: z.string().min(1),
              })
              .strict()
              .optional(),
            rotation_quaternion: z
              .tuple([z.number(), z.number(), z.number(), z.number()])
              .refine((q) => Math.abs(Math.hypot(...q) - 1) < 1e-5),
          })
          .strict()
          .refine(
            (m) => !!m.position_m !== !!m.match,
            "Specify one assembly location or point match",
          ),
      )
      .min(1),
  })
  .strict();

export function compileWorkpieceAssemblies(
  devices: Map<string, SceneDevice>,
  bodies: RuntimeBody[],
): AssemblyDefinition[] {
  const dynamic = new Set(
    bodies
      .filter((b) => b.role === "material" && b.motionType === "dynamic")
      .map((b) => b.instanceId),
  );
  const used = new Set<string>();
  const definitions: AssemblyDefinition[] = [];
  for (const id of dynamic) {
    const model = devices.get(id)!.contract.type_specific_contract as {
      assembly?: unknown;
    };
    if (model.assembly === undefined) continue;
    const p = assemblyProperty.parse(model.assembly);
    for (const part of [id, ...p.members.map((m) => m.material)]) {
      if (!dynamic.has(part) || used.has(part))
        throw new Error("装配明细引用缺失或重复的活动物料：" + part);
      used.add(part);
    }
    // Each member orientation is relative to the root. Resolve the translations
    // so paired material points coincide, even when the parent is another member.
    const angles = new Map([
      [id, new Quaternion()],
      ...p.members.map(
        (m) => [m.material, new Quaternion(...m.rotation_quaternion)] as const,
      ),
    ]);
    const offsets = new Map([[id, new Vector3()]]);
    const pending = new Set<string>();
    const position = (name: string): Vector3 => {
      const cached = offsets.get(name);
      if (cached) return cached;
      const m = p.members.find((row) => row.material === name);
      if (!m || pending.has(name))
        throw new Error("Invalid assembly point chain: " + name);
      pending.add(name);
      let offset: Vector3;
      if (m.position_m) offset = new Vector3(...m.position_m);
      else {
        const match = m.match!,
          relative = position(match.other_material);
        const point = selectGraspFrame(
          sceneGraspFrames(devices.get(name)!, "process_points"),
          match.point,
        );
        const receiver = selectGraspFrame(
          sceneGraspFrames(
            devices.get(match.other_material)!,
            "process_points",
          ),
          match.other_point,
        );
        const ownQ = angles.get(name)!,
          otherQ = angles.get(match.other_material)!;
        if (
          new Vector3(...point.outward)
            .applyQuaternion(ownQ)
            .negate()
            .angleTo(new Vector3(...receiver.outward).applyQuaternion(otherQ)) >
          (p.angle_tolerance_deg * Math.PI) / 180
        )
          throw new Error("Assembly point normals do not mate: " + name);
        offset = relative
          .clone()
          .add(new Vector3(...receiver.offset).applyQuaternion(otherQ))
          .sub(new Vector3(...point.offset).applyQuaternion(ownQ));
      }
      pending.delete(name);
      offsets.set(name, offset);
      return offset;
    };
    definitions.push({
      root: id + "/body",
      trigger: p.trigger,
      positionTolerance: p.position_tolerance_m,
      angleTolerance: (p.angle_tolerance_deg * Math.PI) / 180,
      members: p.members.map((m) => ({
        body: m.material + "/body",
        position: position(m.material).toArray(),
        rotation: m.rotation_quaternion,
      })),
    });
  }
  return definitions;
}
