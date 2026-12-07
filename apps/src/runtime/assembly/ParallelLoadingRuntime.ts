import { Quaternion, Vector3 } from "three";
import type { ActionRequest } from "@/contracts/scheduler";
import type { CompiledSceneRuntime } from "@/contracts/scene-execution";
import type { RuntimeBody, Vec3, Quat } from "@/contracts/physics";
import type { ObservationWrite } from "@/contracts/conditions";
import { getDeviceModule } from "@/devices/registry";
import {
  sceneGraspFrames,
  worldGraspFrame,
} from "@/domain/runtime/materialGraspFrames";
import { createJoltBackend } from "@/runtime/physics/jolt/JoltPhysicsBackend";
import { JointTrajectory } from "@/runtime/mechanisms/JointTrajectory";
import { LinearAxisTrajectory } from "@/runtime/mechanisms/LinearAxisTrajectory";
import {
  WarehouseActionAdapter,
  type WarehouseJob,
} from "@/runtime/adapters/scene/WarehouseActionAdapter";
import type { DeviceActionPort } from "@/runtime/adapters/scene/DeviceActionPort";
import { ObservationRegistry } from "@/runtime/signals";
import { createObservedCellProgram } from "./createObservedCellProgram";
import { requestFields } from "./indexedFixtureBindings";

type Receipt = {
  request: string;
  device: string;
  behavior: string;
  started: number;
  tick: number;
  subject?: string;
  source?: string;
  target?: string;
  members?: string[];
  position?: Vec3;
};
type Station =
  "supply" | "in_shuttle" | "loading" | "out_shuttle" | "parking" | "parked";
type Frame = { position: Vec3; rotation: Quat };
const q0: Quat = [0, 0, 0, 1],
  v = (p: Vec3) => new Vector3(...p);
