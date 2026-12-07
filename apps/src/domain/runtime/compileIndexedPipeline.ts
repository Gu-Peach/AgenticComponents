import { Box3, Quaternion, Vector3 } from "three";
import { z } from "zod";
import type {
  CompiledSceneRuntime,
  SceneDevice,
  Vec3,
} from "@/contracts/scene-execution";
import type { RuntimeBody } from "@/contracts/physics";
import type { SceneBundle } from "@/contracts/scene-package";
import type { SceneGeometryReader } from "./SceneGeometryReader";

const name = z.string().min(1),
  vec = z.tuple([
    z.number().finite(),
    z.number().finite(),
    z.number().finite(),
  ]);
const quat = z
  .tuple([z.number(), z.number(), z.number(), z.number()])
  .refine((v) => Math.abs(Math.hypot(...v) - 1) < 1e-5);
const stationOp = z.object({
  robot: name,
  station: name,
  part: z.number().int().nonnegative(),
  tool: name,
  point: name,
});
const installation = z.object({
  actor: name,
  station: name,
  part: z.number().int().nonnegative(),
  pickup: name,
});
const feed = z.object({
  source: name,
  pickup: name,
  part: z.number().int().nonnegative(),
});
const layout = z.object({
  kind: z.literal("indexed_assembly_pipeline"),
  human: name,
  table: name,
  stations: z.array(name).min(2),
  installation: z.array(installation).default([]),
  feeds: z.array(feed).default([]),
  groups: z.array(z.object({ root: name, parts: z.array(name).min(2) })).min(1),
  operations: z.array(stationOp).min(1),
  unloader: name,
  placement: name,
  exit: name,
});
const goalSchema = z.object({
  scene_id: name,
  expected: z.object({
    material_count: z.number(),
    material_ids: z.array(name),
    pallet_count: z.literal(0),
  }),
  all: z.tuple([
    z.object({
      kind: z.literal("complete_assemblies"),
      sets: z.array(z.array(name)),
      operations: z.array(stationOp),
      installation: z.array(installation).default([]),
      feeds: z.array(feed).default([]),
      receiver: name,
      handler: name,
      assembly_station: name,
      unload_station: name,
      operator: name,
    }),
    z.object({
      kind: z.literal("overlapping_stations"),
      participants: z.array(name),
    }),
    z.object({ kind: z.literal("fixtures_empty_and_drives_stopped") }),
  ]),
});
const fit = z.object({
  shape: z.enum(["box", "cylinder"]).default("box"),
  flat_rotation: quat,
  flat_size_m: vec.refine((v) => v.every((n) => n > 0)),
});
export type IndexedPipeline = z.infer<typeof layout> & {
  goal: z.infer<typeof goalSchema>;
  fits: Map<string, z.infer<typeof fit>>;
  inputs: Map<string, string>;
  pivot: Vec3;
  axis: Vec3;
  offsets: Vec3[];
  angles: number[];
  rotor: string;
  stock: string;
  humans: Map<
    string,
    {
      humanBody: string;
      handBody: string;
      humanArm: {
        shoulder: number;
        elbow: number;
        wrist: number;
        palmHome: Vec3;
      };
    }
  >;
  humanBody: string;
  handBody: string;
  humanArm: { shoulder: number; elbow: number; wrist: number; palmHome: Vec3 };
};
type World = Pick<
  CompiledSceneRuntime,
  "physics" | "bodyMap" | "visualBodies" | "robots"
>;
function corners(size: Vec3, turn: Quaternion, offset = new Vector3()): Vec3[] {
  const vertices: Vec3[] = [];
  for (const x of [-1, 1])
    for (const y of [-1, 1])
      for (const z of [-1, 1])
        vertices.push(
          new Vector3((x * size[0]) / 2, (y * size[1]) / 2, (z * size[2]) / 2)
            .applyQuaternion(turn)
            .add(offset)
            .toArray(),
        );
  return vertices;
}

