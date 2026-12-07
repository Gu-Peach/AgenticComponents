import { Quaternion, Vector3 } from "three";
import type { ActionRequest } from "@/contracts/scheduler";
import type { CompiledSceneRuntime } from "@/contracts/scene-execution";
import type { BodyPose, Vec3 } from "@/contracts/physics";
import type { ObservationWrite } from "@/contracts/conditions";
import { getDeviceModule } from "@/devices/registry";
import { worldGraspFrame } from "@/domain/runtime/materialGraspFrames";
import { createJoltBackend } from "@/runtime/physics/jolt/JoltPhysicsBackend";
import type { DeviceActionPort } from "@/runtime/adapters/scene/DeviceActionPort";
import { ObservationRegistry } from "@/runtime/signals";
import { requestFields } from "./indexedFixtureBindings";
import { createObservedCellProgram } from "./createObservedCellProgram";

type Receipt = {
  request: string;
  device: string;
  behavior: string;
  started: number;
  tick: number;
  material?: string;
  source?: string;
  target?: string;
  members?: string[];
  point?: string;
  tool?: string;
  contact?: Vec3;
  dwellStart?: number;
  dwellEnd?: number;
  error_m?: number;
  angle_error_deg?: number;
};
export async function assembleConveyorAssembly(
  sceneId: string,
  runId: string,
  c: CompiledSceneRuntime,
) {
  const cfg = c.conveyorAssembly!,
    physics = await createJoltBackend(c.physics);
  try {
    const device = (id: string) => c.devices.get(id)!,
      body = (id: string) => c.bodyMap.get(id + "/body")!,
      pose = (id: string) => physics.readBody!(body(id).id);
    const root = body(cfg.root),
      part = body(cfg.member),
      line = cfg.line;
    const loc = (key: string) => device(key.split(".")[0]).locations[key];
    const robotModule = getDeviceModule("robot_arm"),
      arms = new Map(
        [...c.robots].map(([id, m]) => [
          id,
          robotModule.createArticulatedArm(
            m,
            m.model.tooling.approach_axis_local!,
            physics,
          ),
        ]),
      );
    const loader = arms.get(cfg.loader)!,
      allHome = () => [...arms.values()].every((a) => a.atHome && !a.holding);
    const stationary = (id: string) => {
      const p = pose(id);
      return (
        Math.hypot(...p.velocity) < 0.025 &&
        Math.hypot(...(p.angularVelocity ?? [])) < 0.08
      );
    };
    const point = (key: string, p: BodyPose) =>
      worldGraspFrame(cfg.frames, key, p, 0);
    const grasp = robotModule.createPickPlaceMotion(
      physics,
      body,
      (_id, key, p) => point(key, p),
    );
    const atRack = () =>
      stationary(cfg.member) &&
      physics.hasContactSupport!(part.id, cfg.rackBody) &&
      point(cfg.grasp, pose(cfg.member)).contact.distanceTo(
        new Vector3(...loc(cfg.rack).position),
      ) < 0.015;
    const atStation = (key: string) => {
      if (!physics.isBodyActive!(root.id)) return false;
      const p = pose(cfg.root);
      const origin = new Vector3(...cfg.referenceOffset)
        .applyQuaternion(new Quaternion(...p.rotation))
        .add(new Vector3(...p.position));
      return (
        stationary(cfg.root) &&
        physics.hasSupport(root.id, loc(key).support_device + "/surface") &&
        origin.distanceTo(new Vector3(...loc(key).position)) < 0.025
      );
    };
    const targetPose = (): BodyPose => {
      const p = pose(cfg.root),
        q = new Quaternion(...p.rotation);
      return {
        position: new Vector3(...cfg.fit.position)
          .applyQuaternion(q)
          .add(new Vector3(...p.position))
          .toArray(),
        rotation: q.multiply(new Quaternion(...cfg.fit.rotation)).toArray(),
        velocity: [0, 0, 0],
      };
    };
    const joined = () => physics.assemblyRoot!(part.id) === root.id;
    let tick = 0,
      closing = false,
      delivered = false,
      docked = false;
    const records: Receipt[] = [],
      completed = new Set<string>(),
      starts = new Map<string, number>();
    const welded = new Set<string>();
    const record = (r: ActionRequest, extra: Partial<Receipt> = {}) => {
      if (completed.has(r.requestId)) throw new Error("重复工步回执");
      completed.add(r.requestId);
      records.push({
        request: r.requestId,
        device: r.device,
        behavior: r.behavior,
        started: starts.get(r.requestId)!,
        tick,
        ...extra,
      });
    };
    const belt = getDeviceModule("conveyor").createSceneDriver(
      {
        sceneId,
        runId,
        leader: line,
        drives: cfg.lineMembers.map((id) => ({
          device: id,
          surfaceId: id + "/surface",
          flow: (
            device(id).contract.type_specific_contract as {
              surface: { flow_axis: Vec3 };
            }
          ).surface.flow_axis,
        })),
        subjects: new Map([
          [
            c.subjectIds.get(cfg.root)!,
            {
              id: cfg.root,
              bodyId: root.id,
              referenceOffset: cfg.referenceOffset,
            },
          ],
        ]),
        targets: [cfg.dock, cfg.exit].map((key, i) => ({
          id: key,
          index: i + 1,
          position: loc(key).position,
          supportIds: [loc(key).support_device + "/surface"],
        })),
        maxSpeed: Number(device(line).parameters.speed_mps),
        acceleration:
          Number(device(line).parameters.speed_mps) /
          Number(device(line).parameters.accel_time_s),
        deceleration:
          Number(device(line).parameters.speed_mps) /
          Number(device(line).parameters.decel_time_s),
        speedTolerance: 0.012,
        positionTolerance: 0.009,
        verticalTolerance: 0.02,
        settleTicks: 4,
        releasePermissionPort: "release_waiting_material",
        onSucceeded: (r) => {
          const target = String(r.arguments.target ?? cfg.exit);
          if (target === cfg.dock) docked = true;
          record(r, {
            material: cfg.root,
            target,
            ...(joined() ? { members: [cfg.root, cfg.member] } : {}),
          });
        },
      },
      physics,
      (_subject, target) => {
        if (
          closing ||
          target.id !== cfg.exit ||
          !joined() ||
          welded.size !== cfg.operations.length ||
          !allHome() ||
          !atStation(cfg.exit)
        )
          return false;
        physics.deactivateBodies!([root.id]);
        delivered = true;
        return true;
      },
    );
    const loading = robotModule.createJobDriver(
      cfg.loader,
      sceneId,
      runId,
      ["pick_and_place", "move_to_pose"],
      (r) => {
        const f = requestFields(r);
        if (r.behavior === "move_to_pose")
          return grasp.home(loader, device(cfg.loader).locations[f.target]);
        const target = targetPose();
        return grasp.prepare(
          loader,
          cfg.member,
          { kind: "pick", frame: f.grasp, sourceReady: atRack },
          {
            kind: "support",
            pose: target,
            placed: () => {
              const p = pose(cfg.member),
                desired = targetPose();
              return (
                docked &&
                atStation(cfg.dock) &&
                !physics.hasGraspForBody!(part.id) &&
                physics.hasContactSupport!(part.id, root.id) &&
                stationary(cfg.member) &&
                new Vector3(...p.position).distanceTo(
                  new Vector3(...desired.position),
                ) < 0.014 &&
                new Quaternion(...p.rotation).angleTo(
                  new Quaternion(...desired.rotation),
                ) < 0.05
              );
            },
            commit: () => physics.snapAssembly!(root.id, part.id),
          },
        );
      },
      () => loader.stopped,
      () => loader.holding,
      "start_pick",
      (r) => {
        const f = requestFields(r);
        record(r, {
          material: f.material,
          source: f.source,
          target: f.target,
          ...(r.behavior === "pick_and_place"
            ? { members: [cfg.root, cfg.member] }
            : {}),
        });
      },
    );
    const workReady = () =>
      !closing && docked && joined() && loader.atHome && atStation(cfg.dock);
    const processors = cfg.operations.map((op) => {
      const arm = arms.get(op.robot)!,
        params = device(op.robot).parameters;
      const motion = robotModule.createProcessingMotion(
        arm,
        Number(params.process_time_s),
        Number(params.process_position_tolerance_m),
        Number(params.process_angle_tolerance_deg),
      );
      const contact = () => {
        const p = pose(cfg.member),
          q = new Quaternion(...p.rotation);
        return {
          position: new Vector3(...op.offset)
            .applyQuaternion(q)
            .add(new Vector3(...p.position)),
          outward: new Vector3(...op.outward).applyQuaternion(q),
        };
      };
      return robotModule.createJobDriver(
        op.robot,
        sceneId,
        runId,
        ["process_material"],
        (r) =>
          motion.job(contact, workReady, (_t, e) => {
            welded.add(op.point);
            record(r, {
              material: cfg.member,
              target: cfg.dock,
              tool: op.tool,
              point: op.point,
              contact: contact().position.toArray(),
              dwellStart: e.startTick,
              dwellEnd: e.endTick,
              error_m: e.maxPositionError,
              angle_error_deg: e.maxAngleErrorDeg,
            });
          }),
        () => arm.stopped,
        () => arm.holding,
        "start_process",
      );
    });
    const drives: DeviceActionPort[] = [belt, loading, ...processors];
    for (const drive of drives) {
      const submit = drive.submit.bind(drive);
      drive.submit = (r) => {
        submit(r);
        starts.set(r.requestId, tick);
        if (r.device === line && r.arguments.target === cfg.exit)
          docked = false;
      };
    }
    function ready(r: ActionRequest) {
      if (closing || delivered) return false;
      if (r.device === line) {
        if (r.arguments.subject_id !== c.subjectIds.get(cfg.root)) return false;
        if (r.arguments.target === cfg.dock)
          return !docked && !joined() && allHome() && atStation(cfg.entry);
        if (!joined() || !allHome() || welded.size !== cfg.operations.length)
          return false;
        return r.behavior === "release_material"
          ? belt.completedAt(cfg.root, cfg.exit) && atStation(cfg.exit)
          : r.arguments.target === cfg.exit && docked && atStation(cfg.dock);
      }
      const f = requestFields(r);
      if (r.device === cfg.loader) {
        if (r.behavior === "move_to_pose")
          return joined() && f.target === cfg.loader + ".home";
        return (
          docked &&
          atStation(cfg.dock) &&
          !joined() &&
          atRack() &&
          f.material === cfg.member &&
          f.source === cfg.rack &&
          f.target === cfg.dock &&
          f.grasp === cfg.grasp
        );
      }
      return (
        workReady() &&
        !welded.has(f.process) &&
        f.material === cfg.member &&
        f.station === cfg.dock &&
        cfg.operations.some(
          (op) =>
            op.robot === r.device &&
            op.point === f.process &&
            op.tool === f.tool,
        )
      );
    }
    const definitions = [
      { key: "world/state", provider: "physics" },
      ...[...arms.keys()].map((id) => ({
        key: id + "/robot_state",
        provider: "physics",
      })),
      ...["loads", "transport"].map((k) => ({
        key: line + "/" + k,
        provider: "adapter:" + line,
      })),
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
    drives.unshift({
      id: "@conveyor-assembly",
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
        loader.stop();
      },
      isStopped: () => [...arms.values()].every((a) => a.stopped),
      beforePhysics(dt, t) {
        tick = t;
        loader.step(dt);
      },
      afterPhysics(_dt, t) {
        const bodies = Object.fromEntries(
          c.visualBodies.map((b) => {
            const active = physics.isBodyActive!(b.bodyId);
            return [
              b.bodyId,
              {
                active,
                pose: active ? physics.readBody!(b.bodyId) : undefined,
              },
            ];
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
              joined: joined(),
              docked,
              delivered,
              records: [...records],
            },
          },
          ...[...arms].map(([id, a]) => ({
            key: id + "/robot_state",
            provider: "physics",
            runId,
            value: {
              q: [...a.q],
              qdot: [...a.qdot],
              tcp: a.pose,
              holding: a.holding,
            },
          })),
        ];
      },
      drainObservations: () => pending.splice(0),
    });
    function goalReached() {
      const goal = cfg.goal.all[0],
        mount = records.find(
          (r) =>
            r.device === goal.loader &&
            r.behavior === "pick_and_place" &&
            r.material === goal.member &&
            r.target === goal.station,
        );
      const proofs = goal.operations.map((o) =>
        records.find(
          (r) =>
            r.device === o.robot &&
            r.point === o.point &&
            r.tool === o.tool &&
            r.material === goal.member &&
            r.target === goal.station &&
            r.behavior === "process_material",
        ),
      );
      const departure = records.find(
        (r) =>
          r.behavior === "transport_to_position" && r.target === goal.receiver,
      );
      if (
        !mount ||
        !departure ||
        proofs.some(
          (r) => !r || r.started < mount.tick || r.tick > departure.started,
        )
      )
        return false;
      return (
        !closing &&
        delivered &&
        joined() &&
        allHome() &&
        drives.every((d) => d.isStopped()) &&
        Math.max(...proofs.map((r) => r!.dwellStart!)) <=
          Math.min(...proofs.map((r) => r!.dwellEnd!)) &&
        records.some(
          (r) =>
            r.behavior === "release_material" &&
            r.material === goal.root &&
            r.target === goal.receiver &&
            r.members?.includes(goal.member),
        )
      );
    }
    return createObservedCellProgram({
      sceneId,
      runId,
      compiled: c,
      physics,
      drives,
      observations,
      ready,
      completed,
      sustaining: () => !closing,
      goalKey: "assembly-line/delivered",
      goalReached,
    });
  } catch (e) {
    physics.dispose();
    throw e;
  }
}
