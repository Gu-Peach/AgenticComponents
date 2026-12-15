import { z } from "zod";
import { PropertyBinding } from "three";
import type {
  CompiledSceneRuntime,
  SceneDevice,
  Vec3,
} from "@/contracts/scene-execution";
import type { SceneBundle } from "@/contracts/scene-package";
import type { SceneGeometryReader } from "./SceneGeometryReader";

const id = z.string().min(1),
  pos = z.tuple([
    z.number().finite(),
    z.number().finite(),
    z.number().finite(),
  ]);
const rect = z.tuple([z.number(), z.number(), z.number(), z.number()]);
const side = z.object({
  robot: id,
  source: id,
  magazine: id,
  box_node: id,
  buffers: z.tuple([id, id]),
  bays: z.tuple([id, id]),
  board_nodes: z.array(id),
});
const layout = z.object({
  kind: z.literal("layered_packaging"),
  sides: z.tuple([side, side]),
  stack_nodes: z.array(id),
  stack_stop: id,
  stop_face_x: z.number(),
  wrap_pivot: pos,
  turn_pivot: pos,
  shuttle_travel_m: z.number().positive(),
  nav: z.object({
    regions: z.array(rect),
    obstacles: z.array(rect),
    grid: z.number().positive(),
  }),
});
const batch = z
  .object({
    pallets: z.array(
      z.object({
        id,
        items: z.array(
          z.object({
            material: id,
            category: z.enum(["box", "pad"]),
            target: id,
          }),
        ),
      }),
    ),
  })
  .passthrough();
const goal = z.object({
  expected: z.object({
    pallet_ids: z.array(id),
    material_ids: z.array(id),
    material_count: z.number(),
    pallet_count: z.number(),
  }),
  all: z.tuple([
    z.object({
      kind: z.literal("wrapped_pallets_delivered"),
      receiver: id,
      boxes_per_layer: z.literal(16),
      layers: z.literal(3),
      sheets_between_layers: z.literal(1),
      boxes_per_pick: z.literal(4),
      box_count: z.number(),
      sheet_count: z.number(),
      pallets: z.array(id),
    }),
  ]),
});
type World = Pick<
  CompiledSceneRuntime,
  "robots" | "physics" | "bodyMap" | "visualBodies"
