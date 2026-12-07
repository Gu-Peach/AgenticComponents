import { Quaternion, Vector3 } from "three";
import { z } from "zod";
import type { SceneBundle } from "@/contracts/scene-package";
import type {
  CompiledSceneRuntime,
  SceneDevice,
  Vec3,
} from "@/contracts/scene-execution";
import type { RuntimeBody } from "@/contracts/physics";
import { sceneGraspFrames, selectGraspFrame } from "./materialGraspFrames";

const name = z.string().min(1);
const operation = z.object({ robot: name, point: name, tool: name });
const layout = z.object({
  kind: z.literal("conveyor_assembly"),
  root: name,
  member: name,
  loader: name,
  rack: name,
  line: name,
  dock: name,
  exit: name,
  grasp: name,
  operations: z.array(operation).min(1),
});
const goalSchema = z.object({
  scene_id: name,
  expected: z.object({
    material_count: z.literal(2),
    material_ids: z.array(name).length(2),
    pallet_count: z.literal(0),
    pallet_ids: z.array(name).length(0),
  }),
  all: z.tuple([
    z.object({
      kind: z.literal("welded_assembly_delivered"),
      root: name,
      member: name,
      loader: name,
      station: name,
      receiver: name,
      operations: z.array(operation).min(1),
    }),
    z.object({ kind: z.literal("concurrent_processing") }),
    z.object({ kind: z.literal("arms_home_at_departure") }),
  ]),
});
const vec = z.tuple([
  z.number().finite(),
  z.number().finite(),
  z.number().finite(),
]);
const ports = z.array(
  z.object({
    interface_id: name,
    local_frame: z.object({ position: vec, forward: vec }).optional(),
    capabilities: z.object({
      snap: z.object({ role: name, accepts: z.array(name) }),
    }),
  }),
);
type World = Pick<CompiledSceneRuntime, "physics" | "bodyMap" | "robots">;

