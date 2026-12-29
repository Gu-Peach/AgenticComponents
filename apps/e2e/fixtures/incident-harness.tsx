/** Exercise production components with a real WASM world and a withheld PLC reply.
 * Only the Playwright page loads this bundle. Production has no fault-injection switch. */
import "../../src/app/globals.css";
import "../../src/styles/panels.css";
import { createRoot } from "react-dom/client";
import WorkspaceClient from "../../src/features/workspace/WorkspaceClient";
import { TableIndexAdapter } from "../../src/devices/rotary_table/behavior";
import { sceneRuntimeController as controller } from "../../src/services/SceneRuntimeController";
import { useJournal } from "../../src/services/runtimeJournal";
import { useWorkspace } from "../../src/stores/workspace";
import { useDisplay } from "../../src/stores/display";

const drain = TableIndexAdapter.prototype.drainFeedback;
let withhold = false;
TableIndexAdapter.prototype.drainFeedback = function () {
  const feedback = drain.call(this);
  return withhold
    ? feedback.filter((f) => f.status === "failed" || f.status === "stopped")
    : feedback;
};
const next = () =>
  new Promise<void>((done) => requestAnimationFrame(() => done()));
const firstVisible: Record<string, number> = {};
const observed = new Map<string, number>();
const created = new Map<string, number>();
const latency = new Map<string, number>();
let clocked = false;
let pending: Promise<void> | undefined;
let explanationMs = 0;
let backEndDelay = 0;

useJournal.subscribe(({ current }) => {
  if (clocked && current) {
    for (const e of current.events) {
      if (e.level !== "error" && !created.has(e.eventId))
        created.set(e.eventId, performance.now());
    }
  }
  if (current?.fault && !observed.has(current.runId)) {
    observed.set(current.runId, performance.now());
    if (clocked) {
      const start = performance.now();
      pending = fetch("/diagnosis-fixture?ms=" + backEndDelay)
        .then((r) => r.text())
        .then(() => {
          explanationMs = performance.now() - start;
        });
    }
  }
});
function monitor() {
  const run = useJournal.getState().current;
  if (
    clocked &&
    run &&
    !useDisplay.getState().full &&
    created.size > latency.size
  ) {
    const log = document.querySelector<HTMLElement>('[role="log"]');
    if (log) {
      const rect = log.getBoundingClientRect();
      for (const el of log.querySelectorAll<HTMLElement>("[data-event]")) {
        const id = el.dataset.event!;
        if (!created.has(id) || latency.has(id)) continue;
        const box = el.getBoundingClientRect();
        if (box.height > 0 && box.top < rect.bottom && box.bottom > rect.top)
          latency.set(id, performance.now() - created.get(id)!);
      }
    }
  }
  if (run?.fault && !firstVisible[run.runId]) {
    const notices = [...document.querySelectorAll<HTMLElement>("[role=alert]")];
    const fault = run.fault;
    if (
      notices.some(
        (n) => n.offsetHeight && n.textContent?.includes(fault.message),
      )
    ) {
      firstVisible[run.runId] = performance.now() - observed.get(run.runId)!;
    }
  }
  requestAnimationFrame(monitor);
}
monitor();
async function simulate(failure: boolean, screen: boolean, delay?: number) {
  clocked = delay !== undefined;
  pending = undefined;
  backEndDelay = delay ?? 0;
  created.clear();
  latency.clear();
  explanationMs = 0;
  const s = useWorkspace.getState();
  const scene = s.project?.scenePackages?.find((p) => p.id === s.activeSceneId);
  if (!scene) throw Error("scene not installed");
  const id = scene.id;
  if (controller.snapshot(id)) controller.detach(id);
  withhold = failure;
  useWorkspace.setState({ dock: "terminal", dockOpen: true });
  useDisplay.setState({ right: "agent", view: "scene", script: null });
  const runId = await controller.prepare(scene, "validation");
  if (!runId) throw Error("not prepared");
  const rate = controller.getPlaybackRate(id);
  if (clocked && (rate !== 1 || document.hidden))
    throw Error("需要前台工作台 1× 播放");
  const started = performance.now();
  controller.start(id);
  const current = () => useJournal.getState().current!;
  if (clocked) {
    while (["running", "stopping"].includes(current().status)) {
      if (document.hidden || performance.now() - started > 1200000)
        throw Error("页面不在前台或仿真超时");
      await next();
    }
    await pending;
  } else
    for (
      let n = 0;
      n < 20000 && ["running", "stopping"].includes(current().status);
      n++
    ) {
      controller.step(id, 1 / 60);
      if (n % 150 === 149 || current().fault) await next();
    }
  await next();
  await next();
  await next();
  if (current().runId !== runId) throw Error("unexpected session");
  const state = controller.snapshot(id)!;
  return {
    runId,
    screen,
    full: useDisplay.getState().full,
    status: state.status,
    delivered: current().delivered,
    verified: current().verified,
    resources: Object.keys(state.process.resources),
    tick: state.tick,
    events: current().events,
    fault: current().fault,
    latency: firstVisible[runId],
    terminal: [...latency.values()],
    created: created.size,
    rate,
    delay,
    explanationMs,
    wallMs: performance.now() - started,
    jobId: current().jobId,
  };
}
Object.assign(window, { simulate });
createRoot(document.getElementById("rt")!).render(<WorkspaceClient />);
