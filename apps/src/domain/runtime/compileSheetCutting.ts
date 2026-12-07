import { Box3, PropertyBinding, Vector3 } from "three";
import { z } from "zod";
import type {
  CompiledSceneRuntime,
  SceneDevice,
  Vec3,
} from "@/contracts/scene-execution";
import type { RuntimeBody } from "@/contracts/physics";
import type { SceneBundle } from "@/contracts/scene-package";
import type { SceneGeometryReader } from "./SceneGeometryReader";
import type { FloorRect } from "@/devices/agv/planRoute";

const id = z.string().min(1);
const layout = z.object({
  kind: z.literal("sheet_cutting"),
  feed: id,
  waste: id,
  table: id,
  terminal: id,
  laser: id,
  gantry: id,
  lift: id,
  robot: id,
  agv: id,
  bins: z
    .array(z.object({ id, category: id, point: id, pickup: id, group: id }))
    .length(3),
  threshold: z.number().int().positive(),
  queue_wait_s:z.number().finite().positive(),
  clearance_height_m: z.number().positive(),
  gauges: z.object({
    feed: id,
    waste: id,
    sort: id,
    cut: id,
    drop: id,
    agv_target: id,
  }),
});
const task = z
  .object({
    jobs: z.array(
      z.object({
        material: id,
        prototype: id,
        kind: z.enum(["part", "sheet"]),
        input: id,
        target: id,
        a: id.optional(),
        b: id.optional(),
        c: id.optional(),
      }),
    ),
    pallets: z.tuple([]),
  })
  .passthrough();
const goal = z.object({
  scene_id: id,
  expected: z.object({
    material_ids: z.array(id),
    material_count: z.number(),
    pallet_ids: z.tuple([]),
    pallet_count: z.literal(0),
  }),
  all: z.tuple([
    z.object({
      kind: z.literal("three_contours_per_sheet"),
      sheets: z.array(id),
      station: id,
    }),
    z.object({
      kind: z.literal("sorted_groups_delivered"),
      groups: z.record(id, z.array(id)),
      size: z.number(),
      receiver: id,
    }),
    z.object({ kind: z.literal("skeletons_removed"), receiver: id }),
  ]),
});
type World = Pick<
  CompiledSceneRuntime,
  "physics" | "bodyMap" | "visualBodies" | "robots"
