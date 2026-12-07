import { PropertyBinding, Quaternion, Vector3 } from "three";
import { z } from "zod";
import type { SceneBundle } from "@/contracts/scene-package";
import type {
  CompiledSceneRuntime,
  SceneDevice,
  Vec3,
} from "@/contracts/scene-execution";
import type { RuntimeBody } from "@/contracts/physics";
import type { SceneGeometryReader } from "./SceneGeometryReader";
import { validateCarrierManifest } from "@/devices/workpiece/behavior";

const id = z.string().min(1),
  vec = z.tuple([
    z.number().finite(),
    z.number().finite(),
    z.number().finite(),
  ]);
const lane = z.object({
  conveyor: id,
  robot: id,
  pickup: id,
  load: id,
  in_rail: id,
  out_rail: id,
});
const layout = z.object({
  kind: z.literal("parallel_pallet_loading"),
  box_line: id,
  source: id,
  pallet_source: id,
  infeed: id,
  input_shuttle: id,
  output_shuttle: id,
  lanes: z.tuple([lane, lane]),
  exit_line: id,
  parking_points: z.array(id).min(2),
  ramp: z.array(id).min(3),
  exit_geometry: z.object({
    ramp_start: vec,
    bend_start: vec,
    bend_center: vec,
    bend_end: vec,
  }),
  feed_gap_m: z.number().positive(),
  wait_s: z.number().positive(),
});
const order = z.object({
  scene_id: id,
  expected: z.object({
    material_count: z.number().int(),
    material_ids: z.array(id),
    pallet_count: z.number().int(),
    pallet_ids: z.array(id),
  }),
  all: z.tuple([
    z.object({
      kind: z.literal("loaded_pallets_parked"),
      pallets: z.array(
        z.object({ id, items: z.array(id), robot: id, target: id }),
      ),
    }),
    z.object({
      kind: z.literal("alternating_parallel_picks"),
      robots: z.tuple([id, id]),
    }),
    z.object({ kind: z.literal("all_drives_stopped") }),
  ]),
});
const batch = z
  .object({
    pallets: z
      .array(
        z.object({
          id,
          prototype_ref: id,
          items: z
            .array(z.object({ material: id, target: id, category: id }))
            .min(1),
        }),
      )
      .min(2),
  })
  .passthrough();
type World = Pick<
  CompiledSceneRuntime,
  "robots" | "physics" | "bodyMap" | "visualBodies"
