import { Quaternion, Vector3 } from "three";
import type { ActionBinding, ActionRequest } from "@/contracts/scheduler";
import type { CompiledSceneRuntime, Vec3 } from "@/contracts/scene-execution";
import type { BodyPose } from "@/contracts/physics";
import type { ObservationWrite } from "@/contracts/conditions";
import { getDeviceModule } from "@/devices/registry";
import {
  bindDeviceBehavior,
  signalLayoutFromContract,
} from "@/domain/runtime/bindDeviceBehavior";
import { bindProcess } from "@/domain/runtime/bindProcess";
import {
  sceneGraspFrames,
  worldGraspFrame,
} from "@/domain/runtime/materialGraspFrames";
import { createJoltBackend } from "@/runtime/physics/jolt/JoltPhysicsBackend";
import { SceneRuntimeProgram } from "@/runtime/engine/SceneRuntimeProgram";
import {
  ConditionProviders,
  ObservationRegistry,
  SignalRegistry,
} from "@/runtime/signals";
import type { DeviceActionPort } from "@/runtime/adapters/scene/DeviceActionPort";
import type { WarehouseJob } from "@/runtime/adapters/scene/WarehouseActionAdapter";
import { requestFields } from "./indexedFixtureBindings";

const v = (p: Vec3) => new Vector3(...p);
const steady = (p: BodyPose) =>
  Math.hypot(...p.velocity) < 0.03 &&
  Math.hypot(...(p.angularVelocity ?? [])) < 0.1;
