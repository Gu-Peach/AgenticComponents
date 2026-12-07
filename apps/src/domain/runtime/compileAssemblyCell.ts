import { z } from "zod";
import type {
  CompiledSceneRuntime,
  SceneDevice,
  Vec3,
} from "@/contracts/scene-execution";
import type { SceneBundle } from "@/contracts/scene-package";
import type { RuntimeBody } from "@/contracts/physics";

const name = z.string().min(1);
const layer = z.object({ material: name, location: name });
const layout = z.object({
  kind: z.literal("collaborative_assembly"),
  human: name,
  robot: name,
  assembly_root: name,
  tool: name,
  infeed: name,
  outfeed: name,
  pickup: name,
  deposit: name,
  exit: name,
  rack: name,
  coupling: name,
  tool_port: name,
  process_port: name,
  duration_s: z.number().positive(),
  stock: z.record(name, name),
  layers: z.array(layer).min(2),
});
const acceptance = z.object({
  scene_id: name,
  expected: z.object({
    material_ids: z.array(name),
    material_count: z.number(),
    pallet_count: z.literal(0),
  }),
  all: z.tuple([
    z.object({
      kind: z.literal("ordered_assembly"),
      layers: z.array(
        z.object({ material: name, target: name, handler: name }),
      ),
    }),
    z.object({
      kind: z.literal("tool_cycle"),
      tool: name,
      rack: name,
      material: name,
      interface: name,
      robot: name,
    }),
    z.object({
      kind: z.literal("assembly_delivered"),
      material: name,
      target: name,
      count: z.literal(1),
    }),
    z.object({
      kind: z.literal("concurrent_infeed"),
      human: name,
      conveyor: name,
    }),
  ]),
});
type World = Pick<
  CompiledSceneRuntime,
  "physics" | "bodyMap" | "visualBodies" | "robots"
>;
export type AssemblyCell = z.infer<typeof layout> & {
  goal: z.infer<typeof acceptance>;
  handBody: string;
  humanBody: string;
  humanArm: { shoulder: number; elbow: number; wrist: number; palmHome: Vec3 };
  supports: Map<string, string>;
};

