/** Browser-only measurement fixture. No injection hooks are exposed by the workbench. */
import { createRoot } from "react-dom/client";
import { TerminalPanel } from "../../src/features/terminal/TerminalPanel";
import { RunFeedback } from "../../src/features/agent/RunFeedback";
import { useWorkspace } from "../../src/stores/workspace";
import { watchProgram } from "../../src/services/runtimeJournal";
import type {
  SceneRuntimeProgram,
  SceneRuntimeSnapshot,
} from "../../src/runtime/engine/SceneRuntimeProgram";
import type {
  ActionEffect,
  ActionFeedback,
} from "../../src/contracts/scheduler";

useWorkspace.getState().initialize();
useWorkspace.setState({ dock: "terminal", dockOpen: true });
createRoot(document.getElementById("rt")!).render(
  <>
    <RunFeedback />
    <div style={{ height: 520 }}>
      <TerminalPanel />
    </div>
  </>,
);

function receiver(runId: string) {
  let capture: Parameters<SceneRuntimeProgram["observe"]>[0];
  watchProgram({
    runId,
    sceneInstanceId: "S08",
    observe: (cb: typeof capture) => {
      capture = cb;
    },
    needsStep: () => false,
  } as unknown as SceneRuntimeProgram);
  return (tick: number, fail = false) => {
    const activationId = "turn/" + tick;
    const request = {
      activationId,
      runId,
      requestId: String(tick),
      device: "T1",
      behavior: "rotate_to_station",
      subjectId: "M01",
      arguments: { angleTag: 180 },
    };
    const effects: ActionEffect[] = [{ kind: "submit", request }];
    const feedback: ActionFeedback[] = [
      { ...request, status: "accepted" },
      {
        ...request,
        status: fail ? "failed" : "succeeded",
        reason: fail ? "定位超时" : undefined,
      },
    ];
    capture(
      {
        sceneInstanceId: "S08",
        runId,
        tick,
        status: fail ? "failed" : "running",
        error: fail ? "定位超时" : undefined,
        observations: { samples: {} },
        process: {
          activations: [
            {
              node: "index_to_robot",
              id: activationId,
              requestId: String(tick),
              blockedBy: [],
              state: fail ? "failed" : "running",
            },
          ],
          resources: {},
        },
      } as unknown as SceneRuntimeSnapshot,
      effects,
      feedback,
    );
  };
}
const next = () =>
  new Promise<void>((resolve) =>
    requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
  );
async function measure(delay: number) {
  const events = receiver(crypto.randomUUID());
  const visible: number[] = [],
    faults: number[] = [];
  for (let i = 1; i <= 40; i++) {
    events(i);
    await next();
    const rows = Array.from(
      document.querySelectorAll<HTMLElement>("[data-event]"),
    ).slice(-3);
    for (const row of rows)
      visible.push(Date.now() - Number(row.dataset.created));
  }
  for (let i = 41; i <= 220; i++) events(i);
  await next();
  for (let i = 1; i <= 10; i++) {
    const id = crypto.randomUUID(),
      inject = receiver(id);
    if (delay)
      setTimeout(
        () => performance.mark("delayed-agent-explanation-" + id),
        delay,
      );
    const at = performance.now();
    inject(i, true);
    await next();
    const node = document.querySelector('[data-run="' + id + '"] [role=alert]');
    if (
      !node?.textContent?.includes("定位超时") ||
      !node.textContent.includes("定位设备") ||
      !node.getBoundingClientRect().height
    )
      throw Error("首报或定位缺失");
    faults.push(performance.now() - at);
  }
  visible.sort((a, b) => a - b);
  return {
    samples: visible.length,
    p95: visible[Math.ceil(visible.length * 0.95) - 1],
    faults,
    delay,
  };
}
Object.assign(window, { measure });
