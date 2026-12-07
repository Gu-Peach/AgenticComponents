import { Quaternion, Vector3 } from "three";
import type { ActionRequest } from "@/contracts/scheduler";
import type { CompiledSceneRuntime } from "@/contracts/scene-execution";
import type { RuntimeBody, Vec3 } from "@/contracts/physics";
import type { ObservationWrite } from "@/contracts/conditions";
import { getDeviceModule } from "@/devices/registry";
import {
  worldGraspFrame,
  sceneGraspFrames,
} from "@/domain/runtime/materialGraspFrames";
import { createJoltBackend } from "@/runtime/physics/jolt/JoltPhysicsBackend";
import {
  WarehouseActionAdapter,
  type WarehouseJob,
} from "@/runtime/adapters/scene/WarehouseActionAdapter";
import type { DeviceActionPort } from "@/runtime/adapters/scene/DeviceActionPort";
import { ObservationRegistry } from "@/runtime/signals";
import { requestFields } from "./indexedFixtureBindings";
import { createObservedCellProgram } from "./createObservedCellProgram";
import type { FloorPoint } from "@/devices/agv/planRoute";
import type { TransportRoute } from "@/devices/agv/behavior";

type Waypoint = { point: Vec3; arrive?: () => void };
type Receipt = {
  request: string;
  started: number;
  tick: number;
  device: string;
  behavior: string;
  material?: string;
  target?: string;
  source?: string;
  members?: string[];
  position?: Vec3;
};
const vec = (v: Vec3) => new Vector3(...v);
const planar = (v: Vec3): FloorPoint => [v[0], v[2]];
function near(a: Vec3, b: Vec3, tol = 0.012) {
  return vec(a).distanceTo(vec(b)) <= tol;
}
function above(a: Vec3, y: number): Vec3 {
  return [a[0], y, a[2]];
}
/** Advance a mechanism from feedback at each fixed step. Segment receipts require
 * a measured waypoint, and stop freezes the current pose without firing callbacks. */