>;
export function compileSheetCutting(
  bundle: SceneBundle,
  devices: Map<string, SceneDevice>,
  world: World,
  geometry: SceneGeometryReader,
  leaders: Map<string, string[]>,
  rawGoal: unknown,
) {
  const cfg = layout.parse(
      bundle.environment?.find((e) => e.kind === "sheet_cutting"),
    ),
    batch = task.parse(bundle.process.task),
    order = goal.parse(rawGoal);
  const device = (k: string) => {
    const d = devices.get(k);
    if (!d) throw new Error("设备未绑定 " + k);
    return d;
  };
  const position = (key: string) => {
    const p = device(key.split(".")[0]).locations[key];
    if (p?.frame !== "scene_world_m") throw new Error("工艺点未绑定 " + key);
    return p.position;
  };
  const body = (k: string) => world.bodyMap.get(k + "/body")!;
  const ids = batch.jobs.map((j) => j.material),
    subjects = new Map([...ids].sort().map((k, i) => [k, i + 1]));
  const sheets = batch.jobs
    .filter((j) => j.kind === "sheet")
    .map((j) => ({
      id: j.material,
      parts: [id.parse(j.a), id.parse(j.b), id.parse(j.c)],
    }));
  const groups = new Map(
    cfg.bins.map((bin) => [
      bin.group,
      sheets.map((sheet) =>
        sheet.parts.find((k) => device(k).prototype_ref === bin.category)!,
      ),
    ]),
  );
  if (
    order.scene_id !== bundle.id ||
    order.expected.material_count !== ids.length ||
    JSON.stringify(order.expected.material_ids) !== JSON.stringify(ids) ||
    new Set(sheets.flatMap((s) => [s.id, ...s.parts])).size !== ids.length ||
    sheets.flatMap((s) => s.parts).length + sheets.length !== ids.length ||
    JSON.stringify(order.all[0].sheets) !==
      JSON.stringify(sheets.map((s) => s.id)) ||
    order.all[0].station !== cfg.gauges.cut ||
    order.all[1].size !== cfg.threshold ||
    groups.size !== 3 ||
    groups.size !== Object.keys(order.all[1].groups).length ||
    cfg.bins.some(
      (b) =>
        groups.get(b.group)?.length !== cfg.threshold ||
        JSON.stringify(groups.get(b.group)) !==
          JSON.stringify(order.all[1].groups[b.group]),
    ) ||
    !world.robots.has(cfg.robot) ||
    order.all[1].receiver !== cfg.terminal + ".exit" ||
    order.all[2].receiver !== cfg.waste + ".exit"
  )
    throw new Error("板材订单、分箱身份及独立任务书不一致");
  const rawDevice = (k: string) =>
    bundle.devices.find((d) => d.instance_id === k)!;
  const node = (s: string) => {
    const found = bundle.nodes.filter(
      (n) => PropertyBinding.sanitizeNodeName(n.name) === s,
    );
    if (found.length !== 1) throw new Error("模型节点不唯一 " + s);
    return found[0].index;
  };
  const root = (k: string) => rawDevice(k).node_binding.node_indices[0];
  const meshBounds = (i: number) => {
    const meshes: number[] = [];
    const visit = (k: number) => {
      if (bundle.nodes[k].mesh != null) meshes.push(k);
      bundle.nodes[k].children.forEach(visit);
    };
    visit(i);
    const box = new Box3();
    for (const points of geometry.convexParts(meshes, [0, 0, 0], 1))
      for (const p of points) box.expandByPoint(new Vector3(...p));
    if (box.isEmpty()) throw new Error("缺少导航几何 " + i);
    return box;
  };
  const rect = (s: string): FloorRect => {
    const { min, max } = meshBounds(node(s));
    return [min.x, min.z, max.x, max.z];
  };
  const specific = (k: string) => device(k).contract.type_specific_contract;
  const moveSpec = (k: string) =>
    z.object({ simulation: z.object({ moving_node: id }) }).parse(specific(k))
      .simulation.moving_node;
  const gantry = z
    .object({ simulation: z.object({ moving_node: id, x_node: id, tcp: id }) })
    .parse(specific(cfg.gantry)).simulation;
  const laser = z
    .object({
      cutting: z.object({
        axes: z.tuple([id, id, id]),
        tip: id,
        trace_speed_mps: z.number().positive(),
        stand_off_m: z.number().nonnegative(),
        clearance_m: z.number().positive(),
      }),
    })
    .parse(specific(cfg.laser)).cutting;
  const navigation = z
    .object({
      navigation: z.object({
        regions: z.array(id).min(1),
        obstacles: z.array(id),
        deck_node: id,
        deck_height_m: z.number().positive(),
      }),
    })
    .parse(specific(cfg.agv)).navigation;
  const add = (b: RuntimeBody) => {
    if (world.bodyMap.has(b.id)) throw new Error("重复刚体 " + b.id);
    world.physics.bodies!.push(b);
    world.bodyMap.set(b.id, b);
  };
  function moving(
    k: string,
    name: string,
    index: number | undefined,
    p: Vec3,
    role: "tool" | "support" = "support",
  ) {
    const b: RuntimeBody = {
      id: k + "/" + name,
      instanceId: k,
      role,
      motionType: "kinematic",
      sensor: true,
      size: [0.025, 0.025, 0.025],
      position: p,
      rotation: [0, 0, 0, 1],
      friction: 0.6,
      restitution: 0,
    };
    add(b);
    if (index !== undefined)
      world.visualBodies.push({
        instanceId: k,
        bodyId: b.id,
        meshes: [],
        rootNodeIndex: index,
        future: false,
        initial: { position: p, rotation: b.rotation, velocity: [0, 0, 0] },
      });
    return b;
  }
  function link(k: string, nodeName: string) {
    const i = node(nodeName);
    return moving(k, "slide", i, geometry.nodePose(i).position);
  }
  const gantryRail = link(cfg.gantry, gantry.moving_node),
    gantryLift = link(cfg.lift, moveSpec(cfg.lift)),
    gantryExtension = moving(
      cfg.gantry,
      "extension",
      node(gantry.x_node),
      geometry.nodePose(node(gantry.x_node)).position,
    );
  const suction = moving(
    cfg.lift,
    "suction",
    undefined,
    geometry.nodePose(node(gantry.tcp)).position,
    "tool",
  );
  const cutAxes = laser.axes.map((k) => link(k, moveSpec(k))),
    tip = moving(
      cfg.laser,
      "tip",
      undefined,
      geometry.nodePose(node(laser.tip)).position,
      "tool",
    );
  const obstacles3D = navigation.obstacles.map((s) => meshBounds(node(s)));
  const nav = {
    regions: navigation.regions.map(rect),
    obstacles: obstacles3D.map(({ min, max }): FloorRect => [
      min.x,
      min.z,
      max.x,
      max.z,
    ]),
    grid: Number(device(cfg.agv).parameters.grid_m),
  };
  const agv = moving(
    cfg.agv,
    "base",
    root(cfg.agv),
    device(cfg.agv).geometry.world_position,
  );
  const deckOffset: Vec3 = [0, navigation.deck_height_m, 0],
    fork = moving(
      cfg.agv,
      "cargo",
      undefined,
      new Vector3(...agv.position).add(new Vector3(...deckOffset)).toArray(),
    );
  const clearance = Number(device(cfg.agv).parameters.clearance_m);
  const bounds = device(cfg.agv).geometry.bounds,
    radius =
      Math.hypot(
        Math.max(
          bounds.max[0] - agv.position[0],
          agv.position[0] - bounds.min[0],
        ),
        Math.max(
          bounds.max[2] - agv.position[2],
          agv.position[2] - bounds.min[2],
        ),
      ) + clearance;
  const bed = body(cfg.table);
  bed.role = "support";
  bed.motionType = "kinematic";
  bed.size = [
    device(cfg.table).geometry.bounds.size[0],
    0.026,
    device(cfg.table).geometry.bounds.size[2],
  ];
  const sort = position(cfg.gauges.sort);
  bed.position = [sort[0], sort[1] - 0.013, sort[2]];
  bed.rotation = [0, 0, 0, 1];
  world.physics.surfaces = world.physics.surfaces!.filter(
    (s) => s.bodyId !== bed.id,
  );
  world.visualBodies.push({
    instanceId: cfg.table,
    bodyId: bed.id,
    meshes: [],
    rootNodeIndex: root(cfg.table),
    future: false,
    initial: {
      position: bed.position,
      rotation: bed.rotation,
      velocity: [0, 0, 0],
    },
  });
  const binFixtures = new Map(
    cfg.bins.map((bin) => [
      bin.id,
      moving(bin.id, "storage", undefined, position(bin.point)),
    ]),
  );
  const out = position(cfg.gauges.drop);
  const carriers = new Map(
    cfg.bins.map((bin) => {
      const members = groups.get(bin.group)!;
      const size = body(members[0]).size;
      const b: RuntimeBody = {
        id: bin.group + "/carrier",
        instanceId: bin.group,
        role: "carrier",
        motionType: "dynamic",
        initiallyActive: false,
        position: [out[0], out[1] + 0.01, out[2]],
        size: [size[0], 0.02, size[2]],
        mass: 1,
        rotation: [0, 0, 0, 1],
        friction: 0.75,
        restitution: 0,
      };
      add(b);
      return [bin.group, b] as const;
    }),
  );
  // Each S17 part has a rectangular upper face. Recover its four corner vertices from
  // the source mesh so cutting stays registered after the shuttle moves.
  const outlines = new Map<string, Vec3[]>();
  for (const b of cfg.bins) {
    const proto = device(b.category),
      bounds = proto.geometry.bounds,
      origin = new Vector3(...bounds.min).lerp(new Vector3(...bounds.max), 0.5);
    const points = geometry
      .convexParts(proto.node_binding.owned_mesh_indices, [0, 0, 0])
      .flat()
      .filter((p) => Math.abs(p[1] - bounds.max[1]) < 0.0001);
    const corners: Vec3[] = [];
    for (const p of points) {
      const offset = new Vector3(...p).sub(origin);
      if (!corners.some((q) => offset.distanceTo(new Vector3(...q)) < 0.0001))
        corners.push(offset.toArray());
    }
    if (corners.length !== 4)
      throw new Error("切件上表面没有四个轮廓角点 " + b.category);
    corners.sort((a, b) => Math.atan2(a[2], a[0]) - Math.atan2(b[2], b[0]));
    outlines.set(b.category, [...corners, corners[0]]);
  }
  const offsets = new Map<string, Vec3>();
  for (const sheet of sheets) {
    const b = body(sheet.id);
    b.initiallyActive = false;
    for (const k of sheet.parts) {
      const p = body(k);
      p.sensor = true;
      p.initiallyActive = false;
      const off = new Vector3(...p.position)
        .sub(new Vector3(...b.position))
        .toArray();
      offsets.set(k, off);
      if (
        Math.abs(off[0]) + p.size[0] / 2 > b.size[0] / 2 + 0.002 ||
        Math.abs(off[2]) + p.size[2] / 2 > b.size[2] / 2 + 0.002
      )
        throw new Error("切件超出原板边界 " + k);
    }
  }
  world.bodyMap.get(world.robots.get(cfg.robot)!.toolBodyId)!.sensor = true;
  return {
    sheetCutting: {
      ...cfg,
      sheets,
      groups,
      order,
      offsets,
      outlines,
      obstacles3D,
      nav,
      radius,
      clearance,
      mobileBase: agv,
      fork,
      deckOffset,
      bed,
      binFixtures,
      carriers,
      gantryRail,
      gantryLift,
      gantryExtension,
      suction,
      laserMotion: laser,
      cutAxes,
      tip,
    },
    task: batch,
    subjectIds: subjects,
    sourceDevice: cfg.feed,
    entryDevice: cfg.feed,
    exitDevice: cfg.terminal,
    outfeeds: [cfg.waste, cfg.terminal],
    goals: { material_ids: ids, pallet_ids: [], deliveries: [] },
  };
}
export type SheetCutting = ReturnType<
  typeof compileSheetCutting
>["sheetCutting"];