export function compileAssemblyCell(
  bundle: SceneBundle,
  devices: Map<string, SceneDevice>,
  world: World,
  rawGoal: unknown,
  leaders: Map<string, string[]>,
) {
  const cfg = layout.parse(
      bundle.environment?.find((e) => e.kind === "collaborative_assembly"),
    ),
    goal = acceptance.parse(rawGoal);
  const jobs = z
    .array(z.object({ material: name, input: name, target: name }))
    .parse(bundle.process.task.jobs);
  const ids = jobs.map((j) => j.material),
    design = world.physics.assemblies?.find(
      (a) => a.root === cfg.assembly_root + "/body",
    );
  if (
    goal.scene_id !== bundle.id ||
    goal.expected.material_count !== ids.length ||
    JSON.stringify(ids) !== JSON.stringify(goal.expected.material_ids) ||
    !design ||
    design.trigger !== "on_confirmation" ||
    new Set(cfg.layers.map((l) => l.material)).size !== ids.length ||
    cfg.layers.length !== ids.length ||
    cfg.layers.some((l) => !ids.includes(l.material)) ||
    design.members.length + 1 !== ids.length ||
    design.members.some((m) => !ids.some((id) => id + "/body" === m.body))
  )
    throw new Error("Assembly manifest does not match workpieces");
  const loc = (key: string) => {
    const point = devices.get(key.split(".")[0])?.locations[key];
    if (point?.frame !== "scene_world_m")
      throw new Error("Unknown assembly world location: " + key);
    return point.position;
  };
  function add(b: RuntimeBody) {
    if (world.bodyMap.has(b.id)) throw new Error("Duplicate body " + b.id);
    world.bodyMap.set(b.id, b);
    world.physics.bodies!.push(b);
  }
  const supports = new Map<string, string>();
  function pad(
    key: string,
    pt: Vec3,
    width: number,
    depth: number,
    conveyor = false,
  ) {
    const id = key + "/support";
    add({
      id,
      instanceId: key.split(".")[0],
      role: conveyor ? "conveying_support" : "support",
      motionType: "static",
      position: [pt[0], pt[1] - 0.01, pt[2]],
      rotation: [0, 0, 0, 1],
      size: [width, 0.02, depth],
      friction: 0.8,
      restitution: 0,
    });
    supports.set(key, id);
    return id;
  }
  for (const material of [...ids, cfg.tool]) {
    const b = world.bodyMap.get(material + "/body")!;
    if (!b || b.role !== "material")
      throw new Error("Missing material " + material);
    const key = material === cfg.tool ? cfg.rack : cfg.stock[material];
    const inlet = material === cfg.assembly_root;
    const support = pad(
      key,
      loc(key),
      inlet ? 0.46 : b.size[0],
      inlet ? 0.5 : Math.max(0.025, b.size[2]),
      inlet,
    );
    if (inlet)
      world.physics.surfaces!.push({
        id: support,
        bodyId: support,
        direction: (
          devices.get(cfg.infeed)!.contract.type_specific_contract as {
            surface: { flow_axis: Vec3 };
          }
        ).surface.flow_axis,
        normal: [0, 1, 0],
      });
    else
      (world.physics.carrierBindings ??= []).push({
        carrier: support,
        material: b.id,
      });
  }
  const benchKey = cfg.layers[0].location,
    bench = devices.get(benchKey.split(".")[0])!.geometry.bounds;
  const deck = pad(
    benchKey,
    [
      (bench.min[0] + bench.max[0]) / 2,
      bench.max[1],
      (bench.min[2] + bench.max[2]) / 2,
    ],
    bench.size[0],
    bench.size[2],
  );
  cfg.layers.forEach((l, i) => {
    loc(l.location);
    supports.set(l.location, i ? cfg.layers[i - 1].material + "/body" : deck);
  });
  for (const [key, belt] of [
    [cfg.pickup, cfg.infeed],
    [cfg.deposit, cfg.outfeed],
    [cfg.exit, cfg.outfeed],
  ]) {
    const position = loc(key);
    const support = devices.get(belt)!.locations[key].support_device ?? belt;
    const bounds = devices.get(support)?.geometry.bounds;
    if (
      !leaders.get(belt)?.includes(support) ||
      !bounds ||
      [0, 2].some(
        (axis) =>
          position[axis] < bounds.min[axis] - 1e-5 ||
          position[axis] > bounds.max[axis] + 1e-5,
      )
    )
      throw new Error(
        "Transport target is outside its declared support: " + key,
      );
    supports.set(key, support + "/surface");
  }
  const human = devices.get(cfg.human)!,
    humanBody = cfg.human + "/body",
    handBody = cfg.human + "/hand";
  // The approach face of the virtual gripper terminates at the TCP. A box
  // centred on the TCP would push a part before the specified point is reached.
  const robot = world.robots.get(cfg.robot)!;
  const toolBody = world.bodyMap.get(robot.toolBodyId)!;
  const axis = robot.model.tooling.approach_axis_local!;
  const depth = toolBody.size.reduce(
    (v, s, i) => v + (s * Math.abs(axis[i])) / 2,
    0,
  );
  const corners: Vec3[] = [];
  for (const x of [-1, 1])
    for (const y of [-1, 1])
      for (const z of [-1, 1])
        corners.push(
          [x, y, z].map(
            (sign, i) => (sign * toolBody.size[i]) / 2 - axis[i] * depth,
          ) as Vec3,
        );
  toolBody.convexParts = [corners];
  const rig = z
    .object({
      hand_node: name,
      shoulder_node: name,
      elbow_node: name,
      palm_home: z.tuple([z.number(), z.number(), z.number()]),
    })
    .parse(
      (human.contract.type_specific_contract as { simulation: unknown })
        .simulation,
    );
  function node(n: string) {
    const matches = bundle.nodes.filter(
      (v) => v.name === n || v.name.replace(/\s/g, "_") === n,
    );
    if (matches.length !== 1) throw new Error("Unresolved human joint " + n);
    return matches[0].index;
  }
  for (const [id, position] of [
    [humanBody, human.geometry.world_position],
    [handBody, rig.palm_home],
  ] as const)
    add({
      id,
      instanceId: cfg.human,
      position,
      rotation: [0, 0, 0, 1],
      motionType: "kinematic",
      role: "tool",
      sensor: true,
      size: [0.02, 0.02, 0.02],
      friction: 0,
      restitution: 0,
    });
  const raw = bundle.devices.find((d) => d.instance_id === cfg.human)!;
  world.visualBodies.push({
    instanceId: cfg.human,
    bodyId: humanBody,
    meshes: human.node_binding.owned_mesh_indices,
    rootNodeIndex: raw.node_binding.node_indices[0],
    initial: {
      position: human.geometry.world_position,
      rotation: [0, 0, 0, 1],
      velocity: [0, 0, 0],
    },
    future: false,
  });
  const assemblyCell: AssemblyCell = {
    ...cfg,
    goal,
    humanBody,
    handBody,
    supports,
    humanArm: {
      shoulder: node(rig.shoulder_node),
      elbow: node(rig.elbow_node),
      wrist: node(rig.hand_node),
      palmHome: rig.palm_home,
    },
  };
  return {
    assemblyCell,
    task: { ...bundle.process.task, pallets: [] },
    subjectIds: new Map([...ids].sort().map((v, i) => [v, i + 1])),
    sourceDevice: cfg.stock[cfg.assembly_root].split(".")[0],
    entryDevice: cfg.infeed,
    exitDevice: cfg.outfeed,
    outfeeds: [cfg.outfeed],
    goals: { material_ids: ids, pallet_ids: [], deliveries: [] },
  };
}
