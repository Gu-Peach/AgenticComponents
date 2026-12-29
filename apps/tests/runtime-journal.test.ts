import { describe, it, expect } from "vitest";
import { SignalRegistry, ConditionProviders } from "@/runtime/signals";
import type { ActionFeedback, ActionRequest } from "@/contracts/scheduler";
import type { DeviceActionPort } from "@/runtime/adapters/scene/DeviceActionPort";
import { bindProcess } from "@/domain/runtime/bindProcess";
import { SceneRuntimeProgram } from "@/runtime/engine/SceneRuntimeProgram";
import { watchProgram, useJournal } from "@/services/runtimeJournal";
import type { ProcessNode } from "@/contracts/process-ir";
import { useWorkspace } from "@/stores/workspace";

function fixture(mode: "ok" | "timeout" | "stale" | "loss" | "unstopped") {
  useWorkspace.getState().initialize();
  const id = crypto.randomUUID();
  const signals = new SignalRegistry(id, []);
  const providers = new ConditionProviders();
  let alive = true;
  providers.register("done", { evaluate: () => true });
  providers.register("alive", { evaluate: () => alive });
  providers.register("stopped", { evaluate: () => mode !== "unstopped" });
  const action = (n: number): ProcessNode => ({
    kind: "invoke",
    id: "index_" + n,
    device: { kind: "ref", name: "T1" },
    behavior: "index",
    arguments: {},
  });
  const root: ProcessNode = {
    kind: "seq",
    id: "sequence",
    children: Array.from({ length: mode === "ok" ? 200 : 2 }, (_, i) =>
      action(i),
    ),
  };
  const process = bindProcess(root, {
    scope: { T1: "T1" },
    providers,
    actions: [
      {
        device: "T1",
        behavior: "index",
        resources: () => [],
        preconditions: [],
        authorization: [],
        sustaining: ["alive"],
        completion: ["done"],
        release: [],
        stopped: ["stopped"],
        validateArguments() {},
      },
    ],
    deadlines: {
      preconditions: 3,
      acceptance: 4,
      execution: 5,
      stop: 4,
      collection: 3,
      finalization: 4,
    },
    finalization: ["done"],
  });
  const events: ActionFeedback[] = [];
  const sent: ActionRequest[] = [];
  const driver: DeviceActionPort = {
    id: "T1",
    supports: () => true,
    prepare: () => [],
    prepareCancel: () => [],
    prepareStop: () => [],
    drainSignals: () => [],
    submit(r) {
      sent.push(r);
      events.push({ ...r, status: "accepted" });
      if (mode === "ok") events.push({ ...r, status: "succeeded" });
      if (mode === "stale")
        events.push({ ...r, status: "succeeded", runId: "previous" });
      if (mode === "loss") alive = false;
    },
    cancel(r) {
      if (mode !== "unstopped") events.push({ ...r, status: "stopped" });
    },
    beforePhysics() {},
    afterPhysics() {},
    requestStop() {},
    isStopped: () => mode !== "unstopped",
    dispose() {},
    drainFeedback: () => events.splice(0),
  };
  const program = new SceneRuntimeProgram(
    "cell",
    id,
    process,
    signals,
    { step() {}, dispose() {} },
    [driver],
  );
  watchProgram(program);
  program.start();
  for (let i = 0; i < 2500 && program.needsStep(); i++) program.advance(1 / 60);
  return { program, sent, run: useJournal.getState().current! };
}

describe("per-request terminal and Agent feedback", () => {
  it("does not lose same-frame receipts or events after 500 records", () => {
    const { program, run, sent } = fixture("ok");
    expect(program.snapshot().status).toBe("succeeded");
    expect(sent.length).toBe(200);
    for (const type of ["submit", "accepted", "succeeded"])
      expect(run.events.filter((e) => e.type === type)).toHaveLength(200);
    expect(new Set(run.events.map((e) => e.eventId)).size).toBe(
      run.events.length,
    );
    expect(run.events.length).toBeGreaterThan(600);
    expect(run.events.every((r, i) => r.seq === i + 1)).toBe(true);
    program.dispose();
  });
  it.each(["timeout", "stale", "loss", "unstopped"] as const)(
    "blocks the successor and reports %s",
    (mode) => {
      const { program, run, sent } = fixture(mode);
      expect(sent).toHaveLength(1);
      expect(run.fault).toMatchObject({
        actor: "T1",
        requestId: "1",
        node: "index_0",
      });
      expect(run.events.some((r) => r.type === "succeeded")).toBe(false);
      expect(run.status).toBe(
        mode === "unstopped" ? "attention_required" : "failed",
      );
      expect(run.verified).toBe(false);
      expect(() => program.start()).toThrow();
      if (mode !== "unstopped") program.dispose();
    },
  );
});
