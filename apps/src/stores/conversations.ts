"use client";
import { create } from "zustand";
import type {
  Features,
  Frame,
  Prompt,
  ThreadInfo,
  Report,
} from "@/contracts/assistant";
import {
  action,
  assistantApi,
  readAssistant,
} from "@/services/assistantStream";
import {
  respond,
  jobUpdate,
  sceneContext,
  launch,
  checkedProgram,
  runSummary,
} from "@/services/assistantActions";
import { useJournal } from "@/services/runtimeJournal";
import { defaultOrder, projectKey, useJobs } from "./jobs";
import { useWorkspace } from "./workspace";

export type WebMode = "off" | "auto" | "required" | "session";
interface Store {
  specialists?: boolean;
  id: string;
  active?: string;
  draft: string;
  features?: Features;
  events: Frame[];
  temp: Record<string, string>;
  history: ThreadInfo[];
  web: WebMode;
  show: boolean;
  deep: boolean;
  attach: boolean;
  error?: string;
  claiming?: string;
}
export const useConversation = create<Store>(() => ({
  id: "",
  draft: "",
  events: [],
  temp: {},
  history: [],
  web: "off",
  show: false,
  deep: false,
  attach: true,
}));
const get = useConversation.getState,
  set = useConversation.setState;
const alertError = (e: unknown) =>
  set({ error: e instanceof Error ? e.message : "助手连接中断" });
const name = "ac.assistant.lastThread";
let queuedStop: string | undefined;
let init: Promise<void> | undefined;
export function bootAssistant() {
  return (init ??= (async () => {
    const features: Features = await (
      await assistantApi("capabilities")
    ).json();
    set({ features });
    const last = sessionStorage.getItem(name);
    if (last && features.enabled) await openThread(last);
    else newThread();
  })().catch((e) => {
    init = undefined;
    alertError(e);
  }));
}
export function newThread() {
  if (get().active) return;
  const id = crypto.randomUUID();
  sessionStorage.removeItem(name);
  set({
    id,
    events: [],
    temp: {},
    web: "off",
    show: false,
    deep: false,
    draft: "",
    error: undefined,
  });
}
export async function refreshHistory() {
  try {
    set({ history: await (await assistantApi("threads")).json() });
  } catch (e) {
    alertError(e);
  }
}
export async function removeThread(id: string) {
  try {
    await assistantApi("threads/" + id, "DELETE");
    if (get().id === id) newThread();
    await refreshHistory();
  } catch (e) {
    alertError(e);
  }
}
export async function openThread(id: string) {
  if (get().active) return;
  try {
    const data = await (await assistantApi("threads/" + id)).json();
    if (get().active) return;
    sessionStorage.setItem(name, id);
    set({
      id,
      events: data.events,
      active: data.active,
      web: "off",
      show: false,
      temp: {},
      draft: "",
      error: undefined,
    });
    if (data.active) await receive(id, data.active);
  } catch (e) {
    newThread();
    alertError(e);
  }
}
export function showThinking(show: boolean) {
  set({ show, ...(!show ? { temp: {} } : {}) });
}
export async function stopResponse(cancelJob = false) {
  const { active, id, events } = get();
  if (!active) return;
  // The submit fetch can be in flight before the server has registered its turn.
  // Do not send a cancellation against a stale or not-yet-created controller.
  if (
    !cancelJob &&
    !events.some((e) => e.turnId === active && e.type === "user")
  ) {
    queuedStop = active;
    return;
  }
  const started = events.findLast(
    (e) => e.turnId === active && e.type === "job.started",
  );
  try {
    await action(
      { turnId: active, threadId: id },
      cancelJob && started?.jobId
        ? { type: "cancel", jobId: started.jobId }
        : { type: "stop" },
    );
  } catch (e) {
    alertError(e);
  }
}
async function accept(f: Frame) {
  if (f.threadId !== get().id) return;
  if (f.type === "thinking.delta") {
    if (get().show && get().active === f.turnId)
      set((s) => ({
        temp: {
          ...s.temp,
          [f.turnId]: (s.temp[f.turnId] ?? "") + (f.text ?? ""),
        },
      }));
    return;
  }
  if (f.type === "client.request") {
    let value: unknown, error: string | undefined;
    try {
      value = await respond(f);
    } catch (e) {
      error = e instanceof Error ? e.message : "无法读取工作台";
    }
    // JSON.stringify drops undefined. A failed tool still needs a complete
    // acknowledgement so the worker does not wait for an absent second reply.
    await action(f, {
      type: "respond",
      callId: f.callId!,
      value: value ?? null,
      error: error?.slice(0, 500),
    });
    return;
  }
  const last = get().events.at(-1)?.seq ?? 0;
  if (f.seq <= last) return;
  if (f.seq !== last + 1) throw Error("会话事件存在缺口");
  if (f.type === "user") sessionStorage.setItem(name, f.threadId);
  set((s) => ({ events: [...s.events, f] }));
  if (f.type === "user" && queuedStop === f.turnId) {
    queuedStop = undefined;
    void stopResponse();
  }
  if (f.type.startsWith("job.")) {
    try {
      await jobUpdate(f);
    } catch (e) {
      alertError(e);
    }
  }
}
async function receive(id: string, turnId: string, response?: Response) {
  let failure: unknown;
  try {
    for (let retry = 0; retry < 4; retry++) {
      if (get().id !== id) return;
      try {
        const from = get().events.at(-1)?.seq ?? 0;
        const r =
          retry === 0 && response
            ? response
            : await assistantApi("threads/" + id + "/events?after=" + from);
        await readAssistant(r, accept);
        if (
          get().events.some(
            (e) => e.turnId === turnId && e.type === "turn.ended",
          )
        )
          return;
        failure = Error("回复中断，可从历史记录重新查看");
      } catch (e) {
        failure = e;
      }
      await new Promise((done) => setTimeout(done, 350 * (retry + 1)));
    }
    throw failure;
  } finally {
    if (queuedStop === turnId) queuedStop = undefined;
    if (get().active === turnId) set({ active: undefined });
  }
}
export async function send(
  scope: Prompt["scope"] = "auto",
  override?: string,
  caseId?: string,
  failureRun?: string,
) {
  const s = get();
  if (!s.id || s.active || s.claiming) return;
  const text =
    (override ?? s.draft).trim() ||
    (scope === "plan" || scope === "run" ? defaultOrder() : "");
  if (!text) return;
  const scene = sceneContext();
  // Only user-authored chat messages can use search. A running job, a
  // shortcut, or an automatic failure report never inherits the permission.
  const web =
    !failureRun &&
    !override &&
    (scope === "auto" || scope === "read") &&
    s.web !== "off" &&
    !!s.features?.web &&
    (s.features.tools || s.features.structured);
  if (scope !== "auto" && scope !== "read" && (!scene.loaded || !s.attach)) {
    set({ error: "请先加载场景并开启现场引用" });
    return;
  }
  const p: Prompt = {
    failureRun,
    text,
    scope,
    specialists: !!s.specialists,
    reuse: !!override && ["run", "build"].includes(scope),
    turnId: crypto.randomUUID(),
    threadId: s.id,
    web,
    ...(web && s.web === "required" ? { webRequired: true } : {}),
    show: s.show,
    deep: s.deep,
    attach: s.attach,
    scene,
    caseId,
  };
  set({ active: p.turnId, error: undefined });
  try {
    const res = await assistantApi("turns", "POST", p);
    set((now) => ({
      web: now.id === s.id && now.web === "session" ? "session" : "off",
      draft: !override && now.draft === s.draft ? "" : now.draft,
    }));
    await receive(s.id, p.turnId, res);
  } catch (e) {
    set({ active: undefined });
    alertError(e);
  }
}