const point = (position: Vec3, rotation: Quat = q0): Frame => ({
  position,
  rotation,
});
export async function assembleParallelLoading(
  sceneId: string,
  runId: string,
  c: CompiledSceneRuntime,
) {
  const cfg = c.parallelLoading!,
    physics = await createJoltBackend(c.physics);
  try {
    const device = (id: string) => c.devices.get(id)!,
      body = (id: string) => c.bodyMap.get(id + "/body")!,
      read = (b: RuntimeBody) => physics.readBody!(b.id);
    const loc = (key: string) =>
      device(key.split(".")[0]).locations[key].position;
    const param = (id: string, key: string) =>
      Number(device(id).parameters[key]);
    const move = (b: RuntimeBody, frame: Frame, dt: number) =>
      physics.moveKinematicBody!(b.id, { ...frame, velocity: [0, 0, 0] }, dt);
    const still = (b: RuntimeBody, tol = 0.018) => {
      const p = read(b);
      return (
        Math.hypot(...p.velocity) < tol &&
        Math.hypot(...(p.angularVelocity ?? [])) < 0.065
      );
    };
    const near = (a: Vec3, b: Vec3, tol = 0.012) => v(a).distanceTo(v(b)) < tol;
    const pallets = cfg.pallets.map((p, i) => ({
      ...p,
      index: i,
      lane: cfg.lanes[i % 2],
      stage: "supply" as Station,
      contents: [] as string[],
      guide: cfg.guides.get(p.id)!,
    }));
    type Pallet = (typeof pallets)[number];
    const byPallet = new Map(pallets.map((p) => [p.id, p])),
      ids = new Map([...c.subjectIds].map(([k, i]) => [i, k]));
    const subject = (r: ActionRequest) =>
      ids.get(Number(r.arguments.subject_id));
    const palletFor = (box: string) =>
      byPallet.get(cfg.slots.get(box)!.pallet)!;
    const origin = (p: Pallet) => {
      const frame = read(body(p.id));
      return v(cfg.offsets.get(p.id)!)
        .applyQuaternion(new Quaternion(...frame.rotation))
        .negate()
        .add(v(frame.position))
        .toArray();
    };
    const moduleArm = getDeviceModule("robot_arm"),
      arms = new Map(
        cfg.lanes.map((l) => {
          const m = c.robots.get(l.robot)!;
          return [
            l.robot,
            moduleArm.createParallelogramArm(
              m,
              m.model.tooling.approach_axis_local!,
              physics,
            ),
          ] as const;
        }),
      );
    const armsHome = () =>
      [...arms.values()].every((a) => a.atHome && !a.holding);
    const supply = getDeviceModule("material_source_station").createSupply(
        physics,
      ),
      placed = new Set<string>(),
      presented = new Set<string>(),
      captures: { id: string; robot: string; tick: number }[] = [];
    const captured = new Set<string>(),
      parked: string[] = [],
      completed = new Set<string>(),
      starts = new Map<string, number>(),
      records: Receipt[] = [];
    let tick = 0,
      closing = false,
      admitted = 0,
      nextBoxTick = 0,
      overlap = 0;
    const receipt = (r: ActionRequest, extra: Partial<Receipt> = {}) => {
      if (completed.has(r.requestId)) throw new Error("重复装载回执");
      completed.add(r.requestId);
      records.push({
        request: r.requestId,
        started: starts.get(r.requestId)!,
        tick,
        device: r.device,
        behavior: r.behavior,
        ...extra,
      });
    };
    const pairOverlap = Array<number>(pallets.length / 2).fill(0);
    const shuttles = [cfg.input, cfg.output].map((model) => {
      const axis = new LinearAxisTrajectory(
        0,
        param(model.id, "travel_speed_mps"),
        param(model.id, "travel_accel_mps2"),
        model.limits,
      );
      const rest = model.body.position,
        actual = () => read(model.body).position[0] - rest[0];
      const at = (key: string) =>
        axis.settled &&
        Math.abs(actual() - model.targets.get(key)!) < 0.002 &&
        still(model.body);
      return {
        ...model,
        rest,
        axis,
        actual,
        at,
        holder: null as Pallet | null,
      };
    });
    const [input, output] = shuttles;
    const railDrives = shuttles.map((s) =>
      getDeviceModule("linear_rail").createDriver(sceneId, runId, {
        id: s.id,
        drive: s.axis,
        namedTarget: (k) => s.targets.get(k) ?? NaN,
        actual: s.actual,
        move: (t) => s.axis.command(t),
        cancel: () => s.axis.stop(),
        stopped: () => s.axis.settled && still(s.body),
        at: (t) =>
          s.axis.settled &&
          Math.abs(s.axis.velocity) < 1e-6 &&
          Math.abs(s.actual() - t) < 0.002 &&
          still(s.body),
      }),
    );
    railDrives.forEach((drive, i) => {
      const drain = drive.drainFeedback.bind(drive),
        shuttle = shuttles[i];
      drive.drainFeedback = () => {
        const feedback = drain();
        for (const f of feedback)
          if (f.status === "succeeded" && drive.request)
            receipt(drive.request, {
              subject: shuttle.holder?.id,
              target: String(drive.request.arguments.target),
              position: read(shuttle.body).position,
            });
        return feedback;
      };
    });
    // The guide follows a loaded shuttle even while the shuttle owns the pallet.
    // Switch ownership at a stopped common point without changing the pallet pose.
    function exchange(p: Pallet, from: RuntimeBody, to: RuntimeBody) {
      if (
        !physics.isCarriedBy!(body(p.id).id, from.id) ||
        !near(read(from).position, read(to).position, 0.012) ||
        !still(body(p.id))
      )
        throw new Error("滑轨与托盘交接未对齐 " + p.id);
      physics.releaseLoad!(from.id, body(p.id).id);
      try {
        physics.bindLoad!(to.id, body(p.id).id);
      } catch (e) {
        physics.bindLoad!(from.id, body(p.id).id);
        throw e;
      }
    }
    function loadPallet(p: Pallet) {
      if (physics.isBodyActive!(body(p.id).id)) return;
      supply.presentAtRest([body(p.id)]);
      physics.bindLoad!(p.guide.id, body(p.id).id);
    }
    const allSix = (p: Pallet) =>
      p.contents.length === p.items.length &&
      p.items.every(
        (i) =>
          placed.has(i.material) &&
          physics.isCarriedBy!(body(i.material).id, body(p.id).id),
      );
    const slot = (box: string) => {
      const s = cfg.slots.get(box)!;
      return getDeviceModule("workpiece").carrierPlacement(
        c,
        physics,
        s.pallet,
        s.target,
        body(box).size[1],
      );
    };
    const fitted = (id: string) => {
      const dest = slot(id),
        p = read(body(id));
      return (
        near(p.position, dest.center, 0.028) &&
        new Quaternion(...p.rotation).angleTo(dest.rotation) < 0.055
      );
    };
    const parkTarget = (p: Pallet) => cfg.parking_points[p.index];
    function outletPath(p: Pallet): Frame[] {
      const section = cfg.exit_geometry,
        start = section.ramp_start,
        top = section.bend_start,
        center = section.bend_center,
        end = section.bend_end;
      const grade = Math.atan2(top[1] - start[1], start[2] - top[2]),
        slope = new Quaternion()
          .setFromAxisAngle(new Vector3(1, 0, 0), grade)
          .toArray();
      const path = [
        point(start),
        point(v(start).lerp(v(top), 0.15).toArray(), slope),
        point(v(start).lerp(v(top), 0.85).toArray(), slope),
        point(top),
      ];
      const radius = center[0] - top[0];
      for (let i = 1; i <= 24; i++) {
        const a = (i * Math.PI) / 48;
        path.push(
          point(
            [
              center[0] - radius * Math.cos(a),
              top[1],
              center[2] - radius * Math.sin(a),
            ],
            new Quaternion()
              .setFromAxisAngle(new Vector3(0, 1, 0), -a)
              .toArray(),
          ),
        );
      }
      if (!near(path.at(-1)!.position, end, 0.02))
        throw new Error("出口弯道几何不连续");
      path.push(point(loc(parkTarget(p)), path.at(-1)!.rotation));
      return path;
    }
    function convey(r: ActionRequest): WarehouseJob {
      const p = byPallet.get(subject(r)!)!,
        target = String(r.arguments.target),
        parking = r.device === cfg.exit_line;
      const points = parking ? outletPath(p) : [point(loc(target))];
      const start = p.stage === "supply" ? p.guide.position : origin(p);
      const frames = [point(start), ...points],
        lengths = frames
          .slice(1)
          .map((f, i) => v(f.position).distanceTo(v(frames[i].position)));
      const length = lengths.reduce((s, n) => s + n, 0),
        trajectory = new JointTrajectory(
          [0],
          [length],
          [param(r.device, "speed_mps")],
          [0.8],
        );
      let done = false,
        cancelled = false,
        distance = 0,
        speed = 0;
      return {
        begin() {
          if (p.stage === "supply") loadPallet(p);
          if (p.stage === "in_shuttle" || p.stage === "out_shuttle") {
            const s = p.stage === "in_shuttle" ? input : output;
            exchange(p, s.body, p.guide);
            s.holder = null;
          }
          if (parking) p.stage = "parking";
        },
        before(dt) {
          if (done) return;
          if (cancelled) {
            const previous = speed;
            speed = Math.max(0, speed - 0.8 * dt);
            distance = Math.min(
              length,
              distance + ((previous + speed) * dt) / 2,
            );
          } else {
            const frame = trajectory.step(dt);
            distance = frame.q[0];
            speed = frame.qdot[0];
          }
          let d = distance,
            i = 0;
          while (i < lengths.length - 1 && d > lengths[i]) {
            d -= lengths[i];
            i++;
          }
          const f = lengths[i] === 0 ? 1 : Math.min(1, d / lengths[i]);
          move(
            p.guide,
            {
              position: v(frames[i].position)
                .lerp(v(frames[i + 1].position), f)
                .toArray(),
              rotation: new Quaternion(...frames[i].rotation)
                .slerp(new Quaternion(...frames[i + 1].rotation), f)
                .toArray(),
            },
            dt,
          );
        },
        after() {
          if (
            done ||
            cancelled ||
            !trajectory.done ||
            !still(body(p.id)) ||
            !near(origin(p), points.at(-1)!.position, 0.009)
          )
            return;
          if (!physics.isCarriedBy!(body(p.id).id, p.guide.id))
            throw new Error("辊筒失去托盘 " + p.id);
          if (parking) {
            if (!allSix(p) || p.items.some((i) => !fitted(i.material)))
              throw new Error("满盘离开槽位");
            p.stage = "parked";
            parked.push(p.id);
          } else if (target.endsWith(".receive") || target.endsWith(".merge")) {
            const s = target.endsWith(".receive") ? input : output;
            exchange(p, p.guide, s.body);
            s.holder = p;
            p.stage = s === input ? "in_shuttle" : "out_shuttle";
          } else p.stage = "loading";
          receipt(r, {
            subject: p.id,
            target,
            position: origin(p),
            members: [...p.contents],
          });
          done = true;
        },
        cancel() {
          cancelled = true;
        },
        complete: () => done,
        stopped: () =>
          Math.abs(speed) < 0.001 &&
          (!physics.isBodyActive!(body(p.id).id) || still(body(p.id))),
      };
    }
    const palletDrives = [
      cfg.infeed,
      ...cfg.lanes.map((l) => l.conveyor),
      cfg.exit_line,
    ].map(
      (id) =>
        new WarehouseActionAdapter(
          id,
          sceneId,
          runId,
          ["transport_to_position"],
          convey,
          () => true,
          () => ({}),
        ),
    );
    const feedId = cfg.box_line,
      feedSurface = feedId + "/surface";
    function admit() {
      if (closing || admitted >= cfg.arrivals.length || tick < nextBoxTick)
        return;
      const id = cfg.arrivals[admitted],
        p = palletFor(id);
      if (p.stage !== "loading") return;
      const lastId = cfg.arrivals[admitted - 1];
      if (lastId && !captured.has(lastId)) {
        const headway = Math.max(
          cfg.feed_gap_m,
          loc(p.lane.pickup)[0] - loc(palletFor(lastId).lane.pickup)[0] + 0.045,
        );
        if (body(id).position[0] - read(body(lastId)).position[0] < headway)
          return;
      }
      supply.presentAtRest([body(id)]);
      admitted++;
      nextBoxTick = tick + Math.ceil(60 * param(cfg.source, "cycle_time_s"));
    }
    const feed = getDeviceModule("conveyor").createSceneDriver(
      {
        sceneId,
        runId,
        leader: feedId,
        clearOnRobotPickup: true,
        drives: cfg.boxDrives.map((id) => ({
          device: id,
          surfaceId: id + "/surface",
          flow: (
            device(id).contract.type_specific_contract as {
              surface: { flow_axis: Vec3 };
            }
          ).surface.flow_axis,
        })),
        subjects: new Map(
          cfg.arrivals.map((id) => [
            c.subjectIds.get(id)!,
            {
              id,
              bodyId: body(id).id,
              referenceOffset: [0, -body(id).size[1] / 2, 0] as Vec3,
            },
          ]),
        ),
        targets: cfg.lanes.map((l, i) => ({
          id: l.pickup,
          index: i + 1,
          position: loc(l.pickup),
          supportIds: [feedSurface],
        })),
        maxSpeed: param(feedId, "speed_mps"),
        acceleration: 0.7,
        deceleration: 0.75,
        positionTolerance: 0.01,
        speedTolerance: 0.015,
        verticalTolerance: 0.015,
        settleTicks: 4,
        onSucceeded: (r) => {
          const box = subject(r)!;
          presented.add(box);
          receipt(r, {
            subject: box,
            target: String(r.arguments.target),
            position: read(body(box)).position,
          });
        },
      },
      physics,
    );
    const atPick = (id: string) => {
      if (!physics.isBodyActive!(body(id).id)) return false;
      const p = read(body(id)),
        contact = new Vector3(0, -body(id).size[1] / 2, 0)
          .applyQuaternion(new Quaternion(...p.rotation))
          .add(v(p.position));
      return (
        presented.has(id) &&
        still(body(id)) &&
        physics.hasContactSupport!(body(id).id, feedSurface) &&
        contact.distanceTo(v(loc(palletFor(id).lane.pickup))) < 0.024
      );
    };
    const frameMap = new Map(
      cfg.arrivals.map((id) => [id, sceneGraspFrames(device(id))]),
    );
    const transfer = moduleArm.createPickPlaceMotion(
      physics,
      body,
      (id, frame, pose) => worldGraspFrame(frameMap.get(id)!, frame, pose, 0),
    );
    const robotDrives = cfg.lanes.map((l) => {
      const arm = arms.get(l.robot)!;
      return moduleArm.createJobDriver(
        l.robot,
        sceneId,
        runId,
        ["pick_and_place", "move_to_pose"],
        (r) => {
          const f = requestFields(r);
          if (r.behavior === "move_to_pose")
            return transfer.home(arm, device(r.device).locations[f.target]);
          const id = f.material,
            p = palletFor(id),
            goal = slot(id),
            support = cfg.slots.get(id)!.support;
          return transfer.prepare(
            arm,
            id,
            {
              kind: "pick",
              frame: f.grasp,
              sourceReady: () =>
                atPick(id) && cfg.arrivals[captures.length] === id,
            },
            {
              kind: "support",
              pose: {
                position: goal.center,
                rotation: goal.rotation.toArray(),
                velocity: [0, 0, 0],
              },
              travelHeight:
                Math.max(
                  read(body(id)).position[1],
                  ...p.contents.map(
                    (k) =>
                      read(body(k)).position[1] +
                      body(k).size[1] / 2 +
                      body(id).size[1] / 2,
                  ),
                ) + 0.12,
              placed: () =>
                p.stage === "loading" &&
                still(body(p.id)) &&
                still(body(id)) &&
                !physics.hasGraspForBody!(body(id).id) &&
                physics.hasContactSupport!(body(id).id, support) &&
                fitted(id),
              commit: () => {
                physics.bindLoad!(body(p.id).id, body(id).id);
                placed.add(id);
                p.contents.push(id);
                presented.delete(id);
              },
            },
          );
        },
        () => arm.stopped,
        () => arm.holding,
        "start_pick",
        (r) => {
          const f = requestFields(r);
          receipt(r, {
            subject: f.material,
            source: f.source,
            target: f.target,
          });
        },
      );
    });
    const drives: DeviceActionPort[] = [
      feed,
      ...railDrives,
      ...palletDrives,
      ...robotDrives,
    ];
    for (const drv of drives) {
      const submit = drv.submit.bind(drv);
      drv.submit = (r) => {
        submit(r);
        starts.set(r.requestId, tick);
      };
    }
    function ready(r: ActionRequest) {
      if (closing) return false;
      const id = subject(r),
        target = String(r.arguments.target);
      if (r.device === feedId) {
        if (
          !id ||
          id !== cfg.arrivals[captures.length] ||
          presented.has(id) ||
          palletFor(id).stage !== "loading" ||
          target !== palletFor(id).lane.pickup ||
          !physics.isBodyActive!(body(id).id)
        )
          return false;
        const previous = cfg.arrivals[captures.length - 1];
        // A load bound for the upstream pickup never crosses the downstream arm.
        const clear =
          !previous ||
          placed.has(previous) ||
          (loc(palletFor(id).lane.pickup)[0] >
          loc(palletFor(previous).lane.pickup)[0]
            ? read(body(previous)).position[1] >
              loc(palletFor(previous).lane.pickup)[1] +
                body(previous).size[1] / 2 +
                0.045
            : Math.abs(
                read(body(previous)).position[2] -
                  loc(palletFor(previous).lane.pickup)[2],
              ) >
              body(previous).size[2] + 0.025);
        return (
          clear &&
          still(body(id)) &&
          physics.hasSupport(body(id).id, feedSurface)
        );
      }
      const shuttle = shuttles.find((s) => s.id === r.device);
      if (shuttle) {
        if (!shuttle.targets.has(target)) return false;
        const p = shuttle.holder;
        if (!p) return true;
        return (
          physics.isCarriedBy!(body(p.id).id, shuttle.body.id) &&
          (shuttle === input
            ? target === p.lane.in_rail
            : target === cfg.output_shuttle + ".out" && allSix(p))
        );
      }
      const arm = arms.get(r.device);
      if (arm) {
        const f = requestFields(r);
        if (r.behavior === "move_to_pose")
          return !arm.holding && f.target === r.device + ".home";
        if (!cfg.slots.has(f.material)) return false;
        const p = palletFor(f.material),
          sl = cfg.slots.get(f.material)!;
        return (
          cfg.arrivals[captures.length] === f.material &&
          p.lane.robot === r.device &&
          p.stage === "loading" &&
          p.items[p.contents.length]?.material === f.material &&
          f.grasp === "grip" &&
          f.source === p.lane.pickup &&
          f.target === sl.target &&
          near(origin(p), loc(p.lane.load)) &&
          atPick(f.material)
        );
      }
      const p = id && byPallet.get(id);
      if (!p) return false;
      if (r.device === cfg.exit_line)
        return (
          p.stage === "out_shuttle" &&
          output.holder === p &&
          output.at(cfg.output_shuttle + ".out") &&
          target === parkTarget(p) &&
          parked.length === p.index &&
          allSix(p) &&
          armsHome()
        );
      if (r.device === cfg.infeed && target === cfg.infeed + ".receive")
        return (
          p.stage === "supply" &&
          !input.holder &&
          input.at(cfg.lanes[0].in_rail) &&
          !pallets.some(
            (other) =>
              other !== p && other.lane === p.lane && other.stage === "loading",
          )
        );
      if (r.device !== p.lane.conveyor) return false;
      if (target === p.lane.load)
        return (
          p.stage === "in_shuttle" &&
          input.holder === p &&
          input.at(p.lane.in_rail)
        );
      return (
        target === r.device + ".merge" &&
        p.stage === "loading" &&
        allSix(p) &&
        armsHome() &&
        !output.holder &&
        output.at(p.lane.out_rail)
      );
    }
    const observations = new ObservationRegistry(
      runId,
      [
        { key: "world/state", provider: "physics" },
        ...cfg.lanes.map((l) => ({
          key: l.robot + "/robot_state",
          provider: "physics",
        })),
        ...["loads", "transport"].map((k) => ({
          key: feedId + "/" + k,
          provider: "adapter:" + feedId,
        })),
      ].map((d) => ({
        ...d,
        maxAgeTicks: 1,
        validate: (v) => !!v && typeof v === "object",
      })),
    );
    let pending: ObservationWrite[] = [];
    drives.unshift({
      id: "@parallel-loading",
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
        for (const a of arms.values()) a.stop();
        for (const s of shuttles) s.axis.stop();
      },
      isStopped: () =>
        [...arms.values()].every((a) => a.stopped) &&
        shuttles.every((s) => s.axis.settled && still(s.body)),
      beforePhysics(dt, t) {
        tick = t;
        for (const id of parked) {
          const p = byPallet.get(id)!;
          move(
            p.guide,
            point(
              loc(parkTarget(p)),
              new Quaternion()
                .setFromAxisAngle(new Vector3(0, 1, 0), -Math.PI / 2)
                .toArray(),
            ),
            dt,
          );
        }
        admit();
        for (const a of arms.values()) a.step(dt);
        for (const s of shuttles) {
          const frame = point([
            s.rest[0] + s.axis.step(dt),
            s.rest[1],
            s.rest[2],
          ]);
          move(s.body, frame, dt);
          if (s.holder) move(s.holder.guide, frame, dt);
        }
      },
      afterPhysics(_dt, t) {
        for (const [robot, arm] of arms) {
          if (arm.held && arm.holding && !captured.has(arm.held)) {
            captured.add(arm.held);
            captures.push({ id: arm.held, robot, tick: t });
          }
        }
        if (
          !closing &&
          [...arms.values()].every(
            (a) => a.holding && a.qdot.some((q) => Math.abs(q) > 0.015),
          )
        ) {
          overlap++;
          const first = arms.get(cfg.lanes[0].robot)!.held!;
          pairOverlap[Math.floor(palletFor(first).index / 2)]++;
        }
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
              records: [...records],
              captures: [...captures],
              overlapTicks: overlap,
              pairOverlap: [...pairOverlap],
              parked: [...parked],
              pallets: Object.fromEntries(
                pallets.map((p) => [
                  p.id,
                  { stage: p.stage, items: [...p.contents] },
                ]),
              ),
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
    const goalReached = () =>
      !closing &&
      armsHome() &&
      overlap > 0 &&
      parked.length === pallets.length &&
      captures.length === cfg.arrivals.length &&
      captures.every(
        (e, i) =>
          e.id === cfg.arrivals[i] && e.robot === cfg.goal.all[1].robots[i % 2],
      ) &&
      cfg.goal.all[0].pallets.every((g) => {
        const p = byPallet.get(g.id)!;
        return (
          p.stage === "parked" &&
          still(body(p.id)) &&
          near(origin(p), loc(g.target)) &&
          allSix(p) &&
          p.items.every((i) => fitted(i.material) && still(body(i.material))) &&
          records.filter(
            (e) =>
              e.device === g.robot &&
              e.behavior === "pick_and_place" &&
              g.items.includes(e.subject!),
          ).length === g.items.length
        );
      }) &&
      drives.every((d) => d.isStopped());
    loadPallet(pallets[0]);
    supply.presentAtRest([body(cfg.arrivals[0])]);
    admitted = 1;
    nextBoxTick = Math.ceil(60 * param(cfg.source, "cycle_time_s"));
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
      goalKey: "parallel-loading/parked",
      goalReached,
      deadlines: { preconditions: Math.ceil(cfg.wait_s * 60) },
    });
  } catch (e) {
    physics.dispose();
    throw e;
  }
}
