import { Quaternion, Vector3 } from "three";
import type { BodyPose } from "@/contracts/physics";
import type { Vec3, CompiledSceneRuntime } from "@/contracts/scene-execution";
import type { ActionRequest, ActionBinding } from "@/contracts/scheduler";
import type { ObservationWrite } from "@/contracts/conditions";
import { getDeviceModule } from "@/devices/registry";
import { createJoltBackend } from "@/runtime/physics/jolt/JoltPhysicsBackend";
import {
  ConditionProviders,
  ObservationRegistry,
  SignalRegistry,
} from "@/runtime/signals";
import {
  bindDeviceBehavior,
  signalLayoutFromContract,
} from "@/domain/runtime/bindDeviceBehavior";
import { bindProcess } from "@/domain/runtime/bindProcess";
import {
  sceneGraspFrames,
  worldGraspFrame,
} from "@/domain/runtime/materialGraspFrames";
import { SceneRuntimeProgram } from "@/runtime/engine/SceneRuntimeProgram";
import type { DeviceActionPort } from "@/runtime/adapters/scene/DeviceActionPort";
import type { WarehouseJob } from "@/runtime/adapters/scene/WarehouseActionAdapter";

const vec = (v: Vec3) => new Vector3(...v);
const stable = (p: BodyPose) =>
  Math.hypot(...p.velocity) < 0.035 &&
  Math.hypot(...(p.angularVelocity ?? [0, 0, 0])) < 0.12;
const fields = (r: ActionRequest) =>
  (r.payload as { fields?: Record<string, string> } | undefined)?.fields ?? {};
