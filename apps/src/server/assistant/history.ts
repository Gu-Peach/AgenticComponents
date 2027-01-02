import { randomUUID } from "node:crypto";
import { readdirSync, existsSync, unlinkSync } from "node:fs";
import path from "node:path";
import {
  uuid,
  type Frame,
  type NewFrame,
  type Prompt,
  type Approval,
  type ThreadInfo,
  type RequestKind,
} from "@/contracts/assistant";
import { readJson, saveJson, root } from "./usage";

export type Work = {
  submitted?: string;
  target?: "deliver" | "plan" | "build";
  note?: string;
  trialLimitMs?: number;
  revision?: import("@/contracts/assistant").Approval["replaces"];
  key: string;
  order: string;
  planId?: string;
  jobId?: string;
  draft?: string;
  scope?: Prompt["scope"];
};
type Saved = {
  id: string;
  name: string;
  updated: number;
  events: Frame[];
  work?: Work;
  approval?: Approval & { page: string; turnId: string; runId?: string };
  active?: string;
};
export type Session = Saved & {
  owner: string;
  listeners: Set<(frame: Frame) => void>;
  turn?: Turn;
};
export type Turn = {
  interpretation?: import("./intake").Interpretation;
  target?: Work["target"];
  amended?: boolean;
  trialLimitMs?: number;
  diagnosed?: string;
  seenActors?: Set<string>;
  candidates?: string[];
  outlets?: string[];
  pairing?: import("@/contracts/assistant").ResultBlock["pairing"];
  delivery?: boolean;
  p: Prompt;
  session: Session;
  page: string;
  abort: AbortController;
  jobId?: string;
  pending: Map<string, (value: unknown, error?: string) => void>;
  emit: (e: NewFrame) => void;
};
const state = globalThis as typeof globalThis & {
  acChats?: Map<string, Session>;
};
const chats = (state.acChats ??= new Map<string, Session>());
function dir(owner: string) {
  return path.join(
    /* turbopackIgnore: true */ root,
    "threads",
    uuid.parse(owner),
  );
}
function filename(owner: string, id: string) {
  return path.join(dir(owner), uuid.parse(id) + ".json");
}
export function save(s: Session) {
  const { id, name, updated, events, work, approval, active } = s;
  saveJson(filename(s.owner, s.id), {
    id,
    name,
    updated,
    events,
    work,
    approval,
    active,
  });
}
export function session(owner: string, id: string, create = false) {
  const key = owner + "/" + id;
  const known = chats.get(key);
  if (known) return known;
  const prior = readJson<Saved>(filename(owner, id));
  if (!create && !prior) throw Error("找不到本工作区会话");
  const s: Session = {
    owner,
    id,
    name: "新会话",
    updated: Date.now(),
    events: [],
    ...prior,
    listeners: new Set(),
  };
  chats.set(key, s);
  if (s.active) {
    const interrupted = s.active;
    s.active = undefined;
    if (s.approval?.state === "pending") s.approval.state = "expired";
    emit(s, interrupted, s.events.at(-1)?.key ?? "", {
      type: "turn.ended",
      text: "服务重启，原回复已中断。请先核对已提交的作业。",
    });
    save(s);
  }
  return s;
}
export function summary(s: Saved): ThreadInfo {
  return {
    id: s.id,
    name: s.name,
    updated: s.updated,
    active: s.active,
    count: s.events.filter((f) => f.type === "usage.updated").length,
  };
}
export function history(owner: string) {
  if (!existsSync(dir(owner))) return [];
  return readdirSync(dir(owner))
    .filter((x) => x.endsWith(".json"))
    .map((x) => summary(session(owner, x.slice(0, -5))))
    .sort((a, b) => b.updated - a.updated);
}
export function remove(s: Session) {
  if (
    s.turn ||
    (s.approval?.state === "claimed" &&
      !s.events.some(
        (e) =>
          e.report &&
          e.report.jobId === s.approval?.jobId &&
          ["failed", "succeeded", "cancelled"].includes(e.report.status),
      ))
  )
    throw Error("任务仍在进行，暂不能删除");
  unlinkSync(filename(s.owner, s.id));
  chats.delete(s.owner + "/" + s.id);
}
export function emit(s: Session, turnId: string, key: string, event: NewFrame) {
  const ephemeral =
    event.type === "thinking.delta" ||
    event.type === "client.request" ||
    event.type === "thinking.clear";
  const f: Frame = {
    ...event,
    threadId: s.id,
    turnId,
    key,
    at: Date.now(),
    seq: ephemeral ? 0 : s.events.length + 1,
  };
  if (!ephemeral) {
    s.updated = f.at;
    s.events.push(f);
    if (!["message.delta", "job.progress"].includes(f.type)) {
      try {
        save(s);
      } catch {
        s.events.pop();
        throw Error(
          "会话记录无法落盘，已保留临时文件。请核对现有作业，避免重复提交。",
        );
      }
    }
  }
  for (const send of [...s.listeners]) send(f);
}
export function begin(s: Session, page: string, p: Prompt): Turn {
  if (s.turn) throw Error("请等待本轮回复完成");
  const turn: Turn = {
    p,
    page,
    session: s,
    abort: new AbortController(),
    pending: new Map(),
    emit: (e) => emit(s, p.turnId, p.scene.key, e),
  };
  if (!s.events.length) s.name = p.text.slice(0, 42);
  s.turn = turn;
  s.active = p.turnId;
  turn.emit({
    type: p.failureRun ? "runtime.failure" : "user",
    text: p.text,
    webMode:
      !p.web || p.failureRun ? "off" : p.webRequired ? "required" : "auto",
  });
  return turn;
}
export function finish(t: Turn, reason?: string) {
  const s = t.session;
  s.active = undefined;
  s.turn = undefined;
  for (const respond of t.pending.values()) respond(null, "本轮已结束");
  t.emit({ type: "turn.ended", text: reason });
}
export function askBrowser(
  t: Turn,
  prompt: RequestKind,
  args?: Record<string, string>,
) {
  t.abort.signal.throwIfAborted();
  const callId = randomUUID();
  return new Promise<unknown>((resolve, reject) => {
    const timer = setTimeout(
      () => done(null, "当前页面未响应，请回到持有场景的标签页"),
      prompt === "snapshot" ? 90000 : 15000,
    );
    const abort = () => done(null, "已停止回复");
    function done(value: unknown, error?: string) {
      clearTimeout(timer);
      t.pending.delete(callId);
      t.abort.signal.removeEventListener("abort", abort);
      if (error) reject(Error(error));
      else resolve(value);
    }
    t.pending.set(callId, done);
    t.abort.signal.addEventListener("abort", abort, { once: true });
    t.emit({ type: "client.request", prompt, callId, args });
  });
}
export function live(
  s: Session,
  page: string,
  after: number,
  signal: AbortSignal,
) {
  if (!Number.isSafeInteger(after) || after < 0 || after > s.events.length)
    throw Error("会话游标无效");
  const encoder = new TextEncoder();
  let close = () => {};
  const body = new ReadableStream({
    start(controller) {
      let closed = false;
      function send(f: Frame) {
        if (closed || (!f.seq && s.turn?.page !== page)) return;
        const prefix = f.seq ? "id: " + f.seq + "\n" : "";
        controller.enqueue(
          encoder.encode(prefix + "data: " + JSON.stringify(f) + "\n\n"),
        );
        if (f.type === "turn.ended" && f.seq === s.events.length && !s.active)
          close();
      }
      const timer = setInterval(() => {
        if (!closed) controller.enqueue(encoder.encode(": ping\n\n"));
      }, 12000);
      close = () => {
        if (closed) return;
        closed = true;
        clearInterval(timer);
        s.listeners.delete(send);
        signal.removeEventListener("abort", close);
        try {
          controller.close();
        } catch {}
      };
      signal.addEventListener("abort", close, { once: true });
      for (const f of s.events.slice(after)) send(f);
      if (!s.active || signal.aborted) close();
      else s.listeners.add(send);
    },
    cancel() {
      close();
    },
  });
  return new Response(body, {
    headers: {
      "Content-Type": "text/event-stream; charset=utf-8",
      "Cache-Control": "no-store, no-transform",
      "X-Accel-Buffering": "no",
    },
  });
}
