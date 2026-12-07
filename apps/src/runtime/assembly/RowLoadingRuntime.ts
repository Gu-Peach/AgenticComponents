import { Quaternion, Vector3 } from "three";
import type { CompiledSceneRuntime, Vec3 } from "@/contracts/scene-execution";
import type { ActionBinding, ActionRequest } from "@/contracts/scheduler";
import type { ObservationWrite } from "@/contracts/conditions";
import type { TransportTarget } from "@/devices/conveyor/behavior";
import type { DeviceActionPort } from "@/runtime/adapters/scene/DeviceActionPort";
import { getDeviceModule } from "@/devices/registry";
import {
  bindDeviceBehavior,
  signalLayoutFromContract,
} from "@/domain/runtime/bindDeviceBehavior";
import { bindProcess } from "@/domain/runtime/bindProcess";
import { createJoltBackend } from "@/runtime/physics/jolt/JoltPhysicsBackend";
import { SceneRuntimeProgram } from "@/runtime/engine/SceneRuntimeProgram";
import { LinearAxisTrajectory } from "@/runtime/mechanisms/LinearAxisTrajectory";
import {
  ConditionProviders,
  ObservationRegistry,
  SignalRegistry,
} from "@/runtime/signals";

type Receipt = {
  request: string;
  device: string;
  behavior: string;
  started: number;
  tick: number;
  subject?: string;
  target?: string;
  members?: string[];
  positions?: Vec3[];
  simultaneousPushTicks?: number;
  palletPosition?: Vec3;
};
export async function assembleRowLoading(
  sceneId: string,
  runId: string,
  c: CompiledSceneRuntime,
) {
  const cfg = c.rowLoading!,
    physics = await createJoltBackend(c.physics);
  try {
    const device = (id: string) => c.devices.get(id)!,
      body = (id: string) => c.bodyMap.get(id + "/body")!,
      pose = (id: string) => physics.readBody!(body(id).id);
    const param = (id: string, key: string) =>
      Number(device(id).parameters[key]);
    const position = (key: string) =>
      device(key.split(".")[0]).locations[key].position;
    const flow = (id: string) =>
      c.physics.surfaces!.find(
        (s) => s.id === id + "/surface" || s.aliases?.includes(id + "/surface"),
      )!.direction;
    const subject = new Map([...c.subjectIds].map(([id, i]) => [i, id]));
    const owner = (r: ActionRequest) =>
      subject.get(Number(r.arguments.subject_id));
    const pallet = cfg.pallet,
      deck = body(cfg.deck);
    const idFor = (id: string) => body(id).id;
    const steady = (id: string, tolerance = 0.018) => {
      const p = pose(id);
      return (
        Math.hypot(...p.velocity) < tolerance &&
        Math.hypot(...(p.angularVelocity ?? [])) < 0.09
      );
    };
    const supply = getDeviceModule("material_source_station").createSupply(
      physics,
    );
    const loadHeight = cfg.liftModel.loading_height_m,
      receiveHeight = cfg.liftModel.receive_height_m,
      outHeight = cfg.liftModel.departure_height_m;
    const lift = new LinearAxisTrajectory(
      receiveHeight - cfg.liftModel.rest_surface_height_m,
      param(cfg.lift, "lift_speed_mps"),
      param(cfg.lift, "lift_accel_mps2"),
      [
        param(cfg.lift, "min_height_m") - cfg.liftModel.rest_surface_height_m,
        param(cfg.lift, "max_height_m") - cfg.liftModel.rest_surface_height_m,
      ],
    );
    const push = new LinearAxisTrajectory(
      0,
      param(cfg.pusher, "travel_speed_mps"),
      param(cfg.pusher, "travel_accel_mps2"),
      cfg.pushModel.limits_m,
    );
    const actualLift = () =>
      physics.readBody!(deck.id).position[1] - cfg.surfaceRest;
    const actualPush = () =>
      cfg.blade.position[2] - physics.readBody!(cfg.blade.id).position[2];
    const raised = (height: number) =>
      lift.settled &&
      Math.abs(actualLift() + cfg.liftModel.rest_surface_height_m - height) <
        0.002;
    const retracted = () => push.settled && Math.abs(actualPush()) < 0.002;
    let tick = 0,
      closing = false,
      docked = false,
      delivered = false,
      loadedRows = 0,
      nextAdmission = 0,
      overlapTicks = 0,
      simultaneousPushTicks = 0;
    const staged = new Set<string>(),
      loaded = new Set<string>(),
      receipts: Receipt[] = [],
      complete = new Set<string>(),
      starts = new Map<string, number>();
    const all = cfg.rows.flat(),
      slotPos = (id: string) =>
        new Vector3(...cfg.slots.get(id)!)
          .applyQuaternion(new Quaternion(...pose(pallet).rotation))
          .add(new Vector3(...pose(pallet).position));
    const onSlot = (id: string) =>
      steady(id) &&
      slotPos(id).distanceTo(new Vector3(...pose(id).position)) < 0.034 &&
      (physics.hasContactSupport!(idFor(id), idFor(pallet)) ||
        physics.isCarriedBy!(idFor(id), idFor(pallet)));
    const atColumn = (id: string, col: number) => {
      const b = position(cfg.columns[col]),
        p = pose(id).position;
      return (
        steady(id) &&
        Math.abs(p[0] - b[0]) < 0.033 &&
        Math.abs(p[2] - b[2]) < 0.024 &&
        physics.hasContactSupport!(idFor(id), cfg.roller + "/surface")
      );
    };
    const heldAtDock = () =>
      !delivered &&
      docked &&
      physics.isCarriedBy!(idFor(pallet), deck.id) &&
      Math.hypot(
        pose(pallet).position[0] - position(cfg.dock)[0],
        pose(pallet).position[2] - position(cfg.dock)[2],
      ) < 0.023;
    const full = () =>
      loadedRows === cfg.rows.length &&
      all.every(
        (id) =>
          loaded.has(id) && physics.isCarriedBy!(idFor(id), idFor(pallet)),
      );
    const record = (r: ActionRequest, fields: Partial<Receipt> = {}) => {
      if (complete.has(r.requestId)) throw new Error("重复排装回执");
      complete.add(r.requestId);
      receipts.push({
        request: r.requestId,
        device: r.device,
        behavior: r.behavior,
        started: starts.get(r.requestId)!,
        tick,
        ...fields,
      });
    };
    const firstBody = body(all[0]),
      spawn: Vec3 = [
        firstBody.position[0],
        param(cfg.material_line[0], "surface_height_m") + cfg.boxHeight / 2,
        firstBody.position[2],
      ];
    function admit() {
      if (
        closing ||
        nextAdmission >= all.length ||
        nextAdmission >= (loadedRows + 2) * cfg.columns.length
      )
        return;
      if (
        nextAdmission &&
        Math.abs(pose(all[nextAdmission - 1]).position[0] - spawn[0]) <
          cfg.release_spacing_m
      )
        return;
      const id = all[nextAdmission++];
      supply.present([
        {
          id: idFor(id),
          pose: {
            position: spawn,
            rotation: cfg.carton_orientation,
            velocity: [0, 0, 0],
          },
        },
      ]);
    }
    const dest = (
      key: string,
      support: string,
      halfWidth: number,
    ): TransportTarget => {
      const p: Vec3 = [...position(key)];
      p[1] +=
        support === cfg.roller ? cfg.boxHeight / 2 : body(pallet).size[1] / 2;
      return {
        id: key,
        index: 1,
        position: p,
        supportIds: [support + "/surface"],
        crossSection: { flow: flow(support), halfWidth },
      };
    };
    function conveyor(
      id: string,
      line: string[],
      members: string[],
      targets: TransportTarget[],
    ) {
      return getDeviceModule("conveyor").createSceneDriver(
        {
          sceneId,
          runId,
          leader: id,
          drives: line.map((d) => ({
            device: d,
            flow: flow(d),
            surfaceId: d + "/surface",
          })),
          subjects: new Map(
            members.map((m) => [
              c.subjectIds.get(m)!,
              { id: m, bodyId: idFor(m), referenceOffset: [0, 0, 0] as Vec3 },
            ]),
          ),
          targets: targets.map((t, i) => ({ ...t, index: i + 1 })),
          maxSpeed: param(id, "speed_mps"),
          acceleration: 0.55,
          deceleration: 0.65,
          positionTolerance: 0.008,
          speedTolerance: 0.012,
          verticalTolerance: 0.018,
          settleTicks: 5,
          releasePermissionPort: "release_waiting_material",
          onSucceeded: (r) => {
            const m = owner(r)!,
              key = String(r.arguments.target ?? cfg.exit);
            if (id === cfg.roller) {
              if (!atColumn(m, cfg.columns.indexOf(key)))
                throw new Error("纸箱未在滚筒指定列停稳 " + m);
              staged.add(m);
            }
            if (key === cfg.dock) {
              physics.bindLoad!(deck.id, idFor(pallet));
              docked = true;
            }
            record(r, {
              subject: m,
              target: key,
              ...(r.behavior === "release_material"
                ? { members: [...loaded] }
                : { positions: [pose(m).position] }),
            });
          },
        },
        physics,
        (m, target) => {
          if (
            id !== cfg.deck ||
            target.id !== cfg.exit ||
            m.id !== pallet ||
            !full() ||
            !all.every(onSlot) ||
            !steady(pallet) ||
            !physics.hasContactSupport!(
              idFor(pallet),
              cfg.pallet_line.at(-1)! + "/surface",
            )
          )
            return false;
          physics.departLoadedCarrier!(idFor(pallet), all.map(idFor));
          delivered = true;
          return true;
        },
      );
    }
    const cartonDrive = conveyor(
      cfg.roller,
      cfg.material_line,
      all,
      cfg.columns.map((key) => dest(key, cfg.roller, 0.016)),
    );
    const palletDrive = conveyor(
      cfg.deck,
      cfg.pallet_line,
      [pallet],
      [
        dest(cfg.dock, cfg.deck, 0.012),
        dest(cfg.exit, c.exitDevice, param(c.exitDevice, "width_m") / 2),
      ],
    );
    const liftDriver = getDeviceModule("lift_table").createAxisDriver(
      sceneId,
      runId,
      cfg.lift,
      lift,
      cfg.liftModel.rest_surface_height_m,
      actualLift,
      () => lift.settled,
      (displacement) =>
        raised(displacement + cfg.liftModel.rest_surface_height_m),
      (d) => lift.command(d),
    );
    const pushDriver = getDeviceModule("linear_rail").createDriver(
      sceneId,
      runId,
      {
        id: cfg.pusher,
        drive: push,
        actual: actualPush,
        move: (d) => push.command(d),
        stopped: () => push.settled,
        cancel: () => push.stop(),
        namedTarget: (key) => {
          throw new Error("未知推料工位 " + key);
        },
        at: (d) =>
          push.settled &&
          Math.abs(push.velocity) <= 1e-6 &&
          Math.abs(actualPush() - d) < 0.002 &&
          (d === 0 || (heldAtDock() && cfg.rows[loadedRows]?.every(onSlot))),
      },
    );
    const drives: DeviceActionPort[] = [
      cartonDrive,
      palletDrive,
      liftDriver,
      pushDriver,
    ];
    for (const drive of drives) {
      const submit = drive.submit.bind(drive);
      drive.submit = (r) => {
        submit(r);
        starts.set(r.requestId, tick);
      };
    }
    const motionFinished = (r: ActionRequest) => {
      if (
        r.device === cfg.pusher &&
        Number((r.arguments.position_m as { value: number }).value) > 0
      ) {
        const row = cfg.rows[loadedRows];
        if (
          !row ||
          !row.every(onSlot) ||
          !heldAtDock() ||
          simultaneousPushTicks === 0
        )
          throw new Error("横推工件尚未由托盘支承");
        for (const id of row) {
          physics.bindLoad!(idFor(pallet), idFor(id));
          loaded.add(id);
          staged.delete(id);
        }
        loadedRows++;
        record(r, {
          members: [...row],
          simultaneousPushTicks,
          positions: row.map((id) => pose(id).position),
          palletPosition: pose(pallet).position,
        });
        simultaneousPushTicks = 0;
      } else {
        if (r.device === cfg.lift && raised(outHeight) && full()) {
          physics.releaseLoad!(deck.id, idFor(pallet));
          docked = false;
        }
        record(r);
      }
    };
    for (const drive of [pushDriver, liftDriver]) {
      const collect = drive.drainFeedback.bind(drive);
      drive.drainFeedback = () => {
        const feedback = collect();
        for (const f of feedback)
          if (f.status === "succeeded" && drive.request)
            motionFinished(drive.request);
        return feedback;
      };
    }
    function allowed(r: ActionRequest) {
      if (closing) return false;
      const id = owner(r),
        key = r.arguments.target;
      if (r.device === cfg.roller) {
        const row = cfg.rows[loadedRows];
        if (!row || !id || !row.includes(id)) return false;
        const col = row.indexOf(id);
        return (
          key === cfg.columns[col] &&
          row.slice(0, col).every((m) => staged.has(m)) &&
          !staged.has(id) &&
          retracted() &&
          physics.isBodyActive!(idFor(id)) &&
          steady(id, 0.028) &&
          cfg.material_line.some((d) =>
            physics.hasSupport(idFor(id), d + "/surface"),
          )
        );
      }
      if (r.device === cfg.deck) {
        if (id !== pallet || delivered) return false;
        if (key === cfg.dock)
          return (
            loadedRows === 0 &&
            !docked &&
            raised(receiveHeight) &&
            physics.hasSupport(idFor(pallet), cfg.pallet_line[0] + "/surface")
          );
        return (
          (key === cfg.exit || r.behavior === "release_material") &&
          !docked &&
          full() &&
          retracted() &&
          raised(outHeight) &&
          (r.behavior === "release_material"
            ? palletDrive.completedAt(pallet, cfg.exit)
            : physics.hasSupport(idFor(pallet), cfg.deck + "/surface"))
        );
      }
      if (r.device === cfg.lift) {
        const h = (r.arguments.move_to_level as { value: number }).value;
        return (
          heldAtDock() &&
          retracted() &&
          ((Math.abs(h - loadHeight) < 1e-6 && !loadedRows) ||
            (Math.abs(h - outHeight) < 1e-6 && full()))
        );
      }
      const travel = (r.arguments.position_m as { value: number }).value,
        row = cfg.rows[loadedRows];
      return (
        heldAtDock() &&
        raised(loadHeight) &&
        (travel === 0
          ? loadedRows > 0 && !retracted()
          : row &&
            Math.abs(cfg.strokes[loadedRows] - travel) < 0.002 &&
            retracted() &&
            row.every((m, i) => staged.has(m) && atColumn(m, i)))
      );
    }
    const providers = new ConditionProviders(),
      actions: ActionBinding[] = [];
    for (const call of c.bundle.calls) {
      if (
        actions.some(
          (a) => a.device === call.device && a.behavior === call.behavior,
        )
      )
        continue;
      const drive = drives.find((d) => d.id === call.device);
      if (!drive?.supports(call.behavior))
        throw new Error("未配置排装驱动 " + call.device + "." + call.behavior);
      const d = device(drive.id),
        stop = drive.id + "/" + call.behavior + ".stopped";
      providers.register(stop, { evaluate: () => drive.isStopped() });
      const binding = bindDeviceBehavior(drive.id, d.contract, call.behavior, {
        parameters: d.parameters,
        contractVersion: String(d.contract.version),
        stopped: [stop],
        resources: () => [],
        validatePayload: () => {},
      });
      for (const key of [...binding.preconditions, ...binding.authorization])
        providers.register(key, {
          evaluate: (ctx) =>
            !!ctx.request &&
            drive.isStopped() &&
            !!allowed(ctx.request as ActionRequest),
        });
      for (const key of binding.sustaining)
        providers.register(key, { evaluate: () => !closing });
      for (const key of binding.completion)
        providers.register(key, {
          evaluate: (ctx) =>
            !!ctx.request &&
            complete.has(ctx.request.requestId) &&
            ctx.requestState?.outcome === "succeeded",
        });
      actions.push(binding);
    }
    const definitions = [
      { key: "world/state", provider: "physics" },
      ...[cfg.roller, cfg.deck].flatMap((id) =>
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
    const axes: DeviceActionPort = {
      id: "@row-loader",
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
        push.stop();
        lift.stop();
      },
      isStopped: () => push.settled && lift.settled,
      beforePhysics(dt, t) {
        tick = t;
        admit();
        lift.step(dt);
        push.step(dt);
        physics.moveKinematicBody!(
          deck.id,
          {
            position: [
              deck.position[0],
              cfg.surfaceRest + lift.position,
              deck.position[2],
            ],
            rotation: deck.rotation,
            velocity: [0, 0, 0],
          },
          dt,
        );
        physics.moveKinematicBody!(
          cfg.blade.id,
          {
            position: [
              cfg.blade.position[0],
              cfg.blade.position[1],
              cfg.blade.position[2] - push.position,
            ],
            rotation: cfg.blade.rotation,
            velocity: [0, 0, 0],
          },
          dt,
        );
      },
      afterPhysics(_dt, t) {
        tick = t;
        const row = cfg.rows[loadedRows];
        if (
          !closing &&
          docked &&
          push.velocity > 0.02 &&
          row?.every((id) => staged.has(id) && pose(id).velocity[2] < -0.02)
        )
          simultaneousPushTicks++;

        if (
          !closing &&
          !docked &&
          !loadedRows &&
          !delivered &&
          Math.abs(pose(pallet).velocity[0]) > 0.03 &&
          physics.isBodyActive!(idFor(all[0])) &&
          Math.abs(pose(all[0]).velocity[0]) > 0.03
        )
          overlapTicks++;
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
              bodies,
              records: [...receipts],
              admitted: nextAdmission,
              staged: [...staged],
              loaded: [...loaded],
              loadedRows,
              docked,
              delivered,
              overlapTicks,
              stroke: actualPush(),
              height: actualLift() + cfg.liftModel.rest_surface_height_m,
              tick: t,
            },
          },
        ];
      },
      drainObservations: () => pending.splice(0),
    };
    drives.unshift(axes);
    providers.register("row-loading/delivered", {
      evaluate: () =>
        !closing &&
        delivered &&
        fullInventory() &&
        overlapTicks > 0 &&
        drives.every((d) => d.isStopped()),
    });
    function fullInventory() {
      return (
        loaded.size === all.length &&
        loadedRows === cfg.goal.all[0].rows.length &&
        staged.size === 0 &&
        receipts.filter((r) => r.device === cfg.pusher && r.members).length ===
          loadedRows &&
        receipts
          .filter((r) => r.device === cfg.pusher && r.members)
          .every(
            (r, i) =>
              JSON.stringify(r.members) ===
              JSON.stringify(cfg.goal.all[0].rows[i]),
          )
      );
    }
    const scope: Record<string, unknown> = { task: c.task };
    for (const d of c.devices.values()) {
      scope[d.instance_id] = d.instance_id;
      for (const key of Object.keys(d.locations)) scope[key] = key;
    }
    const signals = new SignalRegistry(
      runId,
      [...c.devices.values()].flatMap((d) =>
        signalLayoutFromContract(sceneId, d.instance_id, d.contract),
      ),
    );
    const process = bindProcess(c.root, {
      actions,
      providers,
      scope,
      readers: { subject_id: (args) => c.subjectIds.get(String(args[0]))! },
      finalization: ["row-loading/delivered"],
    });
    for (const d of drives) d.beforePhysics(1 / 60, 0);
    physics.step(1 / 60);
    for (const d of drives) d.afterPhysics(1 / 60, 0);
    signals.publishFeedback(
      drives.flatMap((d) => d.drainSignals()),
      0,
    );
    observations.publish(
      drives.flatMap((d) => d.drainObservations?.() ?? []),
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
        drives,
        observations,
      ),
    };
  } catch (e) {
    physics.dispose();
    throw e;
  }
}
