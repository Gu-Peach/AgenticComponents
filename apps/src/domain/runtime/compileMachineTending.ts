import { Quaternion, Vector3 } from "three";
import { z } from "zod";
import type {
  CompiledSceneRuntime,
  SceneDevice,
} from "@/contracts/scene-execution";
import type { RuntimeBody, Vec3 } from "@/contracts/physics";
import type { SceneBundle } from "@/contracts/scene-package";
import type { SceneGeometryReader } from "./SceneGeometryReader";

const id = z.string().min(1),
  vector = z.tuple([
    z.number().finite(),
    z.number().finite(),
    z.number().finite(),
  ]);
const layout = z.object({
  kind: z.literal("parallel_machine_tending"),
  robot: id,
  source: id,
  infeed: id,
  outfeed: id,
  pickup: id,
  deposit: id,
  exit: id,
  dispatch_order: z.array(id).min(2),
  source_pitch_m: z.number().positive(),
  queue_wait_s: z.number().positive(),
});
const job = z.object({
  material: id,
  prototype: id,
  input: id,
  target: id,
  machine: id,
  station: id,
});
const goalSchema = z.object({
  scene_id: id,
  expected: z.object({
    material_count: z.number().int(),
    material_ids: z.array(id),
    pallet_count: z.literal(0),
    pallet_ids: z.array(id).length(0),
  }),
  all: z.tuple([
    z.object({
      kind: z.literal("alternating_machine_deliveries"),
      robot: id,
      stations: z.array(id),
      receiver: id,
      finished_template: id,
    }),
    z.object({ kind: z.literal("overlapping_machine_cycles") }),
    z.object({ kind: z.literal("finished_unloads_first") }),
  ]),
});