export async function assembleCollaborativeCell(
  sceneId: string,
  runId: string,
  c: CompiledSceneRuntime,
) {
  const cfg = c.assemblyCell!,
    phys = await createJoltBackend(c.physics);
  try {
    const root = cfg.assembly_root,
      body = (m: string) => c.bodyMap.get(m + "/body")!,
      pose = (m: string) => phys.readBody!(body(m).id);
    const assembly = () => phys.assemblyRoot!(body(root).id) === body(root).id;
    const loc = (key: string) =>
      c.devices.get(key.split(".")[0])!.locations[key];
    const desiredRotation = (key: string) =>
      new Quaternion(
        ...(loc(key).material_pose?.orientation_quaternion ??
          ([0, 0, 0, 1] as const)),
      );
    const partFrames = new Map(
      cfg.layers.map(({ material }) => [
        material,
        sceneGraspFrames(c.devices.get(material)!, "process_points"),
      ]),
    );
    const assemblyLayout = c.physics.assemblies!.find(
      (a) => a.root === body(root).id,
    )!;
    const memberFrame = (m: string) =>
      assemblyLayout.members.find((part) => part.body === body(m).id);
    const processOffset = (m: string, point: "mate" | "grip") =>
      vec(partFrames.get(m)!.points[point].offset);
    const targetRotation = (m: string, key: string) => {
      const rotation = desiredRotation(key),
        member = memberFrame(m);
      return key === cfg.deposit && member
        ? rotation.multiply(new Quaternion(...member.rotation))
        : rotation;
    };
    const center = (m: string, key: string) => {
      const p = vec(loc(key).position),
        b = body(m);
      const layer = cfg.layers.findIndex(
        (l) => l.material === m && l.location === key,
      );
      if (layer >= 0) {
        // Match the incoming bottom point to the actual upper point of the previous layer.
        const previous = cfg.layers[layer - 1]?.material;
        const seat = previous
          ? worldGraspFrame(
              partFrames.get(previous)!,
              "grip",
              pose(previous),
              0,
            ).contact
          : p;
        return seat.sub(
          processOffset(m, "mate").applyQuaternion(desiredRotation(key)),
        );
      }
      if (m === root && key === cfg.pickup)
        return p.sub(
          processOffset(m, "mate").applyQuaternion(desiredRotation(key)),
        );
      if (key === cfg.deposit && partFrames.has(m)) {
        // Put the bottom mating face of the complete assembly on the outfeed.
        const bottom = cfg.layers[0].material,
          lower = memberFrame(bottom),
          captured = memberFrame(m);
        const offset = processOffset(bottom, "mate");
        if (lower)
          offset
            .applyQuaternion(new Quaternion(...lower.rotation))
            .add(vec(lower.position));
        return p.add(
          (captured ? vec(captured.position) : new Vector3())
            .sub(offset)
            .applyQuaternion(desiredRotation(key)),
        );
      }
      const size = b.size,
        q = desiredRotation(key);
      p.y += size.reduce(
        (h, v, i) =>
          h +
          (Math.abs(new Vector3().setComponent(i, 1).applyQuaternion(q).y) *
            v) /
            2,
        0,
      );
      return p;
    };
    const at = (m: string, key: string) => {
      const b = body(m),
        p = pose(m),
        s = cfg.supports.get(key);
      return (
        !!s &&
        stable(p) &&
        (phys.hasContactSupport!(b.id, s) || phys.isCarriedBy!(b.id, s)) &&
        center(m, key).distanceTo(vec(p.position)) < 0.018 &&
        new Quaternion(...p.rotation).angleTo(targetRotation(m, key)) < 0.09
      );
    };
    const humanDevice = c.devices.get(cfg.human)!,
      rob = getDeviceModule("robot_arm"),
      base = c.robots.get(cfg.robot)!;
    const arm = rob.createArticulatedArm(
      base,
      base.model.tooling.approach_axis_local!,
      phys,
    );
    const human = getDeviceModule("human_operator").createMotion(
      phys,
      cfg.humanBody,
      cfg.handBody,
      Number(humanDevice.parameters.travel_speed_mps),
      Number(humanDevice.parameters.lift_height_m),
      Number(humanDevice.parameters.position_tolerance_m),
    );
    const handle = (m: string, frame: string, p: BodyPose) =>
      worldGraspFrame(partFrames.get(m)!, frame, p, 0);
    const transfer = rob.createPickPlaceMotion(phys, body, handle);
    const processing = rob.createProcessingMotion(arm, cfg.duration_s, 0.01, 4);
    const records: {
      device: string;
      behavior: string;
      material?: string;
      source?: string;
      target?: string;
      tick: number;
      request: string;
    }[] = [];
    const done = new Set<string>();
    let tick = 0,
      overlapTicks = 0,
      closing = false;
    const record = (r: ActionRequest, t: number, m?: string, to?: string) => {
      if (done.has(r.requestId)) return;
      done.add(r.requestId);
      records.push({
        device: r.device,
        behavior: r.behavior,
        material: m ?? fields(r).material,
        source: fields(r).source,
        target: to ?? fields(r).target,
        tick: t,
        request: r.requestId,
      });
    };
    const placements = () =>
      records.filter(
        (e) =>
          (e.behavior === "carry_material" ||
            e.behavior === "pick_and_place") &&
          cfg.layers.some((l) => l.location === e.target),
      );
    const next = (m: string, key: string) => {
      const l = cfg.layers[placements().length];
      return l?.material === m && l.location === key;
    };
    const manual = (r: ActionRequest) => {
      const { material: m, source, target, grasp } = fields(r);
      if (
        !arm.atHome ||
        source !== cfg.stock[m] ||
        !next(m, target) ||
        !at(m, source)
      )
        throw new Error("人工装配来源、工作台或顺序不符");
      const src = () => handle(m, grasp, pose(m)).contact,
        delta = desiredRotation(target).multiply(
          new Quaternion(...pose(m).rotation).invert(),
        );
      return human.job({
        material: m,
        body: body(m).id,
        source: src,
        destination: center(m, target),
        rotationDelta: delta,
        handleOffset: src().sub(vec(pose(m).position)),
        sourceReady: () => at(m, source),
        captured: () => {},
        receiverReady: () => next(m, target) && arm.atHome,
        placed: () => at(m, target),
        accept: () => {},
        complete: (t) => record(r, t),
      });
    };
    const operations: {
      material: string;
      tool: string;
      interface: string;
      tick: number;
      dwellTicks: number;
      tipError: number;
    }[] = [];
    const toolTop = body(cfg.tool).size[1] / 2,
      coupling = vec(loc(cfg.coupling).position);
    const parked = () => !arm.holding && at(cfg.tool, cfg.rack);
    const alignedDock = () =>
      vec(arm.pose.position).distanceTo(coupling) < 0.01;
    const moveJob = (
      begin: () => void,
      finish: (t: number) => void,
    ): WarehouseJob => {
      let complete = false;
      return {
        begin,
        before: (dt) => arm.step(dt),
        after: (t) => {
          if (!complete && arm.stopped) {
            finish(t);
            complete = true;
          }
        },
        cancel: () => arm.stop(),
        stopped: () => arm.stopped,
        complete: () => complete,
      };
    };
    const robotJob = (r: ActionRequest): WarehouseJob => {
      const {
        material: m,
        source,
        target,
        grasp,
        station,
        tool,
        process,
      } = fields(r);
      if (!human.atHome) throw new Error("人工尚未撤离共用工位");
      if (r.behavior === "move_to_pose") {
        if (target !== cfg.coupling && target !== cfg.robot + ".home")
          throw new Error("未知的机械臂定位点");
        return moveJob(
          () => {
            arm.start(
              target === cfg.coupling
                ? [
                    arm.target(
                      coupling,
                      new Quaternion(...arm.home.rotation),
                      "工具架对接",
                    ),
                  ]
                : [arm.q.map(() => 0)],
            );
          },
          (t) => record(r, t),
        );
      }
      if (r.behavior === "grip")
        return moveJob(
          () => {
            if (!alignedDock() || !parked())
              throw new Error("工具不在原位或法兰未对准");
            phys.createGrasp!(arm.graspId, base.toolBodyId, body(cfg.tool).id);
            arm.attach(cfg.tool, pose(cfg.tool));
          },
          (t) => record(r, t, cfg.tool, cfg.robot),
        );
      if (r.behavior === "release") {
        let complete = false;
        return {
          begin: () => {
            if (
              !alignedDock() ||
              arm.held !== cfg.tool ||
              !arm.holding ||
              !assembly() ||
              vec(pose(cfg.tool).position).distanceTo(
                center(cfg.tool, cfg.rack),
              ) > 0.015
            )
              throw new Error("工具未返回停放位");
            phys.removeGrasp!(arm.graspId);
            arm.clear();
          },
          before: (dt) => arm.step(dt),
          after: (t) => {
            if (!complete && parked()) {
              phys.bindLoad!(cfg.supports.get(cfg.rack)!, body(cfg.tool).id);
              record(r, t, cfg.tool, cfg.rack);
              complete = true;
            }
          },
          cancel: () => arm.stop(),
          stopped: () => arm.stopped,
          complete: () => complete,
        };
      }
      if (r.behavior === "process_material") {
        const l = cfg.layers.at(-1)!;
        if (
          l.material !== m ||
          station !== l.location ||
          tool !== cfg.tool_port ||
          process !== cfg.process_port ||
          !cfg.layers.every((row) => at(row.material, row.location)) ||
          arm.held !== cfg.tool ||
          !arm.holding ||
          assembly()
        )
          throw new Error("加固需要已叠合的零件和已夹持的匹配工具");
        const part = c.devices.get(m)!;
        const port = (
          part.contract.interfaces as {
            interface_id: string;
            local_frame: { position: Vec3; forward: Vec3 };
          }[]
        ).find((p) => p.interface_id === process)!;
        const startQ = new Quaternion(...part.geometry.world_rotation);
        const localTip = vec(port.local_frame.position)
          .applyQuaternion(startQ)
          .add(vec(part.geometry.world_position))
          .sub(vec(body(m).position));
        const outward = vec(port.local_frame.forward).applyQuaternion(startQ);
        const face = () =>
          localTip
            .clone()
            .applyQuaternion(new Quaternion(...pose(m).rotation))
            .add(vec(pose(m).position));
        const toolTip = () =>
          new Vector3(0, -toolTop, 0)
            .applyQuaternion(new Quaternion(...pose(cfg.tool).rotation))
            .add(vec(pose(cfg.tool).position));
        const reach = vec(arm.pose.position).distanceTo(toolTip());
        let maxTipError = 0;
        const job = processing.job(
          () => {
            const normal = outward
              .clone()
              .applyQuaternion(new Quaternion(...pose(m).rotation));
            return {
              position: face().addScaledVector(normal, reach),
              outward: normal,
            };
          },
          () => arm.held === cfg.tool && arm.holding && human.atHome,
          (t, e) => {
            phys.snapAssembly!(body(root).id);
            operations.push({
              material: m,
              tool: cfg.tool,
              interface: process,
              tick: t,
              dwellTicks: e.dwellTicks,
              tipError: maxTipError,
            });
            record(r, t, m, station);
          },
        );
        return {
          ...job,
          after: (t) => {
            job.after(t);
            if (processing.phase === "process") {
              maxTipError = Math.max(maxTipError, toolTip().distanceTo(face()));
              if (maxTipError > 0.012) throw new Error("工具端部未对准加固点");
            }
          },
        };
      }
      if (
        r.behavior !== "pick_and_place" ||
        !partFrames.has(m) ||
        grasp !== "grip"
      )
        throw new Error("不支持的装配动作");
      const incoming = m === root && source === cfg.pickup && next(m, target);
      const top = cfg.layers.at(-1)!;
      if (!(
        incoming ||
        (m === top.material &&
          source === top.location &&
          target === cfg.deposit &&
          assembly() &&
          parked())
      ))
        throw new Error("装配转运依赖不满足");
      if (phys.bodyMass!(body(m).id) > base.maxPayload)
        throw new Error("总成超过机械臂载荷");
      const job = transfer.prepare(
        arm,
        m,
        {
          kind: "pick",
          frame: grasp,
          sourceReady: () =>
            incoming
              ? at(m, source)
              : assembly() &&
                phys.hasContactSupport!(
                  body(m).id,
                  cfg.supports.get(cfg.layers[0].location)!,
                ) &&
                stable(pose(m)) &&
                // When the stack becomes one body, its bottom point still locates it on the bench.
                worldGraspFrame(
                  partFrames.get(cfg.layers[0].material)!,
                  "mate",
                  pose(cfg.layers[0].material),
                  0,
                ).contact.distanceTo(
                  vec(loc(cfg.layers[0].location).position),
                ) < 0.018 &&
                cfg.layers.every(
                  (l) =>
                    phys.assemblyRoot!(body(l.material).id) === body(root).id,
                ),
        },
        {
          kind: "support",
          pose: {
            position: center(m, target).toArray(),
            rotation: targetRotation(m, target).toArray(),
            velocity: [0, 0, 0],
          },
          placed: () => at(m, target),
          commit: (t) => record(r, t),
        },
      );
      return {
        ...job,
        before: (dt) => {
          arm.step(dt);
          job.before(dt);
        },
      };
    };
    const robotDriver = rob.createJobDriver(
      cfg.robot,
      sceneId,
      runId,
      ["move_to_pose", "grip", "release", "process_material", "pick_and_place"],
      robotJob,
      () => arm.stopped,
      () => arm.holding,
      (r) =>
        r.behavior === "process_material" ? "start_process" : "start_pick",
    );
    const prepare = robotDriver.prepare.bind(robotDriver);
    robotDriver.prepare = (r, frame) => {
      const writes = prepare(r, frame);
      if (r.behavior === "grip" || r.behavior === "release")
        writes.push({
          key: sceneId + "/" + cfg.robot + "/gripperTag",
          value: r.behavior === "grip",
          writer: "process",
          runId,
          requestId: r.requestId,
          activationId: r.activationId,
          subjectId: r.subjectId,
        });
      return writes;
    };
    const drivers: DeviceActionPort[] = [
      getDeviceModule("human_operator").createDriver(
        sceneId,
        runId,
        cfg.human,
        manual,
        () => human.stopped,
        () => !!human.holding,
      ),
      robotDriver,
    ];
    const feedSupport = cfg.supports.get(cfg.stock[root])!;
    for (const [belt, target] of [
      [cfg.infeed, cfg.pickup],
      [cfg.outfeed, cfg.exit],
    ]) {
      const d = c.devices.get(belt)!,
        flow = (
          d.contract.type_specific_contract as { surface: { flow_axis: Vec3 } }
        ).surface.flow_axis;
      const speed = Number(d.parameters.speed_mps);
      drivers.push(
        getDeviceModule("conveyor").createSceneDriver(
          {
            sceneId,
            runId,
            leader: belt,
            drives: c.leaders
              .get(belt)!
              .map((id) => ({ device: id, surfaceId: id + "/surface", flow })),
            subjects: new Map([
              [
                c.subjectIds.get(root)!,
                {
                  id: root,
                  bodyId: body(root).id,
                  referenceOffset:
                    belt === cfg.infeed
                      ? processOffset(root, "mate").toArray()
                      : [0, 0, 0],
                },
              ],
            ]),
            targets: [
              {
                id: target,
                index: 1,
                position: loc(target).position,
                ...(belt === cfg.outfeed
                  ? { heightMode: "preserve_supported" as const }
                  : {}),
                supportIds: [cfg.supports.get(target)!],
              },
            ],
            admissionSupportIds: belt === cfg.infeed ? [feedSupport] : [],
            maxSpeed: speed,
            acceleration: speed / Number(d.parameters.accel_time_s),
            deceleration: speed / Number(d.parameters.decel_time_s),
            positionTolerance: loc(target).position_tolerance_m ?? 0.012,
            speedTolerance: loc(target).speed_tolerance_mps ?? 0.018,
            verticalTolerance: 0.04,
            settleTicks: 3,
            onSucceeded: (r) => record(r, tick, root, target),
          },
          phys,
        ),
      );
    }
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
      const d = c.devices.get(call.device)!,
        driver = drivers.find((v) => v.id === call.device)!;
      const stopped = call.device + "/" + call.behavior + ".stopped";
      providers.register(stopped, { evaluate: () => driver.isStopped() });
      const binding = bindDeviceBehavior(
        d.instance_id,
        d.contract,
        call.behavior,
        {
          parameters: d.parameters,
          contractVersion: String(d.contract.version),
          stopped: [stopped],
          resources: (ctx) => {
            const r = ctx.request as ActionRequest,
              p = fields(r);
            return [
              ...(p.material ? ["material/" + p.material] : []),
              ...([cfg.robot, cfg.human].includes(r.device)
                ? ["assembly/bench"]
                : []),
            ];
          },
          validatePayload: (p) => {
            if (
              p &&
              (p as { binding: string }).binding !==
                call.device + "." + call.behavior
            )
              throw new Error("动作载荷绑定不符");
          },
        },
      );
      for (const key of [...binding.preconditions, ...binding.authorization])
        providers.register(key, {
          evaluate: (ctx) => {
            const r = ctx.request as ActionRequest;
            if (!r || !driver.isStopped() || closing) return false;
            if (r.device === cfg.infeed)
              return (
                Number(r.arguments.subject_id) === c.subjectIds.get(root) &&
                r.arguments.target === cfg.pickup &&
                phys.hasSupport(body(root).id, feedSupport)
              );
            if (r.device === cfg.outfeed)
              return (
                assembly() &&
                parked() &&
                arm.atHome &&
                at(root, cfg.deposit) &&
                r.arguments.target === cfg.exit
              );
            return r.device === cfg.human ? arm.atHome : human.atHome;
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
            done.has(ctx.request.requestId) &&
            ctx.requestState?.outcome === "succeeded",
        });
      actions.push(binding);
    }
    const observed = [...c.bodyMap.values()].filter(
      (b) => b.motionType !== "static",
    );
    const observations = new ObservationRegistry(
      runId,
      [
        ...["world/state", cfg.robot + "/robot_state"].map((key) => ({
          key,
          provider: "physics",
        })),
        ...[cfg.infeed, cfg.outfeed].flatMap((id) =>
          ["loads", "transport"].map((suffix) => ({
            key: id + "/" + suffix,
            provider: "adapter:" + id,
          })),
        ),
      ].map((def) => ({
        ...def,
        maxAgeTicks: 1,
        validate: (v) => !!v && typeof v === "object",
      })),
    );
    let pending: ObservationWrite[] = [];
    const env: DeviceActionPort = {
      id: "@assembly",
      supports: () => false,
      prepare() {
        throw new Error("被动装配环境");
      },
      submit() {},
      cancel() {},
      prepareCancel: () => [],
      prepareStop: () => [],
      requestStop() {
        closing = true;
        phys.setSurfaceSpeeds!({ [feedSupport]: 0 });
      },
      isStopped: () => phys.getSurfaceSpeed!(feedSupport) === 0,
      dispose() {},
      drainSignals: () => [],
      drainFeedback: () => [],
      drainObservations: () => pending.splice(0),
      beforePhysics(_dt, t) {
        tick = t;
        if (!closing)
          phys.setSurfaceSpeeds!({
            [feedSupport]: phys.getSurfaceSpeed!(cfg.infeed + "/surface"),
          });
      },
      afterPhysics(_dt, t) {
        if (
          human.holding &&
          Math.abs(phys.getSurfaceSpeed!(cfg.infeed + "/surface")) > 0.02 &&
          Math.hypot(...pose(root).velocity) > 0.02
        )
          overlapTicks++;
        const bodies = Object.fromEntries(
          observed.map((b) => [
            b.id,
            {
              active: phys.isBodyActive!(b.id),
              pose: phys.readBody!(b.id),
              held: phys.hasGraspForBody!(b.id),
              assemblyRoot: phys.assemblyRoot!(b.id),
            },
          ]),
        );
        pending = [
          {
            key: "world/state",
            provider: "physics",
            runId,
            value: {
              bodies,
              records: [...records],
              operations: [...operations],
              overlapTicks,
              assembled: assembly(),
              toolParked: parked(),
              assemblyMass: phys.bodyMass!(body(root).id),
              tick: t,
            },
          },
          {
            key: cfg.robot + "/robot_state",
            provider: "physics",
            runId,
            value: { q: [...arm.q], qdot: [...arm.qdot], holding: arm.holding },
          },
        ];
      },
    };
    drivers.push(env);
    const [order, cycle, delivery, concurrent] = cfg.goal.all;
    providers.register("assembly/goal", {
      evaluate: () =>
        assembly() &&
        parked() &&
        human.atHome &&
        arm.atHome &&
        overlapTicks > 0 &&
        concurrent.human === cfg.human &&
        concurrent.conveyor === cfg.infeed &&
        placements().length === order.layers.length &&
        order.layers.every((l, i) => {
          const e = placements()[i];
          return (
            e.material === l.material &&
            e.device === l.handler &&
            e.target === l.target
          );
        }) &&
        operations.length === 1 &&
        operations[0].material === cycle.material &&
        operations[0].tool === cycle.tool &&
        operations[0].interface === cycle.interface &&
        records.some(
          (e) =>
            e.device === cycle.robot &&
            e.behavior === "release" &&
            e.target === cycle.rack,
        ) &&
        records.filter(
          (e) =>
            e.device === cfg.outfeed &&
            e.material === delivery.material &&
            e.target === delivery.target,
        ).length === delivery.count &&
        phys.hasContactSupport!(body(root).id, cfg.outfeed + "/surface") &&
        stable(pose(root)),
    });
    const scope: Record<string, unknown> = { task: c.task };
    for (const d of c.devices.values()) {
      scope[d.instance_id] = d.instance_id;
      for (const k of Object.keys(d.locations)) scope[k] = k;
    }
    const program = bindProcess(c.root, {
      actions,
      providers,
      scope,
      finalization: ["assembly/goal"],
      readers: { subject_id: (args) => c.subjectIds.get(String(args[0]))! },
    });
    for (let i = 0; i < 120; i++) {
      for (const d of drivers) d.beforePhysics(1 / 60, 0);
      phys.step(1 / 60);
      for (const d of drivers) d.afterPhysics(1 / 60, 0);
      signals.publishFeedback(
        drivers.flatMap((d) => [...d.drainSignals()]),
        0,
      );
      observations.publish(
        drivers.flatMap((d) => [...(d.drainObservations?.() ?? [])]),
        0,
      );
      if (
        phys.hasContactSupport!(body(root).id, feedSupport) &&
        stable(pose(root)) &&
        parked()
      )
        break;
    }
    return {
      program: new SceneRuntimeProgram(
        sceneId,
        runId,
        program,
        signals,
        phys,
        drivers,
        observations,
      ),
      compiled: c,
    };
  } catch (e) {
    phys.dispose();
    throw e;
  }
}
