import type {
  ActionBinding,
  ActionRequest,
  SchedulerDeadlines,
} from "@/contracts/scheduler";
import type { CompiledSceneRuntime } from "@/contracts/scene-execution";
import type { SceneWorld } from "@/runtime/engine/SceneWorldStepper";
import type { DeviceActionPort } from "@/runtime/adapters/scene/DeviceActionPort";
import {
  bindDeviceBehavior,
  signalLayoutFromContract,
} from "@/domain/runtime/bindDeviceBehavior";
import { bindProcess } from "@/domain/runtime/bindProcess";
import {
  ConditionProviders,
  ObservationRegistry,
  SignalRegistry,
} from "@/runtime/signals";
import { SceneRuntimeProgram } from "@/runtime/engine/SceneRuntimeProgram";

/** Bind published actions to per-request physical evidence, and publish the first fixed-step observation. */
export function createObservedCellProgram({
  sceneId,
  runId,
  compiled: c,
  physics,
  drives,
  observations,
  ready,
  completed,
  sustaining,
  goalKey,
  goalReached,
  deadlines,
  signalDevices,
}: {
  sceneId: string;
  runId: string;
  compiled: CompiledSceneRuntime;
  physics: SceneWorld;
  drives: DeviceActionPort[];
  observations: ObservationRegistry;
  ready: (request: ActionRequest) => boolean;
  completed: ReadonlySet<string>;
  sustaining: () => boolean;
  goalKey: string;
  goalReached: () => boolean;
  deadlines?: Partial<SchedulerDeadlines>;
  signalDevices?: ReadonlySet<string>;
}) {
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
      throw new Error("设备无法执行 " + call.device + "." + call.behavior);
    const d = c.devices.get(drive.id)!,
      stop = drive.id + "/" + call.behavior + ".stopped";
    providers.register(stop, { evaluate: () => drive.isStopped() });
    const binding = bindDeviceBehavior(drive.id, d.contract, call.behavior, {
      parameters: d.parameters,
      contractVersion: String(d.contract.version),
      stopped: [stop],
      resources: () => [],
      validatePayload: (payload) => {
        if (
          payload &&
          (payload as { binding: string }).binding !==
            drive.id + "." + call.behavior
        )
          throw new Error("动作载荷绑定错误");
      },
    });
    for (const key of [...binding.preconditions, ...binding.authorization])
      providers.register(key, {
        evaluate: (ctx) =>
          !!ctx.request &&
          drive.isStopped() &&
          ready(ctx.request as ActionRequest),
      });
    for (const key of binding.sustaining)
      providers.register(key, { evaluate: sustaining });
    for (const key of binding.completion)
      providers.register(key, {
        evaluate: (ctx) =>
          !!ctx.request &&
          completed.has(ctx.request.requestId) &&
          ctx.requestState?.outcome === "succeeded",
      });
    actions.push(binding);
  }
  providers.register(goalKey, { evaluate: goalReached });
  const scope: Record<string, unknown> = { task: c.task };
  for (const d of c.devices.values()) {
    scope[d.instance_id] = d.instance_id;
    for (const k of Object.keys(d.locations)) scope[k] = k;
  }
  const signals = new SignalRegistry(
    runId,
    [...c.devices.values()].filter(d=>!signalDevices || signalDevices.has(d.instance_id)).flatMap((d) =>
      signalLayoutFromContract(sceneId, d.instance_id, d.contract),
    ),
  );
  const program = bindProcess(c.root, {
    scope,
    actions,
    providers,
    readers: { subject_id: (args) => c.subjectIds.get(String(args[0]))! },
    deadlines,
    finalization: [goalKey],
  });
  for (const drive of drives) drive.beforePhysics(1 / 60, 0);
  physics.step(1 / 60);
  for (const drive of drives) drive.afterPhysics(1 / 60, 0);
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
      program,
      signals,
      physics,
      drives,
      observations,
    ),
  };
}