export function compileMachineTending(
  bundle: SceneBundle,
  devices: Map<string, SceneDevice>,
  geometry: SceneGeometryReader,
  world: Pick<
    CompiledSceneRuntime,
    "physics" | "bodyMap" | "visualBodies" | "robots"
  >,
  rawGoal: unknown,
) {
  const cfg = layout.parse(
      bundle.environment?.find((e) => e.kind === "parallel_machine_tending"),
    ),
    goal = goalSchema.parse(rawGoal);
  const jobs = z.array(job).min(1).parse(bundle.process.task.jobs),
    ids = jobs.map((j) => j.material);
  const device = (key: string) => {
    const d = devices.get(key);
    if (!d) throw new Error("缺少设备 " + key);
    return d;
  };
  const location = (key: string, owner: string) => {
    const p = device(owner).locations[key];
    if (!key.startsWith(owner + ".") || p?.frame !== "scene_world_m")
      throw new Error("缺少工艺点 " + key);
    return p;
  };
  const target = goal.all[0];
  if (
    goal.scene_id !== bundle.id ||
    goal.expected.material_count !== ids.length ||
    new Set(ids).size !== ids.length ||
    JSON.stringify(ids) !== JSON.stringify(goal.expected.material_ids) ||
    new Set(cfg.dispatch_order).size !== cfg.dispatch_order.length ||
    JSON.stringify(cfg.dispatch_order) !== JSON.stringify(target.stations) ||
    cfg.robot !== target.robot ||
    cfg.exit !== target.receiver ||
    !world.robots.has(cfg.robot) ||
    device(cfg.source).contract.device_type !== "material_source_station" ||
    jobs.some(
      (j, i) =>
        j.machine !== cfg.dispatch_order[i % cfg.dispatch_order.length] ||
        j.prototype !== device(cfg.source).parameters.product_spec ||
        j.prototype !== device(j.material).prototype_ref ||
        j.target !== cfg.exit,
    )
  )
    throw new Error("车床任务清单与交替路线不一致");
  location(cfg.pickup, cfg.infeed);
  location(cfg.exit, cfg.outfeed);
  location(cfg.deposit, cfg.outfeed);
  for (const line of [cfg.infeed, cfg.outfeed])
    if (!world.physics.surfaces?.some((s) => s.id === line + "/surface"))
      throw new Error("输送面未绑定 " + line);
  const hidden = new Set<number>();
  const infeedDirection = world.physics.surfaces!.find(
    (s) => s.id === cfg.infeed + "/surface",
  )!.direction;
  for (const j of jobs) {
    const d = device(j.material),
      b = world.bodyMap.get(j.material + "/body");
    const entry = location(j.input, cfg.infeed);
    if (
      !b ||
      b.role !== "material" ||
      new Vector3(...b.position).distanceTo(
        new Vector3(...entry.position).add(new Vector3(0, b.size[1] / 2, 0)),
      ) > 0.005 ||
      cfg.source_pitch_m <=
        Math.abs(infeedDirection[0]) * b.size[0] +
          Math.abs(infeedDirection[2]) * b.size[2]
    )
      throw new Error("来料姿态或供料间距不符");
    b.initiallyActive = false;
    const process = z
      .object({
        processing: z.object({
          initial_state: z.literal("raw"),
          finished_state: z.literal("finished"),
          finished_template: id,
        }),
      })
      .parse(d.contract.type_specific_contract).processing;
    const finished = device(process.finished_template);
    if (
      finished.instance_id !== target.finished_template ||
      finished.asset_kind !== "material_prefab"
    )
      throw new Error("缺少成品原型");
    const binding = world.visualBodies.find((v) => v.bodyId === b.id)!,
      bounds = finished.geometry.bounds;
    binding.finishedVariant = {
      meshes: finished.node_binding.owned_mesh_indices,
      initial: {
        position: new Vector3(...bounds.min)
          .lerp(new Vector3(...bounds.max), 0.5)
          .toArray(),
        rotation: [0, 0, 0, 1],
        velocity: [0, 0, 0],
      },
    };
    for (const mesh of binding.finishedVariant.meshes) hidden.add(mesh);
  }
  const stations = new Map(
    cfg.dispatch_order.map((machine) => {
      const d = device(machine),
        branchJobs = jobs.filter((j) => j.machine === machine),
        key = branchJobs[0]?.station;
      if (
        d.contract.device_type !== "machine_tool" ||
        !key ||
        branchJobs.some((j) => j.station !== key)
      )
        throw new Error("车床加工点未绑定 " + machine);
      const model = z
        .object({
          spindle: z.object({
            node: id,
            outward_local: vector,
            turns_per_cycle: z.number().int().positive(),
            clearance_m: z.number().positive(),
          }),
        })
        .parse(d.contract.type_specific_contract).spindle;
      const root = bundle.nodes.filter((n) => n.name === model.node);
      if (root.length !== 1) throw new Error("主轴节点不唯一 " + model.node);
      const descendants = new Set<number>();
      const visit = (i: number) => {
        descendants.add(i);
        bundle.nodes[i].children.forEach(visit);
      };
      visit(root[0].index);
      if (!d.node_binding.owned_mesh_indices.some((i) => descendants.has(i)))
        throw new Error("主轴不属于指定车床 " + machine);
      const initial = geometry.nodePose(root[0].index);
      const axis = new Vector3(...model.outward_local).applyQuaternion(
        new Quaternion(...initial.rotation),
      );
      const center = location(key, machine).position,
        delta = new Vector3(...center).sub(new Vector3(...initial.position));
      const depth = delta.dot(axis),
        size = world.bodyMap.get(branchJobs[0].material + "/body")!.size;
      if (
        Math.abs(axis.length() - 1) > 1e-6 ||
        depth < 0 ||
        depth > size[1] ||
        delta.addScaledVector(axis, -depth).length() > 0.006
      )
        throw new Error("工件装夹点偏离主轴 " + machine);
      const chuck: RuntimeBody = {
        id: machine + "/chuck",
        instanceId: machine,
        role: "support",
        motionType: "kinematic",
        sensor: true,
        position: initial.position,
        rotation: [0, 0, 0, 1],
        size: [0.04, 0.04, 0.04],
        friction: 0.6,
        restitution: 0,
      };
      world.bodyMap.set(chuck.id, chuck);
      world.physics.bodies!.push(chuck);
      world.visualBodies.push({
        instanceId: machine,
        bodyId: chuck.id,
        rootNodeIndex: root[0].index,
        meshes: [],
        future: false,
        initial: {
          position: chuck.position,
          rotation: chuck.rotation,
          velocity: [0, 0, 0],
        },
      });
      return [
        machine,
        {
          id: machine,
          key,
          center,
          axis: axis.toArray() as Vec3,
          chuck,
          rotation: new Quaternion()
            .setFromUnitVectors(new Vector3(0, 1, 0), axis)
            .toArray(),
          turns: model.turns_per_cycle,
          clearance: model.clearance_m,
          cycleTicks: Math.max(
            1,
            Math.ceil(Number(d.parameters.cycle_time_s) * 60),
          ),
        },
      ] as const;
    }),
  );
  world.bodyMap.get(world.robots.get(cfg.robot)!.toolBodyId)!.sensor = true;
  return {
    machineTending: { ...cfg, jobs, stations, goal },
    hiddenMeshes: [...hidden],
    task: { ...bundle.process.task, pallets: [] },
    subjectIds: new Map([...ids].sort().map((m, i) => [m, i + 1])),
    sourceDevice: cfg.source,
    entryDevice: cfg.infeed,
    exitDevice: cfg.outfeed,
    outfeeds: [cfg.outfeed],
    goals: {
      material_ids: ids,
      pallet_ids: [],
      deliveries: jobs.map((j) => ({
        material: j.material,
        target: j.target,
        handler: cfg.robot,
      })),
    },
  };
}
export type MachineTending = ReturnType<
  typeof compileMachineTending
>["machineTending"];