async function sync(id: string) {
  if (id !== get().id) return;
  const data = await (await assistantApi("threads/" + id)).json();
  if (
    !get().active &&
    get().id === id &&
    data.events.length >= get().events.length
  )
    set({ events: data.events });
}
function bindRun(frame: Frame, runId: string) {
  const id = frame.approval!.id;
  let last = "",
    sending = false,
    next: Report | undefined;
  const sendReport = async () => {
    if (sending) return;
    sending = true;
    try {
      while (next) {
        const report = next;
        next = undefined;
        await action(frame, { type: "runtime", id, report });
        if (!get().active) await sync(frame.threadId);
        if (
          report.status === "failed" &&
          !frame.approval?.replaces &&
          get().attach &&
          get().id === frame.threadId &&
          frame.key === projectKey()
        ) {
          const retryWhenFree = () => {
            if (get().active || get().claiming) return false;
            if (
              get().id === frame.threadId &&
              frame.key === projectKey() &&
              get().attach &&
              useJournal.getState().current?.runId === runId
            )
              void send("auto", "运行故障回执 " + runId, undefined, runId);
            return true;
          };
          if (!retryWhenFree()) {
            const unsubscribe = useConversation.subscribe(() => {
              if (!get().active && !get().claiming) {
                unsubscribe();
                retryWhenFree();
              }
            });
          }
        }
      }
    } catch (e) {
      alertError(e);
    } finally {
      sending = false;
    }
  };
  const notify = () => {
    const run = useJournal.getState().current;
    if (!run || run.runId !== runId) {
      off();
      return;
    }
    const key = [
      run.status,
      run.delivered,
      run.verified,
      run.fault?.eventId,
    ].join(":");
    if (last === key) return;
    last = key;
    next = runSummary(run);
    void sendReport();
    if (["failed", "cancelled", "succeeded"].includes(run.status)) off();
  };
  const off = useJournal.subscribe(notify);
  notify();
}
export async function decide(frame: Frame, confirmed: boolean) {
  const a = frame.approval;
  if (!a || get().claiming || get().active || frame.threadId !== get().id)
    return;
  set({ claiming: a.id, error: undefined });
  try {
    if (!confirmed) await action(frame, { type: "reject", id: a.id });
    else {
      const result = checkedProgram(frame);
      await action(frame, {
        type: "confirm",
        id: a.id,
        key: projectKey(),
        programHash: result.program!.hash,
        snapshotHash: result.snapshotHash,
        jobId: result.jobId,
      });
      const run = await launch(frame);
      bindRun(frame, run.runId);
    }
  } catch (e) {
    alertError(e);
  } finally {
    await sync(frame.threadId).catch(alertError);
    set({ claiming: undefined });
  }
}
export function canAct(f: Frame) {
  return (
    f.key === projectKey() &&
    !useWorkspace.getState().documentLocked &&
    !useJobs.getState().busy
  );
}