>;
export function compileParallelLoading(
  bundle: SceneBundle,
  devices: Map<string, SceneDevice>,
  world: World,
  geometry: SceneGeometryReader,
  leaders: Map<string, string[]>,
  goalData: unknown,
) {
  const cfg = layout.parse(
      bundle.environment?.find((e) => e.kind === "parallel_pallet_loading"),
    ),
    task = batch.parse(bundle.process.task),
    goal = order.parse(goalData);
  const pallets = task.pallets,
    ids = pallets.flatMap((p) => p.items.map((i) => i.material)),
    pids = pallets.map((p) => p.id);
  const same = (a: unknown, b: unknown) =>
    JSON.stringify(a) === JSON.stringify(b);
  if (
    goal.scene_id !== bundle.id ||
    pids.length % 2 !== 0 ||
    cfg.parking_points.length !== pids.length ||
    new Set(cfg.parking_points).size !== pids.length ||
    goal.expected.pallet_count !== pids.length ||
    goal.expected.material_count !== ids.length ||
    !same(goal.expected.material_ids, ids) ||
    !same(goal.expected.pallet_ids, pids) ||
    new Set([...ids, ...pids]).size !== ids.length + pids.length ||
    !same(
      goal.all[1].robots,
      cfg.lanes.map((l) => l.robot),
    ) ||
    goal.all[0].pallets.length !== pids.length
  )
    throw new Error("双线托盘订单与任务书不符");
  validateCarrierManifest(pallets, devices);
  const device = (k: string) => {
    const d = devices.get(k);
    if (!d) throw new Error("设备缺失 " + k);
    return d;
  };
  const location = (k: string) => {
    const p = device(k.split(".")[0]).locations[k];
    if (p?.frame !== "scene_world_m") throw new Error("缺少世界工位 " + k);
    return p.position;
  };
  const body = (k: string) => world.bodyMap.get(k + "/body")!;
  const add = (b: RuntimeBody) => {
    world.bodyMap.set(b.id, b);
    world.physics.bodies!.push(b);
  };
  function support(
    id: string,
    instanceId: string,
    position: Vec3,
    size: Vec3,
  ): RuntimeBody {
    const b: RuntimeBody = {
      id,
      instanceId,
      position: [...position],
      size,
      rotation: [0, 0, 0, 1],
      motionType: "kinematic",
      role: "conveying_support",
      sensor: true,
      friction: 0.8,
      restitution: 0,
    };
    add(b);
    return b;
  }
  for (const l of cfg.lanes) {
    if (
      !world.robots.has(l.robot) ||
      (
        device(l.robot).contract.type_specific_contract as {
          kinematic_family: string;
        }
      ).kinematic_family !== "four_axis_parallelogram" ||
      l.pickup.split(".")[0] !== cfg.box_line ||
      l.load.split(".")[0] !== l.conveyor
    )
      throw new Error("装载臂或输送线绑定错误");
    location(l.pickup);
    location(l.load);
    location(l.in_rail);
    location(l.out_rail);
    world.bodyMap.get(world.robots.get(l.robot)!.toolBodyId)!.sensor = true;
  }
  const makeShuttle = (k: string) => {
    const d = device(k),
      model = z
        .object({
          simulation: z.object({
            moving_node: id,
            deck_height_m: z.number(),
            axis_world: vec,
          }),
        })
        .parse(d.contract.type_specific_contract).simulation;
    const found = bundle.nodes.filter(
      (n) => PropertyBinding.sanitizeNodeName(n.name) === model.moving_node,
    );
    if (found.length !== 1 || !same(model.axis_world, [1, 0, 0]))
      throw new Error("横移台节点或轴向错误");
    const meshes: number[] = [];
    const visit = (i: number) => {
      if (bundle.nodes[i].mesh !== null && bundle.nodes[i].mesh !== undefined)
        meshes.push(i);
      bundle.nodes[i].children.forEach(visit);
    };
    visit(found[0].index);
    if (
      !meshes.length ||
      meshes.some(
        (i) =>
          !(
            k === cfg.input_shuttle ? device(cfg.infeed) : d
          ).node_binding.owned_mesh_indices.includes(i),
      )
    )
      throw new Error("滑轨不拥有移动台面");
    const vertices = geometry.convexParts(meshes, [0, 0, 0], 1).flat();
    const min = new Vector3(Infinity, Infinity, Infinity),
      max = min.clone().negate();
    for (const p of vertices) {
      min.min(new Vector3(...p));
      max.max(new Vector3(...p));
    }
    const center = min.clone().lerp(max, 0.5).toArray();
    center[1] = model.deck_height_m;
    if (Math.abs(max.y - center[1]) > 0.006)
      throw new Error("横移台接触高度偏离模型");
    const b = support(k + "/carriage", k, center, [
      max.x - min.x,
      0.015,
      max.z - min.z,
    ]);
    world.visualBodies.push({
      instanceId: k,
      bodyId: b.id,
      meshes: [],
      rootNodeIndex: found[0].index,
      future: false,
      initial: {
        position: [...center],
        rotation: b.rotation,
        velocity: [0, 0, 0],
      },
    });
    const targets = new Map(
      Object.keys(d.locations).map((key) => [
        key,
        location(key)[0] - center[0],
      ]),
    );
    return {
      id: k,
      body: b,
      targets,
      limits: [
        Math.min(0, ...targets.values()) - 0.002,
        Math.max(0, ...targets.values()) + 0.002,
      ] as [number, number],
    };
  };
  const input = makeShuttle(cfg.input_shuttle),
    output = makeShuttle(cfg.output_shuttle);
  const guides = new Map<string, RuntimeBody>(),
    offsets = new Map<string, Vec3>(),
    slots = new Map<
      string,
      { pallet: string; target: string; support: string }
    >();
  const arrivals: string[] = [];
  for (let i = 0; i < pallets.length; i++) {
    const p = pallets[i],
      pd = device(p.id),
      pb = body(p.id),
      l = cfg.lanes[i % 2],
      expected = goal.all[0].pallets[i];
    if (
      !same(
        p.items.map((x) => x.material),
        expected.items,
      ) ||
      p.id !== expected.id ||
      expected.robot !== l.robot ||
      expected.target !== cfg.parking_points[i] ||
      !expected.target.startsWith(cfg.exit_line + ".") ||
      p.items.length !== 6 ||
      pd.prototype_ref !== device(cfg.pallet_source).parameters.product_spec
    )
      throw new Error("托盘身份、槽位或装载设备不符");
    const stop = location(expected.target);
    if (
      i &&
      location(goal.all[0].pallets[i - 1].target)[0] - stop[0] <
        pb.size[2] + 0.02
    )
      throw new Error("满盘停车间隔不足");
    const guide = support(p.id + "/rollers", p.id, pd.geometry.world_position, [
      pb.size[0],
      0.015,
      pb.size[2],
    ]);
    pb.initiallyActive = false;
    guides.set(p.id, guide);
    offsets.set(
      p.id,
      new Vector3(...pb.position).sub(new Vector3(...guide.position)).toArray(),
    );
    for (const item of p.items) {
      const m = body(item.material),
        sl = pd.locations[item.target];
      if (
        !m ||
        sl?.frame !== "carrier_local_m" ||
        device(item.material).prototype_ref !==
          device(cfg.source).parameters.product_spec
      )
        throw new Error("错误的装盘槽位");
      const center = new Vector3(...sl.position).applyQuaternion(
        new Quaternion(...pd.geometry.world_rotation),
      );
      if (
        Math.abs(center.x) + m.size[0] / 2 > pb.size[0] / 2 + 0.002 ||
        Math.abs(center.z) + m.size[2] / 2 > pb.size[2] / 2 + 0.002
      )
        throw new Error("物料超出托盘边缘");
      const below = p.items.find((x) => {
        const a = pd.locations[x.target].position,
          b = sl.position;
        return (
          Math.hypot(a[0] - b[0], a[1] - b[1]) < 0.001 &&
          Math.abs(b[2] - a[2] - m.size[1]) < 0.002
        );
      });
      if (!below && sl.support_layer !== "deck")
        throw new Error("上层物料缺少支承");
      m.initiallyActive = false;
      slots.set(item.material, {
        pallet: p.id,
        target: item.target,
        support: below ? body(below.material).id : pb.id,
      });
    }
    if (i % 2) {
      const first = pallets[i - 1];
      for (let j = 0; j < p.items.length; j++)
        arrivals.push(first.items[j].material, p.items[j].material);
    }
  }
  const checkedSurfaces = leaders.get(cfg.box_line);
  if (!checkedSurfaces?.length) throw new Error("缺少箱料输送面");
  const idsOrdered = [...ids].sort().concat([...pids].sort());
  return {
    parallelLoading: {
      ...cfg,
      goal,
      pallets,
      input,
      output,
      guides,
      offsets,
      slots,
      arrivals,
      boxDrives: checkedSurfaces,
    },
    task,
    subjectIds: new Map(idsOrdered.map((k, i) => [k, i + 1])),
    sourceDevice: cfg.pallet_source,
    entryDevice: cfg.lanes[0].conveyor,
    exitDevice: cfg.exit_line,
    outfeeds: [cfg.exit_line],
    goals: { material_ids: ids, pallet_ids: pids, deliveries: [] },
  };
}
export type ParallelLoading = ReturnType<
  typeof compileParallelLoading
>["parallelLoading"];