export function compileConveyorAssembly(
  bundle: SceneBundle,
  devices: Map<string, SceneDevice>,
  world: World,
  rawGoal: unknown,
  leaders: Map<string, string[]>,
) {
  const cfg = layout.parse(
      bundle.environment?.find((e) => e.kind === "conveyor_assembly"),
    ),
    goal = goalSchema.parse(rawGoal);
  const task = z
    .object({
      jobs: z
        .array(z.object({ material: name, input: name, target: name }))
        .length(2),
      pallets: z.tuple([]),
    })
    .passthrough()
    .parse(bundle.process.task);
  const goalCell = goal.all[0],
    ids = task.jobs.map((j) => j.material);
  const root = world.bodyMap.get(cfg.root + "/body"),
    part = world.bodyMap.get(cfg.member + "/body");
  const design = world.physics.assemblies?.find((a) => a.root === root?.id),
    fit = design?.members[0];
  if (
    !root ||
    !part ||
    root.role !== "material" ||
    part.role !== "material" ||
    design?.trigger !== "on_confirmation" ||
    design.members.length !== 1 ||
    fit?.body !== part.id ||
    goal.scene_id !== bundle.id ||
    goalCell.root !== cfg.root ||
    goalCell.member !== cfg.member ||
    goalCell.loader !== cfg.loader ||
    goalCell.station !== cfg.dock ||
    goalCell.receiver !== cfg.exit ||
    JSON.stringify(goal.expected.material_ids) !== JSON.stringify(ids) ||
    !ids.includes(cfg.root) ||
    !ids.includes(cfg.member) ||
    task.jobs.find((j) => j.material === cfg.root)?.target !== cfg.exit ||
    task.jobs.find((j) => j.material === cfg.member)?.input !== cfg.rack
  )
    throw new Error("装配清单、配合关系与交付任务不一致");
  const device = (key: string) => {
    const d = devices.get(key);
    if (!d) throw new Error("设备未绑定 " + key);
    return d;
  };
  const loc = (key: string) => {
    const p = device(key.split(".")[0]).locations[key];
    if (p?.frame !== "scene_world_m")
      throw new Error("工位缺少世界坐标 " + key);
    return p;
  };
  const entry = task.jobs.find((j) => j.material === cfg.root)!.input;
  const line = leaders.get(cfg.line);
  if (
    !line ||
    !line.includes(loc(entry).support_device ?? "") ||
    !line.includes(loc(cfg.dock).support_device ?? "") ||
    !line.includes(loc(cfg.exit).support_device ?? "")
  )
    throw new Error("加工位或出口缺少输送支承");
  const member = device(cfg.member),
    orientation = new Quaternion(...member.geometry.world_rotation);
  const frames = sceneGraspFrames(member),
    grip = selectGraspFrame(frames, cfg.grasp);
  if (
    new Vector3(...part.position)
      .add(new Vector3(...grip.offset))
      .distanceTo(new Vector3(...loc(cfg.rack).position)) > 0.005
  )
    throw new Error("顶架抓取点与料架不匹配");
  const operations = cfg.operations.map((op) => {
    const arm = world.robots.get(op.robot),
      materialPort = ports
        .parse(member.contract.interfaces)
        .find((p) => p.interface_id === op.point);
    const tool = ports
      .parse(device(op.robot).contract.interfaces)
      .find((p) => p.interface_id === op.tool);
    if (
      !arm ||
      !materialPort?.local_frame ||
      !tool?.local_frame ||
      !materialPort.capabilities.snap.accepts.includes(
        tool.capabilities.snap.role,
      ) ||
      !tool.capabilities.snap.accepts.includes(
        materialPort.capabilities.snap.role,
      ) ||
      new Vector3(...tool.local_frame.forward).distanceTo(
        new Vector3(...arm.model.tooling.approach_axis_local!),
      ) > 0.002
    )
      throw new Error("工具与工件加工接口不匹配 " + op.robot);
    const offset = new Vector3(...materialPort.local_frame.position)
      .applyQuaternion(orientation)
      .add(new Vector3(...member.geometry.world_position))
      .sub(new Vector3(...part.position));
    if (offset.toArray().some((v, i) => Math.abs(v) > part.size[i] / 2 + 0.002))
      throw new Error("候选焊点超出顶架边界");
    return {
      ...op,
      offset: offset.toArray(),
      outward: new Vector3(...materialPort.local_frame.forward)
        .applyQuaternion(orientation)
        .normalize()
        .toArray(),
    };
  });
  if (
    !world.robots.has(cfg.loader) ||
    new Set([cfg.loader, ...operations.map((o) => o.robot)]).size !==
      operations.length + 1 ||
    new Set(operations.map((o) => o.point)).size !== operations.length ||
    JSON.stringify(goalCell.operations) !== JSON.stringify(cfg.operations)
  )
    throw new Error("装配与加工分工不符");
  for (const model of world.robots.values())
    world.bodyMap.get(model.toolBodyId)!.sensor = true;
  // Both pieces retain their model origins. The shell's contact proxy ends at the mating plane,
  // allowing a curved panel to nest inside the roof rails instead of resting above their bounding box.
  const vertical = new Vector3(0, 1, 0).applyQuaternion(
    new Quaternion(...fit.rotation),
  );
  if (vertical.y < 0.999) throw new Error("水平装配面需要朝上的配合姿态");
  const seatTop = fit.position[1] - part.size[1] / 2;
  if (seatTop > root.size[1] / 2 + 0.003 || seatTop <= -root.size[1] / 2)
    throw new Error("装配面超出车身支承高度");
  const corners: Vec3[] = [];
  for (const x of [-root.size[0] / 2, root.size[0] / 2])
    for (const y of [-root.size[1] / 2, seatTop])
      for (const z of [-root.size[2] / 2, root.size[2] / 2])
        corners.push([x, y, z]);
  root.convexParts = [corners];
  const rack: RuntimeBody = {
    id: cfg.rack + "/support",
    instanceId: cfg.rack.split(".")[0],
    role: "support",
    motionType: "static",
    position: [
      part.position[0],
      part.position[1] - part.size[1] / 2 - 0.01,
      part.position[2],
    ],
    size: [part.size[0], 0.02, part.size[2]],
    rotation: [0, 0, 0, 1],
    friction: 0.7,
    restitution: 0,
  };
  world.physics.bodies!.push(rack);
  world.bodyMap.set(rack.id, rack);
  return {
    conveyorAssembly: {
      ...cfg,
      entry,
      goal,
      operations,
      fit,
      frames,
      rackBody: rack.id,
      lineMembers: line,
      referenceOffset: new Vector3(...device(cfg.root).geometry.world_position)
        .sub(new Vector3(...root.position))
        .toArray(),
    },
    task,
    subjectIds: new Map([...ids].sort().map((id, i) => [id, i + 1])),
    sourceDevice: rack.instanceId,
    entryDevice: line[0],
    exitDevice: line.at(-1)!,
    outfeeds: [line.at(-1)!],
    goals: { material_ids: ids, pallet_ids: [], deliveries: [] },
  };
}
export type ConveyorAssembly = ReturnType<
  typeof compileConveyorAssembly
>["conveyorAssembly"];
