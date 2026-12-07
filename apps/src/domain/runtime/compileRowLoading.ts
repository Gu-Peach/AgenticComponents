import { Box3, Matrix4, Quaternion, Vector3 } from "three";
import { mergeCoupledConveyors } from "./mergeCoupledConveyors";
import { z } from "zod";
import type {
  CompiledSceneRuntime,
  SceneDevice,
  Vec3,
} from "@/contracts/scene-execution";
import type { BodyPose, RuntimeBody } from "@/contracts/physics";
import type { SceneBundle } from "@/contracts/scene-package";
import type { SceneGeometryReader } from "./SceneGeometryReader";

const name = z.string().min(1),
  height = z.number().finite(),
  vec = z.tuple([height, height, height]);
const layout = z.object({
  kind: z.literal("row_pallet_loading"),
  pallet: name,
  carton_source: name,
  pallet_source: name,
  material_line: z.array(name).min(1),
  pallet_line: z.array(name).min(1),
  roller: name,
  deck: name,
  lift: name,
  pusher: name,
  continuous_runs: z.array(z.array(name).min(2)),
  end_stop: z.object({ node: name, face_x_m: height }),
  columns: z.array(name).min(2),
  dock: name,
  exit: name,
  carton_orientation: z
    .tuple([height, height, height, height])
    .refine((q) => Math.abs(Math.hypot(...q) - 1) < 1e-6),
  release_spacing_m: z.number().positive(),
});
const order = z.object({
  scene_id: name,
  expected: z.object({
    material_count: z.number(),
    material_ids: z.array(name),
    pallet_count: z.literal(1),
    pallet_ids: z.tuple([name]),
  }),
  all: z.tuple([
    z.object({
      kind: z.literal("loaded_rows_departed"),
      carrier: name,
      dock: name,
      exit: name,
      rows: z.array(z.array(name).min(1)).min(1),
    }),
    z.object({ kind: z.literal("parallel_infeeds") }),
    z.object({ kind: z.literal("drives_stopped") }),
  ]),
});
const liftModel = z.object({
  platform_node: name,
  belt_node: name,
  rest_surface_height_m: height,
  receive_height_m: height,
  loading_height_m: height,
  departure_height_m: height,
});
type World = Pick<CompiledSceneRuntime, "bodyMap" | "visualBodies" | "physics">;
export function compileRowLoading(
  bundle: SceneBundle,
  devices: Map<string, SceneDevice>,
  geometry: SceneGeometryReader,
  world: World,
  rawGoal: unknown,
) {
  const l = layout.parse(
      bundle.environment?.find((e) => e.kind === "row_pallet_loading"),
    ),
    goal = order.parse(rawGoal);
  const task = z
    .object({
      pallets: z.tuple([
        z.object({
          id: name,
          items: z
            .array(z.object({ material: name, category: name, target: name }))
            .min(1),
        }),
      ]),
    })
    .passthrough()
    .parse(bundle.process.task);
  const pallet = task.pallets[0],
    items = pallet.items,
    ids = items.map((i) => i.material),
    delivery = goal.all[0],
    width = l.columns.length;
  if (
    goal.scene_id !== bundle.id ||
    goal.expected.material_count !== ids.length ||
    new Set(ids).size !== ids.length ||
    JSON.stringify(ids) !== JSON.stringify(goal.expected.material_ids) ||
    JSON.stringify(ids) !== JSON.stringify(delivery.rows.flat()) ||
    delivery.rows.some((row) => row.length !== width) ||
    [goal.expected.pallet_ids[0], pallet.id, delivery.carrier].some(
      (id) => id !== l.pallet,
    ) ||
    delivery.dock !== l.dock ||
    delivery.exit !== l.exit
  )
    throw new Error("排装订单、托盘身份和独立任务书不一致");
  const rows = Array.from({ length: ids.length / width }, (_, i) =>
    ids.slice(i * width, (i + 1) * width),
  );
  const device = (id: string) => {
    const d = devices.get(id);
    if (!d) throw new Error("排装设备缺失 " + id);
    return d;
  };
  const body = (id: string) => world.bodyMap.get(id + "/body")!;
  const location = (key: string) => {
    const d = device(key.split(".")[0]),
      loc = d.locations[key];
    if (!loc || loc.frame !== "scene_world_m")
      throw new Error("排装点未绑定 " + key);
    return loc;
  };
  const leaders = new Map([
    [l.roller, l.material_line],
    [l.deck, l.pallet_line],
  ]);
  if (
    new Set([...l.material_line, ...l.pallet_line]).size !==
    l.material_line.length + l.pallet_line.length
  )
    throw new Error("进料驱动被重复分配");
  for (const [id, line] of leaders) {
    if (
      !line.includes(id) ||
      !Object.values(bundle.drive_groups ?? {}).some(
        (g) => JSON.stringify(g.members) === JSON.stringify(line),
      ) ||
      line.some((k) => body(k)?.role !== "conveying_support")
    )
      throw new Error("输送线成员与模型不一致");
  }
  const byName = (label: string) => {
    const matches = bundle.nodes.filter(
      (n) => n.name === label || n.name.replace(/\s/g, "_") === label,
    );
    if (matches.length !== 1) throw new Error("机构节点不唯一 " + label);
    return matches[0].index;
  };
  const containsNode = (root: number, node: number): boolean =>
    root === node ||
    bundle.nodes[root].children.some((child) => containsNode(child, node));
  const simulation = (id: string) =>
    (device(id).contract.type_specific_contract as { simulation: unknown })
      .simulation;
  const lift = liftModel.parse(simulation(l.lift)),
    push = z
      .object({
        moving_node: name,
        blade_mesh: name,
        axis_world: vec,
        limits_m: z.tuple([height, height]),
      })
      .parse(simulation(l.pusher));
  const p = body(l.pallet),
    deck = body(l.deck),
    roller = body(l.roller),
    carrier = device(l.pallet);
  if (
    !p ||
    p.role !== "carrier" ||
    new Set(items.map((i) => i.target)).size !== ids.length ||
    device(l.carton_source).contract.device_type !==
      "material_source_station" ||
    device(l.pallet_source).parameters.product_spec !== carrier.prototype_ref ||
    ids.some(
      (id) =>
        device(id).prototype_ref !==
        device(l.carton_source).parameters.product_spec,
    )
  )
    throw new Error("供料原型或槽位错误");
  const rollerTop = roller.position[1] + roller.size[1] / 2;
  if (Math.abs(rollerTop - (lift.loading_height_m + p.size[1])) > 0.005)
    throw new Error("托盘装载高度与滚筒面不齐平");
  deck.motionType = "kinematic";
  const halfSize = new Vector3(...body(ids[0]).size).multiplyScalar(0.5);
  const cartonBounds = new Box3(halfSize.clone().negate(), halfSize);
  const boxSize = cartonBounds
    .applyMatrix4(
      new Matrix4().makeRotationFromQuaternion(
        new Quaternion(...l.carton_orientation),
      ),
    )
    .getSize(new Vector3());
  const slots = new Map<string, Vec3>();
  const relativeOrigin = new Vector3(...carrier.geometry.world_position).sub(
    new Vector3(...p.position),
  );
  for (const item of items) {
    const loc = carrier.locations[item.target],
      material = body(item.material);
    if (
      !loc ||
      loc.frame !== "carrier_local_m" ||
      loc.support_layer !== "deck" ||
      !material
    )
      throw new Error("缺少托盘承载槽位");
    const offset = new Vector3(...loc.position)
      .applyQuaternion(new Quaternion(...carrier.geometry.world_rotation))
      .add(relativeOrigin);
    if (
      Math.abs(offset.x) + boxSize.x / 2 > p.size[0] / 2 + 0.001 ||
      Math.abs(offset.z) + boxSize.z / 2 > p.size[2] / 2 + 0.001 ||
      Math.abs(offset.y - p.size[1] / 2) > 0.004
    )
      throw new Error("物料槽位超出托盘承载面");
    offset.y += boxSize.y / 2;
    slots.set(item.material, offset.toArray());
    material.initiallyActive = false;
  }
  const colPoints = l.columns.map((key) => location(key).position),
    dock = location(l.dock).position;
  for (const row of rows)
    row.forEach((id, i) => {
      if (Math.abs(dock[0] + slots.get(id)![0] - colPoints[i][0]) > 0.012)
        throw new Error("横推列和托盘槽位错位");
    });
  const bladeMesh = byName(push.blade_mesh);
  const platformNode = byName(lift.platform_node),
    movingNode = byName(push.moving_node);
  if (
    !device(l.pusher).node_binding.owned_mesh_indices.includes(bladeMesh) ||
    !containsNode(movingNode, bladeMesh) ||
    !containsNode(platformNode, byName(lift.belt_node)) ||
    !device(l.deck).node_binding.owned_mesh_indices.every((i) =>
      containsNode(platformNode, i),
    )
  )
    throw new Error("推板几何未绑定到推杆");
  const bounds = new Box3().setFromPoints(
    geometry
      .convexParts([bladeMesh], [0, 0, 0])
      .flat()
      .map((v) => new Vector3(...v)),
  );
  const blade: RuntimeBody = {
    id: l.pusher + "/blade",
    instanceId: l.pusher,
    role: "support",
    motionType: "kinematic",
    size: bounds.getSize(new Vector3()).toArray(),
    position: bounds.getCenter(new Vector3()).toArray(),
    rotation: [0, 0, 0, 1],
    friction: 0.12,
    restitution: 0,
  };
  const end = byName(l.end_stop.node);
  const endMeshes: number[] = [];
  const visit = (i: number) => {
    if (bundle.nodes[i].mesh != null) endMeshes.push(i);
    for (const child of bundle.nodes[i].children) visit(child);
  };
  visit(end);
  const endBounds = new Box3().setFromPoints(
    geometry
      .convexParts(endMeshes, [0, 0, 0])
      .flat()
      .map((pt) => new Vector3(...pt)),
  );
  if (Math.abs(endBounds.max.x - l.end_stop.face_x_m) > 0.03)
    throw new Error("止挡面偏离模型");
  const stop: RuntimeBody = {
    ...blade,
    id: l.roller + "/endstop",
    instanceId: l.roller,
    role: "support",
    motionType: "static",
    position: [
      l.end_stop.face_x_m - 0.015,
      rollerTop + 0.09,
      roller.position[2],
    ],
    size: [0.03, 0.18, roller.size[2]],
  };
  for (const b of [blade, stop]) {
    world.physics.bodies!.push(b);
    world.bodyMap.set(b.id, b);
  }
  for (const [b, root] of [
    [deck, platformNode],
    [blade, movingNode],
  ] as const) {
    const initial: BodyPose = {
      position: [...b.position],
      rotation: [...b.rotation],
      velocity: [0, 0, 0],
    };
    world.visualBodies.push({
      bodyId: b.id,
      instanceId: b.instanceId,
      meshes: [],
      rootNodeIndex: root,
      initial,
      future: false,
    });
  }
  let physics = world.physics;
  for (const run of l.continuous_runs) {
    if (
      ![...leaders.values()].some((line) =>
        line.some(
          (id, i) =>
            id === run[0] && run.every((member, k) => line[i + k] === member),
        ),
      ) ||
      run.includes(l.deck)
    )
      throw new Error("连续支承必须位于同一固定输送段");
    physics = mergeCoupledConveyors(
      physics,
      run.map((id) => id + "/surface"),
      "@belt/" + run[0],
      1e-5,
    );
  }
  const surfaceRest = deck.position[1];
  deck.position[1] += lift.receive_height_m - lift.rest_surface_height_m;
  const strokes = rows.map(
    (r) => bounds.min.z - (dock[2] + slots.get(r[0])![2] + boxSize.z / 2),
  );
  if (
    push.axis_world.join(",") !== "0,0,-1" ||
    strokes.some((d) => d <= 0 || d > push.limits_m[1]) ||
    location(l.exit).support_device !== l.pallet_line.at(-1)
  )
    throw new Error("横推行程或出口支承无效");
  return {
    physics,
    bodyMap: new Map(physics.bodies!.map((b) => [b.id, b])),
    rowLoading: {
      ...l,
      goal,
      liftModel: lift,
      pushModel: push,
      surfaceRest,
      blade,
      strokes,
      slots,
      boxHeight: boxSize.y,
      rows,
    },
    task,
    leaders,
    subjectIds: new Map([...ids, l.pallet].map((id, i) => [id, i + 1])),
    sourceDevice: l.carton_source,
    entryDevice: l.material_line[0],
    exitDevice: l.pallet_line.at(-1)!,
    outfeeds: [l.pallet_line.at(-1)!],
    goals: { material_ids: ids, pallet_ids: [l.pallet], deliveries: [] },
  };
}
export type RowLoading = ReturnType<typeof compileRowLoading>["rowLoading"];