function pathJob(
  read: () => Vec3,
  move: (p: Vec3, dt: number) => void,
  stopped: () => boolean,
  points: Waypoint[],
  speed: number,
): WarehouseJob {
  let i = 0,
    cancelled = false;
  return {
    begin() {},
    before(dt) {
      const p = read();
      if (cancelled || i === points.length) {
        move(p, dt);
        return;
      }
      const d = vec(points[i].point).sub(vec(p));
      move(
        vec(p)
          .add(d.clampLength(0, speed * dt))
          .toArray(),
        dt,
      );
    },
    after() {
      if (
        !cancelled &&
        i < points.length &&
        near(read(), points[i].point, 0.00015) &&
        stopped()
      ) {
        points[i].arrive?.();
        i++;
      }
    },
    cancel() {
      cancelled = true;
    },
    stopped,
    complete: () => !cancelled && i === points.length,
  };
}
export async function assembleSheetCutting(
  sceneId: string,
  runId: string,
  c: CompiledSceneRuntime,
) {
  const cfg = c.sheetCutting!,
    physics = await createJoltBackend(c.physics);
  try {
    const device = (id: string) => c.devices.get(id)!,
      body = (id: string) => c.bodyMap.get(id + "/body")!,
      pose = (id: string) => physics.readBody!(id),
      param = (id: string, k: string) => Number(device(id).parameters[k]);
    const location = (key: string) =>
        device(key.split(".")[0]).locations[key].position,
      at = (b: RuntimeBody) => pose(b.id).position;
    const stopped = (b: RuntimeBody) =>
      Math.hypot(...pose(b.id).velocity) < 0.016 &&
      Math.hypot(...(pose(b.id).angularVelocity ?? [])) < 0.1;
    const move = (b: RuntimeBody, p: Vec3, dt: number) => {
      const goal = {
        position: p,
        rotation: b.rotation,
        velocity: [0, 0, 0] as Vec3,
      };
      if (b.role === "tool") physics.moveTool!(b.id, goal, dt);
      else physics.moveKinematicBody!(b.id, goal, dt);
    };
    const shift = (b: RuntimeBody, delta: Vec3, dt: number) =>
      move(b, vec(b.position).add(vec(delta)).toArray(), dt);
    const partIds = cfg.sheets.flatMap((s) => s.parts),
      idsByNumber = new Map([...c.subjectIds].map(([id, num]) => [num, id]));
    const who = (r: ActionRequest) =>
      idsByNumber.get(Number(r.arguments.subject_id));
    const supply = getDeviceModule("material_source_station").createSupply(
      physics,
    );
    let tick = 0,
      closing = false,
      index = 0,
      stage:
        | "new"
        | "feeding"
        | "at_feed"
        | "on_bed"
        | "cut_position"
        | "cut"
        | "sorting"
        | "on_waste"
        | "scrap_exit" = "new";
    const sheet = () => cfg.sheets[index];
    const cut = new Set<string>(),
      scrapped = new Set<string>(),
      delivered = new Set<string>(),
      sorted = new Set<string>();
    const inventory = new Map(cfg.bins.map((b) => [b.id, [] as string[]]));
    const groupState = new Map(
      [...cfg.groups.keys()].map((k) => [
        k,
        "collecting" as "collecting" | "on_vehicle" | "on_output" | "delivered",
      ]),
    );
    const records: Receipt[] = [],
      complete = new Set<string>(),
      starts = new Map<string, number>(),
      routes: TransportRoute[] = [];
    const deposits: {
      material: string;
      bin: string;
      tick: number;
      count: number;
    }[] = [];
    const handoffs: {
      group: string;
      phase: "pickup" | "dropoff";
      tick: number;
      members: string[];
      base: Vec3;
    }[] = [];
    const contours: {
      sheet: string;
      part: string;
      points: Vec3[];
      tick: number;
    }[] = [];
    const record = (r: ActionRequest, extra: Partial<Receipt> = {}) => {
      if (complete.has(r.requestId))
        throw new Error("Duplicate cutting receipt");
      complete.add(r.requestId);
      records.push({
        request: r.requestId,
        started: starts.get(r.requestId)!,
        tick,
        device: r.device,
        behavior: r.behavior,
        ...extra,
      });
    };
    const points = cfg.gauges,
      sort = location(points.sort),
      cutPoint = location(points.cut),
      drop = location(points.drop);
    const clearance = cfg.clearance_height_m,
      bedHeight = cfg.bed.size[1] / 2;
    const bedAt = (p: Vec3) =>
      near(at(cfg.bed), above(p, p[1] - bedHeight), 0.002) && stopped(cfg.bed);
    const armModel = c.robots.get(cfg.robot)!,
      robot = getDeviceModule("robot_arm"),
      arm = robot.createArticulatedArm(
        armModel,
        armModel.model.tooling.approach_axis_local!,
        physics,
      );
    const frames = new Map(
      partIds.map((id) => [id, sceneGraspFrames(device(id))]),
    );
    const transfer = robot.createPickPlaceMotion(
      physics,
      body,
      (id, frame, p) => worldGraspFrame(frames.get(id)!, frame, p, 0),
    );
    let held: string | undefined;
    const gripId = cfg.lift + "/vacuum";
    function admit() {
      if (closing || stage !== "new" || !sheet()) return;
      supply.presentAtRest([body(sheet().id)]);
      stage = "feeding";
    }
    function moveGantry(p: Vec3, dt: number) {
      const d = vec(p).sub(vec(cfg.suction.position));
      shift(cfg.gantryRail, [0, 0, d.z], dt);
      shift(cfg.gantryLift, [0, d.y, d.z], dt);
      shift(cfg.gantryExtension, [d.x, d.y, d.z], dt);
      move(cfg.suction, p, dt);
    }
    const railTargets = new Map([
      [cfg.gantry + ".feed", location(points.feed)],
      [cfg.gantry + ".table", sort],
      [cfg.gantry + ".waste", location(points.waste)],
    ]);
    const rail = new WarehouseActionAdapter(
      cfg.gantry,
      sceneId,
      runId,
      ["move_to_location"],
      (r) => {
        const dest = railTargets.get(String(r.arguments.target));
        if (!dest) throw new Error("Unknown gantry dock");
        return pathJob(
          () => at(cfg.suction),
          moveGantry,
          () => stopped(cfg.suction),
          [
            { point: above(at(cfg.suction), clearance) },
            { point: above(dest, clearance) },
          ],
          param(cfg.gantry, "travel_speed_mps"),
        );
      },
      () => stopped(cfg.suction),
      () => ({}),
      "execute",
      (r) => record(r, { material: held, target: String(r.arguments.target) }),
    );
    const lift = new WarehouseActionAdapter(
      cfg.lift,
      sceneId,
      runId,
      ["accept_material", "release_material"],
      (r) => {
        const f = requestFields(r),
          b = body(f.material),
          pick = r.behavior === "accept_material",
          p = location(pick ? f.source : f.target);
        const contact = above(p, p[1] + b.size[1]);
        return pathJob(
          () => at(cfg.suction),
          moveGantry,
          () => stopped(cfg.suction),
          [
            {
              point: contact,
              arrive: () => {
                if (pick) {
                  if (
                    !near(at(b), above(p, p[1] + b.size[1] / 2), 0.023) ||
                    !stopped(b)
                  )
                    throw new Error("板料不在吸盘交接点");
                  physics.createGrasp!(gripId, cfg.suction.id, b.id);
                  held = f.material;
                } else {
                  if (
                    held !== f.material ||
                    !physics.hasGrasp!(gripId) ||
                    !near(at(b), above(p, p[1] + b.size[1] / 2), 0.023)
                  )
                    throw new Error("板料未对准接收面");
                  if (f.target === points.sort) {
                    physics.bindLoad!(cfg.bed.id, b.id, gripId);
                    stage = "on_bed";
                  } else {
                    physics.removeGrasp!(gripId);
                    stage = "on_waste";
                  }
                  held = undefined;
                }
              },
            },
            { point: above(p, clearance) },
          ],
          param(cfg.lift, "lift_speed_mps"),
        );
      },
      () => stopped(cfg.suction),
      () => ({}),
      "execute",
      (r) => {
        const f = requestFields(r);
        record(r, { material: f.material, source: f.source, target: f.target });
      },
    );
    const table = new WarehouseActionAdapter(
      cfg.table,
      sceneId,
      runId,
      ["transport_to_position"],
      (r) => {
        const target = location(String(r.arguments.target));
        return pathJob(
          () => at(cfg.bed),
          (p, dt) => move(cfg.bed, p, dt),
          () => stopped(cfg.bed),
          [{ point: above(target, target[1] - bedHeight) }],
          param(cfg.table, "speed_mps"),
        );
      },
      () => stopped(cfg.bed),
      () => ({}),
      "execute",
      (r) => {
        stage = r.arguments.target === points.cut ? "cut_position" : "sorting";
        record(r, { material: who(r), target: String(r.arguments.target) });
      },
    );
    function moveLaser(p: Vec3, dt: number) {
      const d = vec(p).sub(vec(cfg.tip.position));
      shift(cfg.cutAxes[0], [d.x, 0, 0], dt);
      shift(cfg.cutAxes[1], [d.x, 0, d.z], dt);
      shift(cfg.cutAxes[2], [d.x, d.y, d.z], dt);
      move(cfg.tip, p, dt);
    }
    const cutDriver = new WarehouseActionAdapter(
      cfg.laser,
      sceneId,
      runId,
      ["machine_material"],
      () => {
        const current = sheet(),
          root = body(current.id),
          raw = pose(root.id);
        const waypoints: Waypoint[] = [];
        for (const id of current.parts) {
          const b = body(id),
            offset = cfg.offsets.get(id)!,
            rotation = new Quaternion(...raw.rotation);
          const center = vec(offset)
              .applyQuaternion(rotation)
              .add(vec(raw.position)),
            top = center.y + b.size[1] / 2 + cfg.laserMotion.stand_off_m;
          const path = cfg.outlines
            .get(device(id).prototype_ref!)!
            .map((local) => {
              const p = vec(local).applyQuaternion(rotation).add(center);
              p.y += cfg.laserMotion.stand_off_m;
              return p.toArray();
            });
          const observed: Vec3[] = [];
          waypoints.push(
            { point: above(path[0], top + cfg.laserMotion.clearance_m) },
            ...path.map((p, i) => ({
              point: p,
              arrive: () => {
                if (
                  !bedAt(cutPoint) ||
                  !physics.isCarriedBy!(root.id, cfg.bed.id)
                )
                  throw new Error("Cut bed interlock lost");
                observed.push([...at(cfg.tip)]);
                if (i === path.length - 1)
                  contours.push({
                    sheet: current.id,
                    part: id,
                    points: observed,
                    tick,
                  });
              },
            })),
            { point: above(path[0], top + cfg.laserMotion.clearance_m) },
          );
        }
        waypoints.push({ point: cfg.tip.position });
        const trace=pathJob(
          () => at(cfg.tip),
          moveLaser,
          () => stopped(cfg.tip),
          waypoints,
          Math.min(cfg.laserMotion.trace_speed_mps,
            param(cfg.laserMotion.axes[0],"travel_speed_mps"),
            param(cfg.laserMotion.axes[1],"travel_speed_mps"),
            param(cfg.laserMotion.axes[2],"lift_speed_mps")),
        );
        return {...trace,before(dt){
          if(!closing && (!bedAt(cutPoint)||!physics.isCarriedBy!(root.id,cfg.bed.id)))
            throw new Error("切割过程中板料或工作台离位");
          trace.before(dt);
        }};
      },
      () => stopped(cfg.tip),
      () => ({}),
      "execute",
      (r) => {
        const current = sheet(),
          p = pose(body(current.id).id);
        if (
          !bedAt(cutPoint) ||
          current.parts.some(
            (id) =>
              !contours.some((e) => e.sheet === current.id && e.part === id),
          )
        )
          throw new Error("缺少切割闭合轨迹");
        supply.present(
          current.parts.map((id) => ({
            id: body(id).id,
            pose: {
              position: vec(cfg.offsets.get(id)!)
                .applyQuaternion(new Quaternion(...p.rotation))
                .add(vec(p.position))
                .toArray(),
              rotation: p.rotation,
              velocity: [0, 0, 0],
            },
          })),
        );
        for (const id of current.parts)
          physics.bindLoad!(cfg.bed.id, body(id).id);
        cut.add(current.id);
        stage = "cut";
        record(r, {
          material: current.id,
          target: points.cut,
          members: [...current.parts],
        });
      },
    );
    const binFor = (id: string) =>
      cfg.bins.find((b) => device(id).prototype_ref === b.category)!;
    const robotDrive = robot.createJobDriver(
      cfg.robot,
      sceneId,
      runId,
      ["pick_and_place", "move_to_pose"],
      (r) => {
        const f = requestFields(r);
        if (r.behavior === "move_to_pose")
          return transfer.home(arm, device(cfg.robot).locations[f.target]);
        const b = body(f.material),
          bin = binFor(f.material),
          members = inventory.get(bin.id)!,
          base = location(bin.point);
        const aim = above(base, base[1] + (members.length + 0.5) * b.size[1]),
          fixture = cfg.binFixtures.get(bin.id)!;
        return transfer.prepare(
          arm,
          f.material,
          {
            kind: "pick",
            frame: f.grasp,
            sourceReady: () =>
              bedAt(sort) &&
              cut.has(sheet().id) &&
              physics.isCarriedBy!(b.id, cfg.bed.id),
          },
          {
            kind: "fixture",
            bodyId: fixture.id,
            outward: [0, 1, 0],
            pose: {
              position: aim,
              rotation: [0, 0, 0, 1],
              velocity: [0, 0, 0],
            },
            placed: () =>
              physics.isCarriedBy!(b.id, fixture.id) && near(at(b), aim, 0.012),
            commit: () => {
              if (
                members.includes(f.material) ||
                members.length >= cfg.threshold
              )
                throw new Error("料箱身份或容量不符");
              members.push(f.material);
              deposits.push({
                material: f.material,
                bin: bin.id,
                tick,
                count: members.length,
              });
              sorted.add(f.material);
            },
          },
        );
      },
      () => arm.stopped,
      () => arm.holding,
      "start_pick",
      (r) => {
        const f = requestFields(r);
        record(r, { material: f.material, source: f.source, target: f.target });
      },
    );
    const outputGroup = (id: string) =>
      [...cfg.groups].find(([, members]) => members[0] === id)?.[0];
    function belt(
      leader: string,
      endpoint: string,
      materials: string[],
      output = false,
    ) {
      const line = c.leaders.get(leader)!;
      const carrier = (id: string) =>
        output ? cfg.carriers.get(outputGroup(id)!)! : body(id);
      const p = location(endpoint),
        endSurface = line.at(-1)! + "/surface";
      return getDeviceModule("conveyor").createSceneDriver(
        {
          sceneId,
          runId,
          leader,
          drives: line.map((k) => ({
            device: k,
            surfaceId: k + "/surface",
            flow: (
              device(k).contract.type_specific_contract as {
                surface: { flow_axis: Vec3 };
              }
            ).surface.flow_axis,
          })),
          subjects: new Map(
            materials.map((id) => [
              c.subjectIds.get(id)!,
              {
                id,
                bodyId: carrier(id).id,
                referenceOffset: [0, 0, 0] as Vec3,
              },
            ]),
          ),
          targets: [
            {
              id: endpoint,
              index: 1,
              position: p,
              heightMode: "preserve_supported",
              supportIds: [endSurface],
            },
          ],
          maxSpeed: param(leader, "speed_mps"),
          acceleration: 0.8,
          deceleration: 0.8,
          positionTolerance: 0.009,
          speedTolerance: 0.012,
          verticalTolerance: 0.025,
          settleTicks: 4,
          releasePermissionPort: "release_waiting_material",
          onSucceeded: (r) => {
            const id = who(r)!;
            if (leader === cfg.feed) stage = "at_feed";
            if (leader === cfg.waste && r.behavior === "transport_to_position")
              stage = "scrap_exit";
            record(r, {
              material: id,
              target: endpoint,
              ...(output
                ? { members: [...cfg.groups.get(outputGroup(id)!)!] }
                : {}),
            });
          },
        },
        physics,
        leader === cfg.feed
          ? undefined
          : (subject, target) => {
              if (closing || target.id !== endpoint) return false;
              const b = carrier(subject.id),
                actual = at(b);
              if (
                !physics.hasContactSupport!(b.id, endSurface) ||
                !stopped(b) ||
                Math.hypot(actual[0] - p[0], actual[2] - p[2]) > 0.026
              )
                return false;
              if (output) {
                const group = outputGroup(subject.id)!,
                  members = cfg.groups.get(group)!;
                if (
                  groupState.get(group) !== "on_output" ||
                  !members.every((id) =>
                    physics.isCarriedBy!(body(id).id, b.id),
                  )
                )
                  return false;
                physics.departLoadedCarrier!(
                  b.id,
                  members.map((id) => body(id).id),
                );
                groupState.set(group, "delivered");
                members.forEach((id) => delivered.add(id));
              } else {
                if (
                  stage !== "scrap_exit" ||
                  sheet().id !== subject.id ||
                  !sheet().parts.every((id) => sorted.has(id))
                )
                  return false;
                physics.deactivateBodies!([b.id]);
                scrapped.add(subject.id);
                index++;
                stage = "new";
              }
              return true;
            },
      );
    }
    const feedDrive = belt(
        cfg.feed,
        points.feed,
        cfg.sheets.map((s) => s.id),
      ),
      wasteDrive = belt(
        cfg.waste,
        cfg.waste + ".exit",
        cfg.sheets.map((s) => s.id),
      );
    const endDrive = belt(
      cfg.terminal,
      cfg.terminal + ".exit",
      [...cfg.groups.values()].map((m) => m[0]),
      true,
    );
    const mobile = getDeviceModule("agv"),
      nav = mobile.createNavigation(cfg.nav);
    let handling = false;
    const deckPosition = () =>
      vec(at(cfg.mobileBase)).add(vec(cfg.deckOffset)).toArray();
    function baseMove(p: FloorPoint, dt: number) {
      const destination: Vec3 = [p[0], cfg.mobileBase.position[1], p[1]];
      move(cfg.mobileBase, destination, dt);
      if (!handling)
        move(cfg.fork, vec(destination).add(vec(cfg.deckOffset)).toArray(), dt);
    }
    function switchHolder(
      members: string[],
      from: RuntimeBody,
      to: RuntimeBody,
    ) {
      if (!members.every((id) => physics.isCarriedBy!(body(id).id, from.id)))
        throw new Error("物料组与当前持有者不符");
      const moved: string[] = [];
      try {
        for (const id of members) {
          const b = body(id);
          physics.releaseLoad!(from.id, b.id);
          try {
            physics.bindLoad!(to.id, b.id);
          } catch (e) {
            physics.bindLoad!(from.id, b.id);
            throw e;
          }
          moved.push(id);
        }
      } catch (e) {
        for (const id of moved.reverse()) {
          physics.releaseLoad!(to.id, body(id).id);
          physics.bindLoad!(from.id, body(id).id);
        }
        throw e;
      }
    }
    const agvDriver = mobile.createTransportDriver(
      sceneId,
      runId,
      cfg.agv,
      nav,
      {
        position: () => planar(at(cfg.mobileBase)),
        moveTo: baseMove,
        hold: () => baseMove(planar(at(cfg.mobileBase)), 1 / 60),
        stopped: () => stopped(cfg.mobileBase) && stopped(cfg.fork),
      },
      param(cfg.agv, "speed_mps"),
      (r) => {
        const group = String(r.arguments.group),
          bin = cfg.bins.find((b) => b.group === group)!,
          members = cfg.groups.get(group)!,
          storage = cfg.binFixtures.get(bin.id)!,
          platform = cfg.carriers.get(group)!;
        const ordered = () => inventory.get(bin.id)!,
          check = (holder: RuntimeBody) =>
            members.every((id) => physics.isCarriedBy!(body(id).id, holder.id));
        const source = location(String(r.arguments.source)),
          destination = location(String(r.arguments.target));
        function exchange(pick: boolean): WarehouseJob {
          const binOrigin = location(bin.point),
            beltOrigin = above(drop, drop[1] + platform.size[1]),
            onDeck = deckPosition(),
            from = pick ? binOrigin : onDeck,
            to = pick ? onDeck : beltOrigin;
          const crossed = cfg.obstacles3D.filter(
            ({ min, max }) =>
              Math.min(from[0], to[0]) - platform.size[0] / 2 < max.x &&
              Math.max(from[0], to[0]) + platform.size[0] / 2 > min.x &&
              Math.min(from[2], to[2]) - platform.size[2] / 2 < max.z &&
              Math.max(from[2], to[2]) + platform.size[2] / 2 > min.z,
          );
          const safeY = Math.max(
            ...crossed.map((b) => b.max.y + 0.09),
            device(bin.id).geometry.bounds.max[1] + 0.09,
            onDeck[1] + 0.15,
            beltOrigin[1] + 0.12,
          );
          const unload = () => {
            if (
              !check(cfg.fork) ||
              !members.every((id, i) =>
                near(
                  at(body(id)),
                  above(to, to[1] + (i + 0.5) * body(id).size[1]),
                  0.018,
                ),
              )
            )
              throw new Error("运输组偏离交接口");
            if (!pick) {
              if (
                !physics.hasContactSupport!(
                  platform.id,
                  cfg.terminal + "/surface",
                )
              )
                throw new Error("末端承载面尚未就绪");
              switchHolder(members, cfg.fork, platform);
              handoffs.push({
                group,
                phase: "dropoff",
                tick,
                members: [...members],
                base: at(cfg.mobileBase),
              });
              groupState.set(group, "on_output");
            }
          };
          const path: Waypoint[] = [];
          if (pick)
            path.push(
              { point: above(from, safeY) },
              {
                point: from,
                arrive: () => {
                  if (
                    JSON.stringify(ordered()) !== JSON.stringify(members) ||
                    !check(storage)
                  )
                    throw new Error("满箱成员不符");
                  switchHolder(members, storage, cfg.fork);
                  handoffs.push({
                    group,
                    phase: "pickup",
                    tick,
                    members: [...members],
                    base: at(cfg.mobileBase),
                  });
                  inventory.set(bin.id, []);
                  groupState.set(group, "on_vehicle");
                },
              },
            );
          path.push(
            { point: above(from, safeY) },
            { point: above(to, safeY) },
            { point: to, arrive: unload },
          );
          if (!pick)
            path.push(
              { point: above(to, safeY) },
              { point: above(onDeck, safeY) },
              { point: onDeck },
            );
          const job = pathJob(
            () => at(cfg.fork),
            (p, dt) => move(cfg.fork, p, dt),
            () => stopped(cfg.fork),
            path,
            0.65,
          );
          return {
            ...job,
            begin() {
              handling = true;
              if (!pick) supply.presentAtRest([platform]);
              job.begin();
            },
            after(t) {
              job.after(t);
              if (job.complete()) handling = false;
            },
          };
        }
        return {
          group,
          source: planar(source),
          target: planar(destination),
          emptyRadius: cfg.radius,
          loadedRadius: Math.max(
            cfg.radius,
            Math.hypot(platform.size[0], platform.size[2]) / 2 + cfg.clearance,
          ),
          pickup: () => exchange(true),
          dropoff: () => exchange(false),
          holdsGroup: () => check(cfg.fork),
          receiverReady: () =>
            ![...groupState.values()].includes("on_output") &&
            endDrive.isStopped(),
          delivered: () =>
            check(platform) && groupState.get(group) === "on_output",
        };
      },
      (_r, route) => routes.push(route),
      (r) =>
        record(r, {
          source: String(r.arguments.source),
          target: String(r.arguments.target),
          members: [...cfg.groups.get(String(r.arguments.group))!],
        }),
    );
    const drives: DeviceActionPort[] = [
      feedDrive,
      wasteDrive,
      table,
      cutDriver,
      robotDrive,
      rail,
      lift,
      agvDriver,
      endDrive,
    ];
    for (const drive of drives) {
      const submit = drive.submit.bind(drive);
      drive.submit = (r) => {
        submit(r);
        starts.set(r.requestId, tick);
      };
    }
    function ready(r: ActionRequest) {
      if (closing) return false;
      const id = who(r),
        f = requestFields(r),
        current = sheet();
      if (r.device === cfg.agv) {
        const bin = cfg.bins.find((b) => b.group === r.arguments.group);
        return (
          !!bin &&
          bin.pickup === r.arguments.source &&
          r.arguments.target === points.agv_target &&
          groupState.get(bin.group) === "collecting" &&
          JSON.stringify(inventory.get(bin.id)) ===
            JSON.stringify(cfg.groups.get(bin.group))
        );
      }
      if (r.device === cfg.terminal) {
        const group = id && outputGroup(id);
        return (
          !!group &&
          groupState.get(group) === "on_output" &&
          (r.behavior === "release_material"
            ? endDrive.completedAt(id!, cfg.terminal + ".exit")
            : physics.hasSupport(
                cfg.carriers.get(group)!.id,
                cfg.terminal + "/surface",
              ))
        );
      }
      if (!current) return false;
      if (r.device === cfg.feed)
        return (
          stage === "feeding" &&
          id === current.id &&
          physics.hasSupport(body(id).id, cfg.feed + "/surface") &&
          stopped(body(id))
        );
      if (r.device === cfg.gantry) {
        const target = r.arguments.target;
        return target === cfg.gantry + ".feed"
          ? stage === "at_feed" && !held
          : target === cfg.gantry + ".table"
            ? held === current.id && !cut.has(current.id)
            : target === cfg.gantry + ".waste" &&
              held === current.id &&
              current.parts.every((k) => sorted.has(k));
      }
      if (r.device === cfg.lift) {
        const pick = r.behavior === "accept_material",
          key = pick ? f.source : f.target;
        if (f.material !== current.id || !key) return false;
        const p = location(key),
          aligned =
            Math.hypot(at(cfg.suction)[0] - p[0], at(cfg.suction)[2] - p[2]) <
            0.005;
        if (pick)
          return (
            !held &&
            aligned &&
            ((stage === "at_feed" &&
              key === points.feed &&
              physics.hasSupport(body(f.material).id, cfg.feed + "/surface")) ||
              (key === points.sort &&
                stage === "sorting" &&
                current.parts.every((k) => sorted.has(k)) &&
                arm.atHome))
          );
        return (
          held === current.id &&
          aligned &&
          ((key === points.sort && bedAt(sort) && !cut.has(current.id)) ||
            (key === points.waste && cut.has(current.id)))
        );
      }
      if (r.device === cfg.table)
        return (
          id === current.id &&
          !held &&
          physics.isCarriedBy!(body(id).id, cfg.bed.id) &&
          ((stage === "on_bed" && r.arguments.target === points.cut) ||
            (stage === "cut" && r.arguments.target === points.sort))
        );
      if (r.device === cfg.laser)
        return (
          stage === "cut_position" &&
          id === current.id &&
          bedAt(cutPoint) &&
          !cut.has(id)
        );
      if (r.device === cfg.robot) {
        if (r.behavior === "move_to_pose")
          return (
            current.parts.every((k) => sorted.has(k)) &&
            f.target === cfg.robot + ".home"
          );
        return (
          stage === "sorting" &&
          current.parts.includes(f.material) &&
          !sorted.has(f.material) &&
          f.source === points.sort &&
          f.target === binFor(f.material).point &&
          inventory.get(binFor(f.material).id)!.length < cfg.threshold &&
          physics.isCarriedBy!(body(f.material).id, cfg.bed.id)
        );
      }
      return (
        id === current.id &&
        (r.behavior === "release_material"
          ? stage === "scrap_exit" &&
            wasteDrive.completedAt(id, cfg.waste + ".exit")
          : stage === "on_waste" &&
            physics.hasSupport(body(id).id, cfg.waste + "/surface") &&
            stopped(body(id)))
      );
    }
    const definitions = [
      { key: "world/state", provider: "physics" },
      { key: cfg.robot + "/robot_state", provider: "physics" },
      ...[cfg.feed, cfg.waste, cfg.terminal].flatMap((id) =>
        ["loads", "transport"].map((k) => ({
          key: id + "/" + k,
          provider: "adapter:" + id,
        })),
      ),
    ];
    const observations = new ObservationRegistry(
      runId,
      definitions.map((d) => ({
        ...d,
        maxAgeTicks: 1,
        validate: (v) => !!v && typeof v === "object",
      })),
    );
    let pending: ObservationWrite[] = [];
    const environment: DeviceActionPort = {
      id: "@sheet-cell",
      supports: () => false,
      prepare() {
        throw new Error("环境不接受动作");
      },
      submit() {},
      cancel() {},
      prepareCancel: () => [],
      prepareStop: () => [],
      drainSignals: () => [],
      drainFeedback: () => [],
      dispose() {},
      requestStop() {
        closing = true;
        arm.stop();
      },
      isStopped: () =>
        arm.stopped &&
        [cfg.suction, cfg.bed, cfg.tip, cfg.mobileBase, cfg.fork].every(
          stopped,
        ),
      beforePhysics(dt, t) {
        tick = t;
        admit();
        arm.step(dt);
      },
      afterPhysics(_dt, t) {
        const bodies = Object.fromEntries(
          c.visualBodies.map((v) => {
            const active = physics.isBodyActive!(v.bodyId);
            let staged = false,
              p = active ? pose(v.bodyId) : undefined;
            if (
              !active &&
              sheet()?.parts.includes(v.instanceId) &&
              !cut.has(sheet().id) &&
              physics.isBodyActive!(body(sheet().id).id)
            ) {
              const raw = pose(body(sheet().id).id);
              staged = true;
              p = {
                ...raw,
                position: vec(cfg.offsets.get(v.instanceId)!)
                  .applyQuaternion(new Quaternion(...raw.rotation))
                  .add(vec(raw.position))
                  .toArray(),
              };
            }
            return [v.bodyId, { active, staged, pose: p }];
          }),
        );
        pending = [
          {
            key: "world/state",
            provider: "physics",
            runId,
            value: {
              tick: t,
              bodies,
              stage,
              sheet: sheet()?.id,
              held,
              inventory: Object.fromEntries(
                [...inventory].map(([k, ids]) => [k, [...ids]]),
              ),
              groups: Object.fromEntries(groupState),
              records: [...records],
              routes: [...routes],
              handoffs: [...handoffs],
              deposits: [...deposits],
              contours: [...contours],
              scrap: [...scrapped],
              delivered: [...delivered],
            },
          },
          {
            key: cfg.robot + "/robot_state",
            provider: "physics",
            runId,
            value: {
              q: [...arm.q],
              qdot: [...arm.qdot],
              holding: arm.holding,
              tcp: arm.pose,
            },
          },
        ];
      },
      drainObservations: () => pending.splice(0),
    };
    drives.unshift(environment);
    const goalReached = () =>
      !closing &&
      index === cfg.sheets.length &&
      scrapped.size === cfg.order.all[0].sheets.length &&
      contours.length === partIds.length &&
      [...cfg.groups].every(
        ([k, ids]) =>
          groupState.get(k) === "delivered" &&
          ids.every(
            (id) => delivered.has(id) && !physics.isBodyActive!(body(id).id),
          ),
      ) &&
      [...inventory.values()].every((v) => !v.length) &&
      !held &&
      arm.atHome &&
      drives.every((d) => d.isStopped());
    return createObservedCellProgram({
      sceneId,
      runId,
      compiled: c,
      physics,
      drives,
      observations,
      ready,
      completed: complete,
      sustaining: () => !closing,
      goalKey: "sheet-cutting/delivered",
      goalReached,
      deadlines: { preconditions: Math.ceil(60*cfg.queue_wait_s) },
    });
  } catch (e) {
    physics.dispose();
    throw e;
  }
}