>;
export function compileLayerPackaging(
  bundle: SceneBundle,
  devices: Map<string, SceneDevice>,
  world: World,
  geo: SceneGeometryReader,
  order: unknown,
) {
  const cfg = layout.parse(
      bundle.environment?.find((e) => e.kind === "layered_packaging"),
    ),
    task = batch.parse(bundle.process.task),
    target = goal.parse(order),
    rule = target.all[0];
  const ids = task.pallets.map((p) => p.id),
    items = task.pallets.flatMap((p) => p.items),
    materials = items.map((i) => i.material);
  const same = (a: string[], b: string[]) =>
    a.length === b.length && a.every((k, i) => k === b[i]);
  if (
    !same(ids, target.expected.pallet_ids) ||
    !same(ids, rule.pallets) ||
    !same(materials, target.expected.material_ids) ||
    new Set(materials).size !== materials.length ||
    materials.length !== target.expected.material_count ||
    ids.length !== target.expected.pallet_count ||
    rule.box_count !== ids.length * 48 ||
    rule.sheet_count !== ids.length * 2 ||
    cfg.stack_nodes.length !== ids.length ||
    !devices.get("End")?.locations[rule.receiver]
  )
    throw Error("包装批次与独立交付目标不一致");
  const subjectIds = new Map<string, number>(
    [...materials, ...ids].map((k) => [k, devices.get(k)!.subject_id!]),
  );
  const names = new Map(
    bundle.nodes.map((n) => [
      PropertyBinding.sanitizeNodeName(n.name),
      n.index,
    ]),
  );
  const index = (n: string) => {
    const i = names.get(n);
    if (i === undefined) throw Error("包装模型缺少节点 " + n);
    return i;
  };
  // Stock is nested in the CAD export. A single pallet/sheet owns only its geometry subtree.
  const ownMeshes = (root: number): number[] => {
    const n = bundle.nodes[root];
    return [
      ...(n.mesh != null ? [root] : []),
      ...n.children.flatMap((i) =>
        /_[0-9A-Za-z]{3}n(?:_|$)/.test(
          PropertyBinding.sanitizeNodeName(bundle.nodes[i].name),
        )
          ? []
          : ownMeshes(i),
      ),
    ];
  };
  const meshes = (n: string) => ownMeshes(index(n));
  const hiddenMeshes = [
    ...meshes("WoodenPallet_02Sn"),
    ...cfg.sides.flatMap((s) => meshes(s.box_node)),
  ];
  const bindStock = (id: string, node: string) => {
    const v = world.visualBodies.find((b) => b.instanceId === id)!,
      body = world.bodyMap.get(v.bodyId)!,
      base = geo.nodePose(index(node)).position;
    v.meshes = meshes(node);
    if (!v.meshes.length) throw Error("空库存几何 " + node);
    v.initial.position = [base[0], base[1] + body.size[1] / 2, base[2]];
    body.position = [...v.initial.position];
    v.future = false;
    return [...body.position] as Vec3;
  };
  const boardCount = [0, 0];
  const plans = task.pallets.map((p, i) => {
    const lane = i % 2,
      side = cfg.sides[lane],
      bay = side.bays[Math.floor(i / 2) % 2];
    const initial = bindStock(p.id, cfg.stack_nodes[i]),
      groups: {
        ids: string[];
        kind: "box" | "pad";
        source: string;
        offsets: Vec3[];
      }[] = [];
    let k = 0;
    for (let layer = 0; layer < 3; layer++) {
      for (let q = 0; q < 4; q++) {
        const block = p.items.slice(k, k + 4);
        k += 4;
        if (
          block.length !== 4 ||
          block.some(
            (b) =>
              b.category !== "box" ||
              devices.get(b.material)?.initial_supply !== side.source,
          )
        )
          throw Error("箱组或进料口不匹配");
        groups.push({
          ids: block.map((b) => b.material),
          kind: "box",
          source: side.buffers[q % 2] + ".pick",
          offsets: block.map((b) => offset(b.target, b.material)),
        });
      }
      if (layer < 2) {
        const b = p.items[k++];
        if (
          b?.category !== "pad" ||
          devices.get(b.material)?.initial_supply !== side.magazine
        )
          throw Error("缺少层间垫板");
        bindStock(b.material, side.board_nodes[boardCount[lane]++]);
        groups.push({
          ids: [b.material],
          kind: "pad",
          source: side.magazine + ".top",
          offsets: [offset(b.target, b.material)],
        });
      }
    }
    if (k !== p.items.length) throw Error("超出托盘容量");
    function offset(key: string, id: string): Vec3 {
      const v = devices.get(p.id)!.locations[key];
      if (!v || v.frame !== "carrier_local_m")
        throw Error("缺少托盘装载位 " + key);
      const [x, y, z] = v.position;
      return [
        x,
        z +
          world.bodyMap.get(id + "/body")!.size[1] / 2 -
          world.bodyMap.get(p.id + "/body")!.size[1] / 2,
        -y,
      ];
    }
    return { id: p.id, initial, lane, bay, groups };
  });
  const moving = (id: string, node: string, part: boolean, origin: Vec3) => {
    const i = index(node);
    world.visualBodies.push({
      bodyId: id + "/body",
      instanceId: id,
      meshes: part ? meshes(node) : [],
      ...(!part ? { rootNodeIndex: i } : {}),
      initial: {
        position: origin,
        rotation: [0, 0, 0, 1],
        velocity: [0, 0, 0],
      },
      future: false,
    });
  };
  const forkOrigin = geo.nodePose(index("Forklift_Resource_#2_03Tn")).position;
  moving("Fork", "Forklift_Resource_#2_03Tn", false, forkOrigin);
  const carriageNode = z
    .object({ simulation: z.object({ moving_node: id }) })
    .parse(devices.get("Dispenser")!.contract.type_specific_contract)
    .simulation.moving_node;
  const carriageOrigin = geo.nodePose(index(carriageNode)).position;
  moving("Dispenser", carriageNode, false, carriageOrigin);
  const tineOrigin = geo.nodePose(index("Fork_03Xn")).position;
  moving("ForkTines", "Fork_03Xn", false, tineOrigin);
  const filmMeshes = meshes("ShrinkWrap_01hn");
  const filmPoints = geo.convexParts(filmMeshes, [0, 0, 0], 1).flat();
  const bounds = [0, 1, 2].map((i) => {
    const v = filmPoints.map((p) => p[i]);
    return [Math.min(...v), Math.max(...v)];
  });
  const filmCenter = bounds.map(([a, b]) => (a + b) / 2) as Vec3;
  const filmHeight =
    3 * world.bodyMap.get(items[0].material + "/body")!.size[1] +
    2 * world.bodyMap.get(plans[0].groups[4].ids[0] + "/body")!.size[1];
  plans.forEach((p, i) =>
    world.visualBodies.push({
      instanceId: p.id + "Film",
      bodyId: p.id + "Film/body",
      meshes: filmMeshes,
      initial: {
        position: filmCenter,
        rotation: [0, 0, 0, 1],
        velocity: [0, 0, 0],
      },
      future: i !== 0,
      meshScale: [1, filmHeight / (bounds[1][1] - bounds[1][0]), 1],
    }),
  );
  moving("Wrap", "Rotation_01kn", false, cfg.wrap_pivot);
  moving("Turn", "Table_02vn", false, cfg.turn_pivot);
  const railOrigin = devices.get("Rail")!.locations["Rail.receive"].position;
  moving("Rail", "Shuttle_02qn", false, railOrigin);
  const stop = devices.get("Gate")!.locations[cfg.stack_stop].position,
    front = cfg.stop_face_x;
  if (
    Math.abs(
      stop[0] + world.bodyMap.get(ids[0] + "/body")!.size[0] / 2 - front,
    ) > 0.015
  )
    throw Error("托盘限位面与停靠位不一致");
  world.physics.bodies!.push({
    id: "Stop/face",
    instanceId: "Dispenser",
    role: "support",
    motionType: "static",
    position: [front + 0.025, stop[1] + 0.35, stop[2]],
    rotation: [0, 0, 0, 1],
    size: [0.05, 0.7, 1.1],
    friction: 0.6,
    restitution: 0,
  });
  return {
    task,
    subjectIds,
    sourceDevice: "Supply",
    entryDevice: "Main",
    exitDevice: "End",
    outfeeds: ["End"],
    hiddenMeshes,
    goals: { material_ids: materials, pallet_ids: ids, deliveries: [] },
    layerPackaging: {
      ...cfg,
      rule,
      plans,
      forkOrigin,
      tineOrigin,
      carriageOrigin,
      filmHeight,
      railOrigin,
    },
  };
}
export type LayerPackaging = ReturnType<
  typeof compileLayerPackaging
>["layerPackaging"] & {
  /** 外部计划已逐组指定缓存时按组供料。未指定时保留发布工艺的交替供料。 */
  bufferOrder?: "alternating" | "by_group";
};