type Receipt = {
  request: string;
  device: string;
  behavior: string;
  tick: number;
  started: number;
  material?: string;
  station?: string;
  sector?: number;
  angle?: number;
  fixture_point_world_m?: Vec3;
  pickup_center_world_m?: Vec3;
  source?: string;
  members?: string[];
  occupancy?: (string | null)[];
  tool?: string;
  point?: string;
  dwellTicks?: number;
  dwellStart?: number;
  dwellEnd?: number;
  error_m?: number;
  angle_error_deg?: number;
};
export async function assembleIndexedPipeline(
  sceneId: string,
  runId: string,
  c: CompiledSceneRuntime,
) {
  const cfg = c.indexedPipeline!,
    physics = await createJoltBackend(c.physics);
  try {
    const device = (id: string) => c.devices.get(id)!,
      body = (id: string) => c.bodyMap.get(id + "/body")!,
      pose = (id: string) => physics.readBody!(body(id).id);
    const pos = (key: string) =>
      v(device(key.split(".")[0]).locations[key].position);
    const par = (id: string, k: string) => Number(device(id).parameters[k]);
    const humans = new Map(
      [...cfg.humans].map(([id, rig]) => [
        id,
        getDeviceModule("human_operator").createMotion(
          physics,
          rig.humanBody,
          rig.handBody,
          par(id, "travel_speed_mps"),
          par(id, "lift_height_m"),
          par(id, "position_tolerance_m"),
        ),
      ]),
    );
    const table = getDeviceModule("rotary_table").createMotion(
      physics,
      cfg.rotor,
      cfg.pivot,
      cfg.axis,
      par(cfg.table, "rotate_speed_deg_s"),
      par(cfg.table, "rotate_accel_deg_s2"),
      par(cfg.table, "angle_tolerance_deg"),
      par(cfg.table, "settle_speed_deg_s"),
      0,
    );
    const robot = getDeviceModule("robot_arm"),
      arms = new Map(
        [...c.robots].map(([id, model]) => [
          id,
          robot.createArticulatedArm(
            model,
            model.model.tooling.approach_axis_local!,
            physics,
          ),
        ]),
      );
    const processing = new Map(
      [...arms]
        .filter(([id]) => cfg.operations.some((op) => op.robot === id))
        .map(([id, arm]) => [
          id,
          robot.createProcessingMotion(
            arm,
            par(id, "process_time_s"),
            par(id, "process_position_tolerance_m"),
            par(id, "process_angle_tolerance_deg"),
          ),
        ]),
    );
    const frames = new Map(
      [...cfg.fits.keys()].map((id) => [id, sceneGraspFrames(device(id))]),
    );
    const point = (id: string, frame: string, p: BodyPose) =>
      worldGraspFrame(frames.get(id)!, frame, p, 0);
    const transfer = robot.createPickPlaceMotion(physics, body, point);
    const units = cfg.groups.map((g) => ({
      ...g,
      placed: 0,
      sector: -1,
      loadAngle: 0,
      processed: new Set<number>(),
      onBelt: false,
      delivered: false,
    }));
    type Unit = (typeof units)[number];
    const owner = new Map(
      units.flatMap((g) => g.parts.map((id) => [id, g] as const)),
    );
    const fit = (id: string) => cfg.fits.get(id)!;
    const assemblies = new Map(c.physics.assemblies!.map((a) => [a.root, a]));
    const sectors: (Unit | null)[] = cfg.stations.map(() => null);
    const records: Receipt[] = [],
      completed = new Set<string>(),
      started = new Map<string, number>(),
      admitted = new Set<string>();
    let tick = 0,
      closing = false;
    const overlap: Record<string, number> = {};
    const engaged = new Map<string, string>();
    const deliveredBodies = new Set<string>();
    const record = (
      r: ActionRequest,
      t: number,
      extra: Partial<Receipt> = {},
    ) => {
      if (completed.has(r.requestId))
        throw new Error("重复工步回执 " + r.requestId);
      completed.add(r.requestId);
      engaged.delete(r.device);
      records.push({
        request: r.requestId,
        device: r.device,
        behavior: r.behavior,
        started: started.get(r.requestId) ?? t,
        tick: t,
        ...(extra.sector !== undefined
          ? {
              angle: table.measuredAngleDeg,
              fixture_point_world_m: table
                .slot(cfg.offsets[extra.sector])
                .toArray(),
            }
          : {}),
        ...extra,
      });
    };
    const describeJob = (
      r: ActionRequest,
      job: WarehouseJob,
    ): WarehouseJob => ({
      ...job,
      begin() {
        started.set(r.requestId, tick);
        engaged.set(r.device, r.behavior);
        job.begin();
      },
      cancel() {
        engaged.delete(r.device);
        job.cancel();
      },
    });
    const angleIndex = () => cfg.angles.findIndex((a) => table.at(a));
    const sectorAt = (station: string) => {
      const a = angleIndex(),
        s = cfg.stations.indexOf(station);
      return a < 0 || s < 0 ? -1 : (s - a + sectors.length) % sectors.length;
    };
    const seat = (sector: number) => table.slot(cfg.offsets[sector]);
    const centered = (unit: Unit) =>
      seat(unit.sector).add(
        new Vector3(0, fit(unit.root).flat_size_m[1] / 2, 0),
      );
    const locked = (unit: Unit) =>
      unit.sector >= 0 &&
      unit.placed > 0 &&
      physics.isCarriedBy!(body(unit.root).id, cfg.rotor) &&
      unit.parts
        .slice(1, unit.placed)
        .every(
          (id) => physics.assemblyRoot!(body(id).id) === body(unit.root).id,
        ) &&
      centered(unit).distanceTo(v(pose(unit.root).position)) < 0.045 &&
      new Quaternion()
        .setFromAxisAngle(
          v(cfg.axis),
          ((table.measuredAngleDeg - unit.loadAngle) * Math.PI) / 180,
        )
        .multiply(new Quaternion(...fit(unit.root).flat_rotation))
        .angleTo(new Quaternion(...pose(unit.root).rotation)) < 0.08;
    const allClear = () =>
      [...humans.values()].every((h) => h.atHome) &&
      [...arms.values()].every((a) => a.atHome && !a.holding);
    const canIndex = () => {
      if (!allClear() || angleIndex() < 0) return false;
      return cfg.stations.every((s, i) => {
        const u = sectors[sectorAt(s)];
        if (!u) return true;
        return (
          i < sectors.length - 1 &&
          (cfg.installation.length
            ? cfg.installation.every(
                (op) => op.station !== s || op.part < u.placed,
              )
            : u.placed === u.parts.length) &&
          locked(u) &&
          cfg.operations.every(
            (op, k) => op.station !== s || u.processed.has(k),
          )
        );
      });
    };
    const member = (u: Unit, id: string) =>
      assemblies
        .get(body(u.root).id)!
        .members.find((m) => m.body === body(id).id)!;
    const onStock = (id: string) =>
      physics.isBodyActive!(body(id).id) &&
      physics.isCarriedBy!(body(id).id, cfg.stock);
    const laneByMaterial = new Map(
      cfg.feeds.flatMap((lane) =>
        units.map((u) => [u.parts[lane.part], lane] as const),
      ),
    );
    const readyAtPickup = new Set<string>();
    const atPickup = (id: string) => {
      const lane = laneByMaterial.get(id);
      return (
        !!lane &&
        readyAtPickup.has(id) &&
        steady(pose(id)) &&
        physics.hasContactSupport!(
          body(id).id,
          lane.pickup.split(".")[0] + "/surface",
        )
      );
    };
    const assemblyPose = (u: Unit, id: string, s: number): BodyPose => {
      if (id === u.root)
        return {
          position: seat(s)
            .add(new Vector3(0, fit(id).flat_size_m[1] / 2, 0))
            .toArray(),
          rotation: fit(id).flat_rotation,
          velocity: [0, 0, 0],
        };
      const m = member(u, id),
        base = pose(u.root),
        q = new Quaternion(...base.rotation);
      return {
        position: v(m.position)
          .applyQuaternion(q)
          .add(v(base.position))
          .toArray(),
        rotation: cfg.installation.length
          ? q.multiply(new Quaternion(...m.rotation)).toArray()
          : fit(id).flat_rotation,
        velocity: [0, 0, 0],
      };
    };
    const matchesSeat = (id: string, target: BodyPose, support: string) =>
      steady(pose(id)) &&
      physics.hasContactSupport!(body(id).id, support) &&
      v(target.position).distanceTo(v(pose(id).position)) < 0.018 &&
      new Quaternion(...target.rotation).angleTo(
        new Quaternion(...pose(id).rotation),
      ) < 0.065;
    function install(u: Unit, id: string) {
      const root = body(u.root).id;
      if (cfg.installation.length) {
        if (id !== u.root) {
          physics.releaseLoad!(cfg.rotor, root);
          try {
            physics.snapAssembly!(root, body(id).id);
          } finally {
            physics.bindLoad!(cfg.rotor, root);
          }
        } else physics.bindLoad!(cfg.rotor, root);
        readyAtPickup.delete(id);
      } else if (u.placed + 1 === u.parts.length) {
        physics.snapAssembly!(root);
        physics.bindLoad!(cfg.rotor, root);
      }
      u.placed++;
    }
    function manual(r: ActionRequest): WarehouseJob {
      const f = requestFields(r),
        id = f.material,
        u = owner.get(id)!,
        s = sectorAt(f.target),
        isBase = id === u.root;
      const human = humans.get(r.device)!;
      const op = cfg.installation[u.placed];
      const fromBelt = cfg.feeds.length > 0;
      if (
        (fromBelt
          ? !op ||
            op.actor !== r.device ||
            op.station !== f.target ||
            op.pickup !== f.source ||
            !atPickup(id)
          : f.source !== cfg.inputs.get(id) ||
            f.target !== cfg.stations[0] ||
            admitted.has(id)) ||
        s < 0 ||
        u.parts[u.placed] !== id ||
        (isBase ? sectors[s] !== null : sectors[s] !== u)
      )
        throw new Error("人工装配料位、物料顺序或工装占用不符：" + id);
      const target = assemblyPose(u, id, s),
        destination = v(target.position);
      const support = isBase ? cfg.rotor : body(u.root).id;
      const placed = () => matchesSeat(id, target, support);
      const original: BodyPose = fromBelt
        ? pose(id)
        : {
            position: body(id).position,
            rotation: [0, 0, 0, 1],
            velocity: [0, 0, 0],
          };
      const rotation = new Quaternion(...target.rotation).multiply(
        new Quaternion(...original.rotation).invert(),
      );
      const source = () => point(id, f.grasp, pose(id)).contact;
      let carry: WarehouseJob;
      return describeJob(r, {
        begin() {
          if (!fromBelt) {
            physics.activateBodies!([{ id: body(id).id, pose: original }]);
            admitted.add(id);
            physics.bindLoad!(cfg.stock, body(id).id);
          }
          if (isBase) {
            sectors[s] = u;
            u.sector = s;
            u.loadAngle = cfg.angles[angleIndex()];
          }
          carry = human.job({
            material: id,
            body: body(id).id,
            source,
            destination,
            handleOffset: source().sub(v(original.position)),
            rotationDelta: rotation,
            sourceReady: () => (fromBelt ? atPickup(id) : onStock(id)),
            captured: () => {},
            receiverReady: () => sectorAt(f.target) === s && sectors[s] === u,
            placed,
            accept: () => {},
            complete(t) {
              install(u, id);
              record(r, t, {
                material: id,
                station: f.target,
                sector: s,
                ...(fromBelt ? { members: u.parts.slice(0, u.placed) } : {}),
              });
            },
          });
          carry.begin();
        },
        before: (dt) => carry?.before(dt),
        after: (t) => carry?.after(t),
        cancel: () => carry?.cancel(),
        stopped: () => human.stopped,
        complete: () => !!carry?.complete(),
      });
    }
    function indexJob(r: ActionRequest) {
      const a = r.arguments.angleTag as { value: number; unit: string },
        start = angleIndex();
      if (
        !canIndex() ||
        a.unit !== "°" ||
        a.value !== cfg.angles[(start + 1) % sectors.length]
      )
        throw new Error("转台只能在工位清场后前进一个工区");
      return describeJob(
        r,
        table.job(
          a.value,
          () => allClear() && sectors.every((u) => !u || locked(u)),
          (t) =>
            record(r, t, {
              angle: table.measuredAngleDeg,
              occupancy: sectors.map((u) => u?.root ?? null),
            }),
        ),
      );
    }
    function robotJob(r: ActionRequest): WarehouseJob {
      const arm = arms.get(r.device)!,
        f = requestFields(r),
        id = f.material,
        u = owner.get(id);
      if (r.behavior === "move_to_pose") {
        if (f.target !== r.device + ".home") throw new Error("未知退回点");
        const job = transfer.home(arm, device(r.device).locations[f.target]);
        return describeJob(r, {
          ...job,
          before(dt) {
            arm.step(dt);
            job.before(dt);
          },
          after(t) {
            job.after(t);
            if (job.complete() && !completed.has(r.requestId)) record(r, t);
          },
        });
      }
      const op = u && cfg.installation[u.placed];
      if (
        u &&
        r.behavior === "pick_and_place" &&
        op?.actor === r.device &&
        op.station === f.target
      ) {
        if (
          u.parts[u.placed] !== id ||
          f.source !== op.pickup ||
          !atPickup(id) ||
          !locked(u) ||
          sectorAt(f.target) !== u.sector
        )
          throw new Error("轮毂装配来料或工装未就绪：" + id);
        const target = assemblyPose(u, id, u.sector);
        const job = transfer.prepare(
          arm,
          id,
          { kind: "pick", frame: f.grasp, sourceReady: () => atPickup(id) },
          {
            kind: "support",
            pose: target,
            placed: () => matchesSeat(id, target, body(u.root).id),
            commit: (t) => {
              install(u, id);
              record(r, t, {
                material: id,
                station: f.target,
                sector: u.sector,
                members: u.parts.slice(0, u.placed),
              });
            },
          },
        );
        return describeJob(r, {
          ...job,
          before(dt) {
            arm.step(dt);
            job.before(dt);
          },
        });
      }
      if (!u || !locked(u)) throw new Error("工件未被工装持有：" + id);
      if (r.behavior === "process_material") {
        const opIndex = cfg.operations.findIndex(
          (o) =>
            o.robot === r.device &&
            o.station === f.station &&
            o.tool === f.tool &&
            o.point === f.process &&
            u.parts[o.part] === id,
        );
        if (
          opIndex < 0 ||
          u.processed.has(opIndex) ||
          sectorAt(f.station) !== u.sector
        )
          throw new Error("加工端点、工装或工件身份不符：" + id);
        const port = (
          device(id).contract.interfaces as {
            interface_id: string;
            local_frame: { position: Vec3; forward: Vec3 };
          }[]
        ).find((p) => p.interface_id === f.process)!;
        const d = device(id),
          q = new Quaternion(...d.geometry.world_rotation),
          offset = v(port.local_frame.position)
            .applyQuaternion(q)
            .add(v(d.geometry.world_position))
            .sub(v(body(id).position));
        const normal = v(port.local_frame.forward).applyQuaternion(q);
        return describeJob(
          r,
          processing.get(r.device)!.job(
            () => {
              const poseNow = pose(id),
                orient = new Quaternion(...poseNow.rotation);
              return {
                position: offset
                  .clone()
                  .applyQuaternion(orient)
                  .add(v(poseNow.position)),
                outward: normal.clone().applyQuaternion(orient),
              };
            },
            () => sectorAt(f.station) === u.sector && locked(u),
            (t, e) => {
              u.processed.add(opIndex);
              record(r, t, {
                material: id,
                station: f.station,
                sector: u.sector,
                tool: f.tool,
                point: f.process,
                dwellStart: e.startTick,
                dwellEnd: e.endTick,
                dwellTicks: e.dwellTicks,
                error_m: e.maxPositionError,
                angle_error_deg: e.maxAngleErrorDeg,
              });
            },
          ),
        );
      }
      const sector = u.sector;
      if (
        r.behavior !== "pick_and_place" ||
        r.device !== cfg.unloader ||
        f.source !== cfg.stations.at(-1) ||
        u.placed !== u.parts.length ||
        f.target !== cfg.placement ||
        sectorAt(f.source) !== sector ||
        u.processed.size !== cfg.operations.length ||
        units.some((g) => g.onBelt)
      )
        throw new Error("成品卸料条件不满足：" + id);
      const rootPose = pose(u.root),
        rootQ = new Quaternion(...rootPose.rotation);
      const m = id === u.root ? undefined : member(u, id);
      const rootCenter = pos(f.target).add(
        new Vector3(0, fit(u.root).flat_size_m[1] / 2, 0),
      );
      const center = rootCenter
        .clone()
        .add(m ? v(m.position).applyQuaternion(rootQ) : new Vector3());
      const desired: BodyPose = {
        position: center.toArray(),
        rotation: m
          ? rootQ
              .clone()
              .multiply(new Quaternion(...m.rotation))
              .toArray()
          : rootPose.rotation,
        velocity: [0, 0, 0],
      };
      const job = transfer.prepare(
        arm,
        id,
        {
          kind: "pick",
          frame: f.grasp,
          sourceReady: () => locked(u) && sectorAt(f.source) === sector,
        },
        {
          kind: "support",
          pose: desired,
          placed: () =>
            !physics.hasGraspForBody!(body(id).id) &&
            steady(pose(u.root)) &&
            physics.hasContactSupport!(
              body(u.root).id,
              c.entryDevice + "/surface",
            ) &&
            rootCenter.distanceTo(v(pose(u.root).position)) < 0.025,
          commit: (t) => {
            sectors[sector] = null;
            u.sector = -1;
            u.onBelt = true;
            record(r, t, {
              material: id,
              station: f.source,
              sector,
              members: [...u.parts],
            });
          },
        },
      );
      return describeJob(r, {
        ...job,
        before(dt) {
          arm.step(dt);
          job.before(dt);
        },
      });
    }
    const drivers: DeviceActionPort[] = [
      ...[...humans].map(([id, human]) =>
        getDeviceModule("human_operator").createDriver(
          sceneId,
          runId,
          id,
          manual,
          () => human.stopped,
          () => !!human.holding,
        ),
      ),
      getDeviceModule("rotary_table").createDriver(
        sceneId,
        runId,
        cfg.table,
        indexJob,
        () => table.stopped,
        () => ({
          angle: table.measuredAngleDeg,
          occupied: sectors.some(Boolean),
        }),
        cfg.angles,
        par(cfg.table, "angle_tolerance_deg"),
      ),
    ];
    for (const [id, arm] of arms)
      drivers.push(
        robot.createJobDriver(
          id,
          sceneId,
          runId,
          id === cfg.unloader || cfg.installation.some((o) => o.actor === id)
            ? ["process_material", "pick_and_place", "move_to_pose"]
            : ["process_material"],
          robotJob,
          () => arm.stopped,
          () => arm.holding,
          (r) =>
            r.behavior === "process_material" ? "start_process" : "start_pick",
        ),
      );
    const out = c.exitDevice,
      exit = pos(cfg.exit);
    let releasing: ActionRequest | undefined;
    const line = getDeviceModule("conveyor").createSceneDriver(
      {
        leader: out,
        sceneId,
        runId,
        drives: c.leaders.get(out)!.map((id) => ({
          device: id,
          surfaceId: id + "/surface",
          flow: (
            device(id).contract.type_specific_contract as {
              surface: { flow_axis: Vec3 };
            }
          ).surface.flow_axis,
        })),
        subjects: new Map(
          units.map((g) => [
            c.subjectIds.get(g.root)!,
            {
              id: g.root,
              bodyId: body(g.root).id,
              referenceOffset: [0, 0, 0] as Vec3,
            },
          ]),
        ),
        targets: [
          {
            id: cfg.exit,
            index: 1,
            position: exit.toArray(),
            heightMode: "preserve_supported",
            supportIds: [out + "/surface"],
          },
        ],
        maxSpeed: par(out, "speed_mps"),
        acceleration: par(out, "speed_mps") / par(out, "accel_time_s"),
        deceleration: par(out, "speed_mps") / par(out, "decel_time_s"),
        positionTolerance: 0.015,
        speedTolerance: 0.018,
        verticalTolerance: 0.04,
        settleTicks: 3,
        releasePermissionPort: "release_waiting_material",
        onSucceeded: (r) => {
          const u = units.find(
            (g) => c.subjectIds.get(g.root) === r.arguments.subject_id,
          )!;
          record(r, tick, {
            material: u.root,
            station: cfg.exit,
            ...(r.behavior === "release_material"
              ? { members: [...u.parts] }
              : {}),
          });
        },
      },
      physics,
      (subject, target) => {
        const u = owner.get(subject.id);
        if (
          !releasing ||
          !u ||
          !u.onBelt ||
          u.delivered ||
          target.id !== cfg.exit ||
          u.processed.size !== cfg.operations.length ||
          !u.parts.every(
            (id) => physics.assemblyRoot!(body(id).id) === body(u.root).id,
          ) ||
          !steady(pose(u.root)) ||
          !physics.hasContactSupport!(body(u.root).id, out + "/surface") ||
          v(pose(u.root).position).distanceTo(v(target.position)) > 0.022
        )
          return false;
        physics.deactivateBodies!([body(u.root).id]);
        u.onBelt = false;
        u.delivered = true;
        for (const id of u.parts) deliveredBodies.add(id);
        return true;
      },
    );
    const submit = line.submit.bind(line);
    line.submit = (r) => {
      started.set(r.requestId, tick);
      engaged.set(out, r.behavior);
      releasing = r.behavior === "release_material" ? r : undefined;
      submit(r);
    };
    drivers.push(line);
    const supply = getDeviceModule("material_source_station").createSupply(
      physics,
    );
    // A source can admit its next serial number as soon as the previous part
    // has been installed. Other lanes continue independently when one is full.
    function admitFeeds() {
      if (closing) return;
      for (const lane of cfg.feeds) {
        const u = units.find((g) => g.placed <= lane.part);
        if (!u) continue;
        const id = u.parts[lane.part];
        if (!admitted.has(id)) {
          supply.presentAtRest([body(id)]);
          admitted.add(id);
        }
      }
    }
    const feedDrivers = new Map(
      cfg.feeds.map((lane) => {
        const id = lane.pickup.split(".")[0],
          surfaceId = id + "/surface";
        const flow = (
          device(id).contract.type_specific_contract as {
            surface: { flow_axis: Vec3 };
          }
        ).surface.flow_axis;
        const subjects = new Map(
          units.map((u) => {
            const material = u.parts[lane.part];
            return [
              c.subjectIds.get(material)!,
              {
                id: material,
                bodyId: body(material).id,
                referenceOffset: [0, 0, 0] as Vec3,
              },
            ] as const;
          }),
        );
        const drive = getDeviceModule("conveyor").createSceneDriver(
          {
            leader: id,
            sceneId,
            runId,
            drives: [{ device: id, surfaceId, flow }],
            subjects,
            targets: [
              {
                id: lane.pickup,
                index: 1,
                position: pos(lane.pickup).toArray(),
                heightMode: "preserve_supported",
                supportIds: [surfaceId],
              },
            ],
            maxSpeed: par(id, "speed_mps"),
            acceleration: par(id, "speed_mps") / par(id, "accel_time_s"),
            deceleration: par(id, "speed_mps") / par(id, "decel_time_s"),
            positionTolerance: 0.009,
            speedTolerance: 0.012,
            verticalTolerance: 0.025,
            settleTicks: 3,
            releasePermissionPort: "release_waiting_material",
            onSucceeded: (r) => {
              const material = subjects.get(Number(r.arguments.subject_id))!.id;
              const center = pose(material).position,
                target = pos(lane.pickup);
              if (
                !physics.hasContactSupport!(body(material).id, surfaceId) ||
                Math.hypot(center[0] - target.x, center[2] - target.z) > 0.015
              )
                throw new Error("供料未在指定取料口得到支承：" + material);
              readyAtPickup.add(material);
              record(r, tick, {
                material,
                station: lane.pickup,
                pickup_center_world_m: center,
                source: lane.source,
              });
            },
          },
          physics,
          () => false,
        );
        const submitFeed = drive.submit.bind(drive);
        drive.submit = (r) => {
          started.set(r.requestId, tick);
          submitFeed(r);
        };
        drivers.push(drive);
        return [id, { drive, subjects, surfaceId }] as const;
      }),
    );
    const signals = new SignalRegistry(
      runId,
      [...c.devices.values()].flatMap((d) =>
        signalLayoutFromContract(sceneId, d.instance_id, d.contract),
      ),
    );
    const providers = new ConditionProviders(),
      actions: ActionBinding[] = [];
    for (const call of c.bundle.calls) {
      if (
        actions.some(
          (a) => a.device === call.device && a.behavior === call.behavior,
        )
      )
        continue;
      const d = device(call.device),
        driver = drivers.find((x) => x.id === call.device)!;
      const stopped = call.device + "/" + call.behavior + ".stopped";
      providers.register(stopped, { evaluate: () => driver.isStopped() });
      const binding = bindDeviceBehavior(
        call.device,
        d.contract,
        call.behavior,
        {
          parameters: d.parameters,
          contractVersion: String(d.contract.version),
          stopped: [stopped],
          resources: (ctx) => {
            const r = ctx.request as ActionRequest,
              f = requestFields(r);
            if (r.device === cfg.table)
              return [...humans.keys(), ...arms.keys()].map(
                (id) => "device/" + id,
              );
            return f.material ? ["material/" + f.material] : [];
          },
          validatePayload: (p) => {
            if (
              p &&
              (p as { binding: string }).binding !==
                call.device + "." + call.behavior
            )
              throw new Error("动作载荷与绑定不符");
          },
        },
      );
      for (const key of [...binding.preconditions, ...binding.authorization])
        providers.register(key, {
          evaluate: (ctx) => {
            const r = ctx.request as ActionRequest;
            if (closing || !r || !driver.isStopped()) return false;
            const feed = feedDrivers.get(r.device);
            if (feed) {
              const subject = feed.subjects.get(Number(r.arguments.subject_id));
              return (
                !!subject &&
                admitted.has(subject.id) &&
                !readyAtPickup.has(subject.id) &&
                supply.settledOn(subject.bodyId, feed.surfaceId, 0.03, 0.1)
              );
            }
            if (r.device === cfg.table) return canIndex();
            if (r.device === out)
              return units.some(
                (g) =>
                  g.onBelt &&
                  c.subjectIds.get(g.root) === r.arguments.subject_id,
              );
            const f = requestFields(r);
            if (
              laneByMaterial.has(f.material) &&
              (r.behavior === "carry_material" ||
                (r.behavior === "pick_and_place" &&
                  r.device !== cfg.unloader)) &&
              !atPickup(f.material)
            )
              return false;
            return angleIndex() >= 0;
          },
        });
      for (const key of binding.sustaining)
        providers.register(key, {
          evaluate: (ctx) =>
            !closing &&
            ctx.frame.samples[sceneId + "/" + call.device + "/error"]?.value !==
              true,
        });
      for (const key of binding.completion)
        providers.register(key, {
          evaluate: (ctx) =>
            !!ctx.request &&
            completed.has(ctx.request.requestId) &&
            ctx.requestState?.outcome === "succeeded",
        });
      actions.push(binding);
    }
    const definitions = [
      { key: "world/state", provider: "physics" },
      ...[...arms.keys()].map((id) => ({
        key: id + "/robot_state",
        provider: "physics",
      })),
      ...[out, ...feedDrivers.keys()].flatMap((id) =>
        ["loads", "transport"].map((s) => ({
          key: id + "/" + s,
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
    const visible = [
      ...c.visualBodies.map((b) => b.bodyId),
      ...Array.from(cfg.humans.values(), (h) => h.handBody),
    ];
    const env: DeviceActionPort = {
      id: "@indexed-pipeline",
      supports: () => false,
      prepare() {
        throw new Error("环境不接受动作");
      },
      submit() {},
      cancel() {},
      prepareStop: () => [],
      prepareCancel: () => [],
      requestStop() {
        closing = true;
      },
      isStopped: () =>
        table.stopped &&
        [...humans.values()].every((h) => h.stopped) &&
        [...arms.values()].every((a) => a.stopped),
      dispose() {},
      drainSignals: () => [],
      drainFeedback: () => [],
      beforePhysics(_dt, t) {
        tick = t;
        admitFeeds();
      },
      afterPhysics(_dt, t) {
        const bodies = Object.fromEntries(
          visible.map((id) => {
            const b = c.bodyMap.get(id)!,
              active = physics.isBodyActive!(id),
              staged =
                !cfg.feeds.length &&
                !admitted.has(b.instanceId) &&
                owner.has(b.instanceId);
            return [
              id,
              {
                active,
                staged,
                pose: active
                  ? physics.readBody!(id)
                  : staged
                    ? {
                        position: b.position,
                        rotation: b.rotation,
                        velocity: [0, 0, 0],
                      }
                    : undefined,
              },
            ];
          }),
        );
        const working = [...engaged]
          .filter(([id, behavior]) => {
            const human = humans.get(id);
            if (human) return !!human.holding && !human.stopped;
            const a = arms.get(id);
            return (
              !!a &&
              ((behavior === "process_material" &&
                (!a.stopped || processing.get(id)!.phase === "process")) ||
                (behavior === "pick_and_place" && a.holding && !a.stopped))
            );
          })
          .map(([id]) => id)
          .sort();
        if (working.length > 1) {
          const k = working.join("+");
          overlap[k] = (overlap[k] ?? 0) + 1;
        }
        pending = [
          {
            key: "world/state",
            provider: "physics",
            runId,
            value: {
              bodies,
              records: [...records],
              overlap: { ...overlap },
              angle: table.measuredAngleDeg,
              occupancy: sectors.map((u) => u?.root ?? null),
              deliveredCount: units.filter((g) => g.delivered).length,
              tick: t,
            },
          },
          ...[...arms].map(([id, a]) => ({
            key: id + "/robot_state",
            provider: "physics",
            runId,
            value: { q: [...a.q], qdot: [...a.qdot], holding: a.holding },
          })),
        ];
      },
      drainObservations: () => pending.splice(0),
    };
    drivers.push(env);
    const [goal, parallel] = cfg.goal.all;
    providers.register("pipeline/complete", {
      evaluate: () =>
        !closing &&
        allClear() &&
        table.stopped &&
        sectors.every((u) => u === null) &&
        line.isStopped() &&
        [...feedDrivers.values()].every((f) => f.drive.isStopped()) &&
        readyAtPickup.size === 0 &&
        goal.feeds.length === cfg.feeds.length &&
        (!goal.feeds.length ||
          (() => {
            const first = goal.feeds.map((f) =>
              records.find(
                (e) =>
                  e.behavior === "transport_to_position" &&
                  e.station === f.pickup &&
                  e.material === goal.sets[0][f.part],
              ),
            );
            return (
              first.every((e) => e !== undefined) &&
              Math.max(...first.map((e) => e!.started)) <
                Math.min(...first.map((e) => e!.tick))
            );
          })()) &&
        goal.sets.length === units.length &&
        goal.sets.every((parts) => {
          const u = owner.get(parts[0]);
          const loads = records.filter(
            (e) =>
              e.device === goal.operator &&
              e.behavior === "carry_material" &&
              e.station === goal.assembly_station &&
              parts.includes(e.material!),
          );
          return (
            !!u &&
            u.delivered &&
            JSON.stringify(parts) === JSON.stringify(u.parts) &&
            parts.every((id) => deliveredBodies.has(id)) &&
            (goal.installation.length
              ? goal.installation.length === parts.length &&
                goal.installation.every((op) => {
                  const matches = records.filter(
                    (e) =>
                      e.device === op.actor &&
                      e.material === parts[op.part] &&
                      e.station === op.station &&
                      e.behavior ===
                        (humans.has(op.actor)
                          ? "carry_material"
                          : "pick_and_place"),
                  );
                  const feed = goal.feeds.find((f) => f.part === op.part);
                  const feedReceipts = records.filter(
                    (e) =>
                      e.behavior === "transport_to_position" &&
                      e.material === parts[op.part] &&
                      e.station === op.pickup &&
                      e.station === feed?.pickup &&
                      e.source === feed.source,
                  );
                  return (
                    matches.length === 1 &&
                    feedReceipts.length === 1 &&
                    feedReceipts[0].tick <= matches[0].started
                  );
                })
              : JSON.stringify(loads.map((e) => e.material)) ===
                JSON.stringify(parts)) &&
            goal.operations.every(
              (op) =>
                records.filter(
                  (e) =>
                    e.device === op.robot &&
                    e.station === op.station &&
                    e.material === parts[op.part] &&
                    e.tool === op.tool &&
                    e.point === op.point &&
                    e.behavior === "process_material" &&
                    e.dwellTicks! > 0,
                ).length === 1,
            ) &&
            records.filter(
              (e) =>
                e.device === goal.handler &&
                e.behavior === "pick_and_place" &&
                e.station === goal.unload_station &&
                e.members?.[0] === u.root,
            ).length === 1 &&
            records.filter(
              (e) =>
                e.behavior === "release_material" &&
                e.material === u.root &&
                e.station === goal.receiver,
            ).length === 1
          );
        }) &&
        Object.entries(overlap).some(
          ([k, t]) =>
            t > 0 &&
            parallel.participants.every((id) => k.split("+").includes(id)),
        ),
    });
    const scope: Record<string, unknown> = { task: c.task };
    for (const d of c.devices.values()) {
      scope[d.instance_id] = d.instance_id;
      for (const k of Object.keys(d.locations)) scope[k] = k;
    }
    const process = bindProcess(c.root, {
      actions,
      providers,
      scope,
      finalization: ["pipeline/complete"],
      readers: { subject_id: (args) => c.subjectIds.get(String(args[0]))! },
    });
    for (const drv of drivers) drv.beforePhysics(1 / 60, 0);
    physics.step(1 / 60);
    for (const drv of drivers) drv.afterPhysics(1 / 60, 0);
    signals.publishFeedback(
      drivers.flatMap((d) => [...d.drainSignals()]),
      0,
    );
    observations.publish(
      drivers.flatMap((d) => [...(d.drainObservations?.() ?? [])]),
      0,
    );
    return {
      compiled: c,
      program: new SceneRuntimeProgram(
        sceneId,
        runId,
        process,
        signals,
        physics,
        drivers,
        observations,
      ),
    };
  } catch (e) {
    physics.dispose();
    throw e;
  }
}