export function compileIndexedPipeline(
  bundle: SceneBundle,
  devices: Map<string, SceneDevice>,
  world: World,
  geometry: SceneGeometryReader,
  rawGoal: unknown,
) {
  const l = layout.parse(
      bundle.environment?.find((e) => e.kind === "indexed_assembly_pipeline"),
    ),
    goal = goalSchema.parse(rawGoal);
  const jobs = z
    .array(z.object({ material: name, input: name, target: name }))
    .parse(bundle.process.task.jobs);
  const ids = jobs.map((j) => j.material),
    parts = l.groups.flatMap((g) => g.parts);
  if (
    goal.scene_id !== bundle.id ||
    goal.expected.material_count !== ids.length ||
    new Set(parts).size !== parts.length ||
    JSON.stringify(ids) !== JSON.stringify(goal.expected.material_ids) ||
    ids.length !== parts.length ||
    parts.some((p) => !ids.includes(p)) ||
    new Set(goal.all[0].sets.flat()).size !== ids.length ||
    goal.all[0].sets.flat().length !== ids.length ||
    goal.all[0].sets.length !== l.groups.length ||
    new Set(l.operations.map((o) => [o.robot, o.station, o.part].join("/")))
      .size !== l.operations.length ||
    new Set(l.stations).size !== l.stations.length ||
    l.groups.some((g) => g.parts[0] !== g.root)
  )
    throw new Error("装配组与有限任务身份不符");
  const device = (id: string) => {
    const d = devices.get(id);
    if (!d) throw new Error("未绑定设备 " + id);
    return d;
  };
  const location = (key: string) => {
    const p = device(key.split(".")[0]).locations[key];
    if (p?.frame !== "scene_world_m")
      throw new Error("缺少世界系工艺点 " + key);
    return p.position;
  };
  const table = device(l.table);
  const sim = z
    .object({
      rotor_node: name,
      pivot_world_m: vec,
      axis_world: vec,
      fixture_size_m: vec,
    })
    .parse(
      (table.contract.type_specific_contract as { simulation: unknown })
        .simulation,
    );
  const policy = z
    .object({
      home_deg: z.literal(0),
      stations_deg: z.array(z.number().finite()),
    })
    .parse(
      (table.contract.type_specific_contract as { indexing_policy: unknown })
        .indexing_policy,
    );
  if (
    policy.stations_deg.length !== l.stations.length ||
    policy.stations_deg.some(
      (a, i) => Math.abs(a - (i * 360) / l.stations.length) > 1e-6,
    ) ||
    sim.axis_world[1] !== 1 ||
    sim.axis_world[0] !== 0 ||
    sim.axis_world[2] !== 0 ||
    !sim.fixture_size_m.every((v) => v > 0)
  )
    throw new Error("需要水平等间距分度工装");
  const index = (key: string) => {
    const ns = bundle.nodes.filter(
      (n) => n.name === key || n.name.replace(/\s/g, "_") === key,
    );
    if (ns.length !== 1) throw new Error("工位节点无法唯一定位：" + key);
    return ns[0].index;
  };
  const add = (body: RuntimeBody) => {
    if (world.bodyMap.has(body.id)) throw new Error("重复刚体：" + body.id);
    world.physics.bodies!.push(body);
    world.bodyMap.set(body.id, body);
  };
  const common = {
    rotation: [0, 0, 0, 1] as [number, number, number, number],
    friction: 0.8,
    restitution: 0,
  };
  const rotor = l.table + "/rotor",
    pivot = sim.pivot_world_m,
    axis = sim.axis_world;
  const offsets = l.stations.map((s) =>
    new Vector3(...location(s)).sub(new Vector3(...pivot)).toArray(),
  );
  const yaw = (a: number) =>
    new Quaternion().setFromAxisAngle(
      new Vector3(...axis),
      (a * Math.PI) / 180,
    );
  const rotorNode = index(sim.rotor_node);
  const descendants = new Set<number>();
  function visit(i: number) {
    descendants.add(i);
    bundle.nodes[i].children.forEach(visit);
  }
  visit(rotorNode);
  const mounts = l.stations.map((s) => {
    const marker = index(name.parse(table.locations[s].source_marker));
    if (!descendants.has(marker)) throw new Error("工装标记必须属于转子：" + s);
    const vertices = geometry
      .convexParts([marker], [0, 0, 0])
      .flat()
      .map((p) => new Vector3(...p));
    if (!vertices.length) throw new Error("工位标记无几何：" + s);
    return new Box3()
      .setFromPoints(vertices)
      .getCenter(new Vector3())
      .sub(new Vector3(...pivot));
  });
  for (let i = 0; i < l.stations.length; i++) {
    const candidate = new Vector3(...offsets[i])
      .sub(mounts[i])
      .applyQuaternion(yaw(-policy.stations_deg[i]));
    if (
      !l.stations[i].startsWith(l.table + ".") ||
      mounts[0]
        .clone()
        .applyQuaternion(yaw(policy.stations_deg[i]))
        .distanceTo(mounts[i]) > 0.09
    )
      throw new Error("工装候选点未按分度方向分布：" + l.stations[i]);
    if (
      Math.abs(candidate.x) > sim.fixture_size_m[0] / 2 ||
      Math.abs(candidate.z) > sim.fixture_size_m[2] / 2 ||
      Math.abs(candidate.y) > 0.005
    )
      throw new Error("候选工艺点超出本工装支承面：" + l.stations[i]);
  }
  const pads = mounts.map((v, i) =>
    corners(
      sim.fixture_size_m,
      yaw(policy.stations_deg[i]),
      v.clone().add(new Vector3(0, -sim.fixture_size_m[1] / 2, 0)),
    ),
  );
  add({
    ...common,
    id: rotor,
    instanceId: l.table,
    role: "support",
    motionType: "kinematic",
    position: pivot,
    size: table.geometry.bounds.size,
    convexParts: pads,
  });
  const bindRoot = (
    bodyId: string,
    d: SceneDevice,
    root: number,
    position: Vec3,
  ) => {
    world.visualBodies.push({
      bodyId,
      instanceId: d.instance_id,
      meshes: d.node_binding.owned_mesh_indices,
      rootNodeIndex: root,
      future: false,
      initial: { position, rotation: [0, 0, 0, 1], velocity: [0, 0, 0] },
    });
  };
  bindRoot(rotor, table, rotorNode, pivot);
  const humanIds = new Set([
    l.human,
    ...l.installation
      .map((i) => i.actor)
      .filter((id) => device(id).contract.device_type === "human_operator"),
  ]);
  const humans: IndexedPipeline["humans"] = new Map();
  for (const humanId of humanIds) {
    const human = device(humanId),
      humanBody = humanId + "/body",
      handBody = humanId + "/hand";
    const rig = z
      .object({
        shoulder_node: name,
        elbow_node: name,
        hand_node: name,
        palm_home: vec,
      })
      .parse(
        (human.contract.type_specific_contract as { simulation: unknown })
          .simulation,
      );
    for (const [id, position] of [
      [humanBody, human.geometry.world_position],
      [handBody, rig.palm_home],
    ] as const)
      add({
        ...common,
        id,
        instanceId: humanId,
        position,
        role: "tool",
        motionType: "kinematic",
        size: [0.025, 0.025, 0.025],
        sensor: true,
      });
    bindRoot(
      humanBody,
      human,
      bundle.devices.find((d) => d.instance_id === humanId)!.node_binding
        .node_indices[0],
      human.geometry.world_position,
    );
    humans.set(humanId, {
      humanBody,
      handBody,
      humanArm: {
        shoulder: index(rig.shoulder_node),
        elbow: index(rig.elbow_node),
        wrist: index(rig.hand_node),
        palmHome: rig.palm_home,
      },
    });
  }
  const stock = "@door-stock/fixture";
  add({
    ...common,
    id: stock,
    instanceId: "stock",
    position: [0, 0, 0],
    size: [0.01, 0.01, 0.01],
    role: "support",
    motionType: "static",
    sensor: true,
  });
  const fits = new Map<string, z.infer<typeof fit>>();
  for (const j of jobs) {
    const d = device(j.material),
      b = world.bodyMap.get(j.material + "/body")!,
      f = fit.parse(
        (d.contract.type_specific_contract as { fixture_fit: unknown })
          .fixture_fit,
      );
    if (
      !b ||
      b.role !== "material" ||
      new Vector3(...b.position).distanceTo(new Vector3(...location(j.input))) >
        0.002
    )
      throw new Error("库存零件与实测料位不符：" + j.material);
    const orientation = new Quaternion(...f.flat_rotation).invert();
    if (f.shape === "cylinder") {
      // A circumscribed box would catch the rim on adjacent indexing fixtures.
      const ring: Vec3[] = [];
      for (let i = 0; i < 32; i++) {
        const angle = (i * 2 * Math.PI) / 32;
        for (const side of [-1, 1])
          ring.push(
            new Vector3(
              (Math.cos(angle) * f.flat_size_m[0]) / 2,
              (side * f.flat_size_m[1]) / 2,
              (Math.sin(angle) * f.flat_size_m[2]) / 2,
            )
              .applyQuaternion(orientation)
              .toArray(),
          );
      }
      b.convexParts = [ring];
    } else b.convexParts = [corners(f.flat_size_m, orientation)];
    b.initiallyActive = false;
    fits.set(j.material, f);
  }
  for (const g of l.groups) {
    const design = world.physics.assemblies?.find(
      (a) => a.root === g.root + "/body",
    );
    if (
      !design ||
      design.trigger !== "on_confirmation" ||
      design.members.length !== g.parts.length - 1 ||
      !g.parts
        .slice(1)
        .every((id) => design.members.some((m) => m.body === id + "/body"))
    )
      throw new Error("装配明细与工件组不符 " + g.root);
  }
  if (l.feeds.length || l.installation.length) {
    if (
      l.feeds.length !== l.installation.length ||
      new Set(l.feeds.map((f) => f.pickup.split(".")[0])).size !==
        l.feeds.length ||
      new Set(l.feeds.map((f) => f.source)).size !== l.feeds.length ||
      l.groups.some((g) => g.parts.length !== l.installation.length)
    )
      throw new Error("来料工区与装配清单不符");
    for (const [i, op] of l.installation.entries()) {
      const lane = l.feeds.find((f) => f.part === i);
      if (
        !lane ||
        op.part !== i ||
        op.pickup !== lane.pickup ||
        !l.stations.slice(0, -1).includes(op.station) ||
        !(humans.has(op.actor) || world.robots.has(op.actor)) ||
        device(lane.pickup.split(".")[0]).contract.device_type !== "conveyor" ||
        device(lane.source.split(".")[0]).contract.device_type !==
          "material_source_station" ||
        l.groups.some(
          (g) =>
            jobs.find((j) => j.material === g.parts[i])?.input !== lane.source,
        )
      )
        throw new Error("缺少相应的供料线、执行者或装配工区");
      location(lane.pickup);
    }
  }
  for (const op of l.operations)
    if (
      !world.robots.has(op.robot) ||
      !l.stations.slice(1, -1).includes(op.station) ||
      l.groups.some((g) => !g.parts[op.part])
    )
      throw new Error("无效加工位绑定");
  if (!world.robots.has(l.unloader)) throw new Error("卸料臂未绑定");
  for (const robot of world.robots.values())
    world.bodyMap.get(robot.toolBodyId)!.sensor = true;
  location(l.placement);
  location(l.exit);
  const indexedPipeline: IndexedPipeline = {
    ...l,
    goal,
    fits,
    inputs: new Map(jobs.map((j) => [j.material, j.input])),
    pivot,
    axis,
    offsets,
    angles: policy.stations_deg,
    rotor,
    stock,
    humans,
    ...humans.get(l.human)!,
  };
  return {
    indexedPipeline,
    task: { ...bundle.process.task, pallets: [] },
    subjectIds: new Map([...ids].sort().map((id, i) => [id, i + 1])),
    sourceDevice: l.feeds[0]?.source.split(".")[0] ?? l.human,
    entryDevice: l.placement.split(".")[0],
    exitDevice: l.exit.split(".")[0],
    outfeeds: [l.exit.split(".")[0]],
    goals: { material_ids: ids, pallet_ids: [], deliveries: [] },
  };
}
