import { Quaternion, Vector3 } from "three";
import type { ActionRequest } from "@/contracts/scheduler";
import type { BodyPose, Vec3 } from "@/contracts/physics";
import type { CompiledSceneRuntime } from "@/contracts/scene-execution";
import type { ObservationWrite } from "@/contracts/conditions";
import { getDeviceModule } from "@/devices/registry";
import {
  sceneGraspFrames,
  worldGraspFrame,
} from "@/domain/runtime/materialGraspFrames";
import type { DeviceActionPort } from "@/runtime/adapters/scene/DeviceActionPort";
import { createObservedCellProgram } from "./createObservedCellProgram";
import { createJoltBackend } from "@/runtime/physics/jolt/JoltPhysicsBackend";
import { ObservationRegistry } from "@/runtime/signals";
import { requestFields } from "./indexedFixtureBindings";

type Phase =
  | "pending"
  | "travelling"
  | "presented"
  | "loading"
  | "seated"
  | "finished"
  | "unloading"
  | "outfeed"
  | "delivered";
type Receipt = {
  request: string;
  device: string;
  behavior: string;
  started: number;
  tick: number;
  material?: string;
  source?: string;
  target?: string;
  position?: Vec3;
};
export async function assembleMachineTending(
  sceneId: string,
  runId: string,
  c: CompiledSceneRuntime,
) {
  const cfg = c.machineTending!,
    physics = await createJoltBackend(c.physics);
  try {
    const device = (id: string) => c.devices.get(id)!,
      body = (id: string) => c.bodyMap.get(id + "/body")!,
      pose = (id: string) => physics.readBody!(body(id).id);
    const param = (id: string, k: string) => Number(device(id).parameters[k]),
      pos = (key: string) =>
        new Vector3(...device(key.split(".")[0]).locations[key].position);
    const parts = cfg.jobs.map((job, index) => ({
        ...job,
        index,
        phase: "pending" as Phase,
        finishedAt: -1,
      })),
      byId = new Map(parts.map((p) => [p.material, p]));
    const indexed = new Map(
      [...c.subjectIds].map(([id, i]) => [i, byId.get(id)!]),
    );
    const station = (id: string) => cfg.stations.get(id)!;
    const rawAt = (m: string) =>
      parts.find(
        (p) =>
          p.machine === m && (p.phase === "seated" || p.phase === "finished"),
      );
    const waiting = () =>
      parts
        .filter((p) => p.phase === "finished")
        .sort((a, b) => a.finishedAt - b.finishedAt || a.index - b.index);
    const nextBlank = () =>
      parts.find((p) =>
        ["pending", "travelling", "presented"].includes(p.phase),
      );
    const robot = getDeviceModule("robot_arm"),
      base = c.robots.get(cfg.robot)!,
      arm = robot.createArticulatedArm(
        base,
        base.model.tooling.approach_axis_local!,
        physics,
      );
    const frames = new Map(
      parts.map((p) => [p.material, sceneGraspFrames(device(p.material))]),
    );
    const grasp = (id: string, frame: string, where: BodyPose) =>
      worldGraspFrame(frames.get(id)!, frame, where, 0);
    const transfer = robot.createPickPlaceMotion(physics, body, grasp);
    const steady = (id: string) => {
      const p = pose(id);
      return (
        Math.hypot(...p.velocity) < 0.027 &&
        Math.hypot(...(p.angularVelocity ?? [])) < 0.12
      );
    };
    const beltPose = (id: string, key: string): BodyPose => ({
      position: pos(key)
        .add(new Vector3(0, body(id).size[1] / 2, 0))
        .toArray(),
      rotation: [0, 0, 0, 1],
      velocity: [0, 0, 0],
    });
    const atBelt = (id: string, key: string) =>
      physics.isBodyActive!(body(id).id) &&
      steady(id) &&
      physics.hasContactSupport!(body(id).id, key.split(".")[0] + "/surface") &&
      new Vector3(...pose(id).position).distanceTo(
        new Vector3(...beltPose(id, key).position),
      ) < 0.022;
    const clamped = (id: string, m: string) => {
      const f = station(m),
        p = pose(id);
      return (
        physics.isCarriedBy!(body(id).id, f.chuck.id) &&
        new Vector3(...f.center).distanceTo(new Vector3(...p.position)) <
          0.012 &&
        new Vector3(0, 1, 0)
          .applyQuaternion(new Quaternion(...p.rotation))
          .dot(new Vector3(...f.axis)) > 0.998
      );
    };
    const clear = (id: string, m: string) =>
      grasp(id, "grip", pose(id)).contact.distanceTo(
        new Vector3(...arm.pose.position),
      ) >= station(m).clearance;
    const outputFree = () => !parts.some((p) => p.phase === "outfeed");
    let tick = 0,
      closing = false,
      nextAdmissionTick = 0,
      overlapTicks = 0;
    const delivered: string[] = [];
    const admissions: { material: string; tick: number }[] = [],
      records: Receipt[] = [],
      starts = new Map<string, number>(),
      completed = new Set<string>();
    const record = (r: ActionRequest, extra: Partial<Receipt> = {}) => {
      if (completed.has(r.requestId))
        throw new Error("重复上下料回执 " + r.requestId);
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
    const supply = getDeviceModule("material_source_station").createSupply(
      physics,
    );
    function admit() {
      if (closing || tick < nextAdmissionTick) return;
      const p = parts.find((p) => p.phase === "pending");
      if (!p) return;
      const onLine = parts.filter(
        (p) => p.phase === "travelling" || p.phase === "presented",
      );
      const origin = body(p.material).position;
      if (
        onLine.length >= param(cfg.infeed, "capacity") ||
        onLine.some(
          (p) =>
            new Vector3(...pose(p.material).position).distanceTo(
              new Vector3(...origin),
            ) < cfg.source_pitch_m,
        )
      )
        return;
      supply.presentAtRest([body(p.material)]);
      p.phase = "travelling";
      admissions.push({ material: p.material, tick });
      nextAdmissionTick =
        tick + Math.ceil(param(cfg.source, "cycle_time_s") * 60);
    }
    function conveyor(id: string, endpoint: string) {
      const infeed = id === cfg.infeed,
        surface = id + "/surface",
        speed = param(id, "speed_mps");
      return getDeviceModule("conveyor").createSceneDriver(
        {
          sceneId,
          runId,
          leader: id,
          drives: [
            {
              device: id,
              surfaceId: surface,
              flow: c.physics.surfaces!.find((s) => s.id === surface)!
                .direction,
            },
          ],
          subjects: new Map(
            [...indexed].map(([i, p]) => [
              i,
              {
                id: p.material,
                bodyId: body(p.material).id,
                referenceOffset: [0, 0, 0] as Vec3,
              },
            ]),
          ),
          targets: [
            {
              id: endpoint,
              index: 1,
              position: pos(endpoint).toArray(),
              supportIds: [surface],
              heightMode: "preserve_supported",
            },
          ],
          maxSpeed: speed,
          acceleration: speed / param(id, "accel_time_s"),
          deceleration: speed / param(id, "decel_time_s"),
          speedTolerance: 0.012,
          positionTolerance: 0.008,
          verticalTolerance: 0.02,
          settleTicks: 4,
          releasePermissionPort: "release_waiting_material",
          onSucceeded: (r) => {
            const p = indexed.get(Number(r.arguments.subject_id))!;
            if (infeed) {
              if (!atBelt(p.material, endpoint))
                throw new Error("毛坯未在取料位停稳");
              p.phase = "presented";
            }
            record(r, {
              material: p.material,
              target: endpoint,
              ...(r.behavior === "release_material"
                ? {}
                : { position: pose(p.material).position }),
            });
          },
        },
        physics,
        infeed
          ? undefined
          : (subject, target) => {
              const p = byId.get(subject.id)!;
              if (
                closing ||
                p.phase !== "outfeed" ||
                p.finishedAt < 0 ||
                target.id !== cfg.exit ||
                !atBelt(p.material, cfg.exit)
              )
                return false;
              physics.deactivateBodies!([body(p.material).id]);
              p.phase = "delivered";
              delivered.push(p.material);
              return true;
            },
      );
    }
    const input = conveyor(cfg.infeed, cfg.pickup),
      output = conveyor(cfg.outfeed, cfg.exit);
    const machineModule = getDeviceModule("machine_tool"),
      running = new Map<
        string,
        { material: string; request: ActionRequest; elapsed: number }
      >();
    const machines = [...cfg.stations.values()].map((f) => {
      const work = machineModule.createWorkpoint(
        (id) =>
          byId.get(id)?.phase === "seated" &&
          clamped(id, f.id) &&
          clear(id, f.id),
      );
      return machineModule.createDriver(
        f.id,
        sceneId,
        runId,
        f.cycleTicks,
        (r) => indexed.get(Number(r.arguments.subject_id))!.material,
        {
          ready: (id) => work.ready(id),
          finish(id, request, t) {
            const cycle = running.get(f.id);
            if (cycle?.request.requestId !== request || cycle.material !== id)
              throw new Error("主轴回执与加工请求不符");
            work.finish(id, request, t);
            const p = byId.get(id)!;
            p.phase = "finished";
            p.finishedAt = t;
            running.delete(f.id);
            record(cycle.request, {
              material: id,
              target: f.key,
              position: pose(id).position,
            });
          },
        },
      );
    });
    const robotDriver = robot.createJobDriver(
      cfg.robot,
      sceneId,
      runId,
      ["pick_and_place", "move_to_pose"],
      (r) => {
        const f = requestFields(r);
        if (r.behavior === "move_to_pose")
          return transfer.home(arm, device(cfg.robot).locations[f.target]);
        const p = byId.get(f.material)!,
          lathe = station(p.machine),
          load = f.source === cfg.pickup;
        if (
          f.grasp !== "grip" ||
          (load
            ? f.target !== lathe.key
            : f.source !== lathe.key || f.target !== cfg.deposit)
        )
          throw new Error("机械臂端点与车床工位不符");
        const job = transfer.prepare(
          arm,
          p.material,
          {
            kind: "pick",
            frame: f.grasp,
            ...(load ? {} : { withdrawAxis: lathe.axis }),
            sourceReady: () =>
              load
                ? p.phase === "presented" && atBelt(p.material, cfg.pickup)
                : p.phase === "finished" && clamped(p.material, p.machine),
          },
          load
            ? {
                kind: "fixture",
                bodyId: lathe.chuck.id,
                outward: lathe.axis,
                pose: {
                  position: lathe.center,
                  rotation: lathe.rotation,
                  velocity: [0, 0, 0],
                },
                placed: () =>
                  clamped(p.material, p.machine) && steady(p.material),
                commit: () => {
                  p.phase = "seated";
                },
              }
            : {
                kind: "support",
                pose: beltPose(p.material, cfg.deposit),
                receiverReady: outputFree,
                placed: () => atBelt(p.material, cfg.deposit),
                commit: () => {
                  p.phase = "outfeed";
                },
              },
        );
        return job;
      },
      () => arm.stopped,
      () => arm.holding,
      () => "start_pick",
      (r) => {
        const f = requestFields(r);
        record(r, {
          material: f.material,
          source: f.source,
          target: f.target,
          ...(f.material ? { position: pose(f.material).position } : {}),
        });
      },
    );
    const drives: DeviceActionPort[] = [
      input,
      output,
      robotDriver,
      ...machines,
    ];
    for (const drive of drives) {
      const submit = drive.submit.bind(drive);
      drive.submit = (r) => {
        submit(r);
        starts.set(r.requestId, tick);
        if (cfg.stations.has(drive.id))
          running.set(drive.id, {
            request: r,
            material: indexed.get(Number(r.arguments.subject_id))!.material,
            elapsed: 0,
          });
      };
    }
    function ready(r: ActionRequest) {
      if (closing) return false;
      const p = indexed.get(Number(r.arguments.subject_id));
      if (r.device === cfg.infeed) {
        if (
          !p ||
          p.phase !== "travelling" ||
          !physics.hasSupport(body(p.material).id, cfg.infeed + "/surface") ||
          !steady(p.material)
        )
          return false;
        const previous = parts[p.index - 1];
        return (
          !previous ||
          !["travelling", "presented", "loading"].includes(previous.phase) ||
          (arm.held === previous.material &&
            pose(previous.material).position[1] >
              beltPose(previous.material, cfg.pickup).position[1] + 0.04)
        );
      }
      if (r.device === cfg.outfeed)
        return (
          !!p &&
          p.phase === "outfeed" &&
          (r.behavior === "release_material"
            ? output.completedAt(p.material, cfg.exit)
            : atBelt(p.material, cfg.deposit))
        );
      if (cfg.stations.has(r.device))
        return (
          !!p &&
          p.machine === r.device &&
          p.phase === "seated" &&
          clamped(p.material, r.device) &&
          clear(p.material, r.device)
        );
      const f = requestFields(r);
      if (r.behavior === "move_to_pose")
        return f.target === cfg.robot + ".home" && !arm.holding;
      const part = byId.get(f.material);
      if (!part || arm.holding) return false;
      const lathe = station(part.machine);
      if (f.source === cfg.pickup)
        return (
          !waiting().length &&
          nextBlank() === part &&
          part.phase === "presented" &&
          f.target === lathe.key &&
          !rawAt(part.machine) &&
          atBelt(part.material, cfg.pickup)
        );
      return (
        f.source === lathe.key &&
        f.target === cfg.deposit &&
        waiting()[0] === part &&
        clamped(part.material, lathe.id)
      );
    }
    const definitions = [
      { key: "world/state", provider: "physics" },
      { key: cfg.robot + "/robot_state", provider: "physics" },
      ...[cfg.infeed, cfg.outfeed].flatMap((id) =>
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
      id: "@machine-tending",
      supports: () => false,
      prepare() {
        throw new Error("环境不接受动作");
      },
      submit() {},
      cancel() {},
      prepareStop: () => [],
      prepareCancel: () => [],
      drainSignals: () => [],
      drainFeedback: () => [],
      dispose() {},
      requestStop() {
        closing = true;
        arm.stop();
      },
      isStopped: () =>
        arm.stopped &&
        [...cfg.stations.values()].every(
          (f) =>
            Math.hypot(
              ...(physics.readBody!(f.chuck.id).angularVelocity ?? []),
            ) < 0.01,
        ),
      beforePhysics(dt, t) {
        tick = t;
        admit();
        arm.step(dt);
        for (const f of cfg.stations.values()) {
          const cycle = running.get(f.id);
          let angle = 0;
          if (cycle) {
            if (!closing) cycle.elapsed++;
            const fraction = Math.min(1, cycle.elapsed / f.cycleTicks);
            // Start and finish the turn at zero angular speed.
            const phase = 2 * Math.PI * fraction;
            angle = f.turns * (phase - Math.sin(phase));
          }
          physics.moveKinematicBody!(
            f.chuck.id,
            {
              position: f.chuck.position,
              rotation: new Quaternion()
                .setFromAxisAngle(new Vector3(...f.axis), angle)
                .toArray(),
              velocity: [0, 0, 0],
            },
            dt,
          );
        }
      },
      afterPhysics(_dt, t) {
        if (
          !closing &&
          [...running].filter(
            ([m, cycle]) =>
              clamped(cycle.material, m) &&
              Math.hypot(
                ...(physics.readBody!(station(m).chuck.id).angularVelocity ??
                  []),
              ) > 0.02,
          ).length > 1
        )
          overlapTicks++;
        if (arm.held && arm.holding) {
          const held = byId.get(arm.held)!;
          if (held.phase === "presented") held.phase = "loading";
          else if (held.phase === "finished") held.phase = "unloading";
        }
        const bodies = Object.fromEntries(
          c.visualBodies.map((b) => {
            const active = physics.isBodyActive!(b.bodyId),
              p = byId.get(b.instanceId);
            return [
              b.bodyId,
              {
                active,
                pose: active ? physics.readBody!(b.bodyId) : undefined,
                ...(p
                  ? { materialState: p.finishedAt >= 0 ? "finished" : "raw" }
                  : {}),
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
              records: [...records],
              admissions: [...admissions],
              overlapTicks,
              occupied: Object.fromEntries(
                cfg.dispatch_order.map((id) => [
                  id,
                  rawAt(id)?.material ?? null,
                ]),
              ),
              running: closing ? [] : [...running.keys()],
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
              tcp: arm.pose,
              holding: arm.holding,
            },
          },
        ];
      },
      drainObservations: () => pending.splice(0),
    };
    drives.unshift(environment);
    const goalReached = () => {
      if (
        closing ||
        !arm.atHome ||
        overlapTicks === 0 ||
        running.size ||
        !drives.every((d) => d.isStopped())
      )
        return false;
      const target = cfg.goal.all[0],
        loads = records.filter(
          (r) => r.device === target.robot && r.source === cfg.pickup,
        );
      const transfers = records.filter(
        (r) => r.behavior === "pick_and_place" && r.device === target.robot,
      );
      return (
        loads.length === parts.length &&
        delivered.length === parts.length &&
        admissions.length === parts.length &&
        cfg.goal.expected.material_ids.every((id, i) => {
          const mc = target.stations[i % target.stations.length],
            s = station(mc);
          const events = records.filter((r) => r.material === id);
          const work = events.find(
            (r) => r.behavior === "machine_material" && r.device === mc,
          );
          const unload = transfers.find(
            (r) => r.material === id && r.source === s.key,
          );
          if (!work || !unload || unload.started < work.tick) return false;
          // A running transfer can finish. At the next dispatch, serve the oldest
          // completed part before any new blank.
          const earlier = transfers.filter((r) => r.started < unload.started);
          const available = Math.max(work.tick, ...earlier.map((r) => r.tick));
          if (
            unload.started - available > 2 ||
            earlier.some(
              (r) =>
                r.started >= work.tick &&
                (r.source === cfg.pickup ||
                  byId.get(r.material!)!.finishedAt > work.tick),
            )
          )
            return false;
          return (
            parts[i].phase === "delivered" &&
            !physics.isBodyActive!(body(id).id) &&
            loads[i].material === id &&
            loads[i].target === s.key &&
            events.filter(
              (r) => r.device === mc && r.behavior === "machine_material",
            ).length === 1 &&
            events.filter(
              (r) =>
                r.device === target.robot &&
                r.source === s.key &&
                r.target === cfg.deposit,
            ).length === 1 &&
            events.filter(
              (r) =>
                r.behavior === "release_material" &&
                r.target === target.receiver,
            ).length === 1
          );
        })
      );
    };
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
      goalKey: "machine-tending/delivered",
      goalReached,
      deadlines: { preconditions: Math.ceil(cfg.queue_wait_s * 60) },
    });
  } catch (e) {
    physics.dispose();
    throw e;
  }
}
