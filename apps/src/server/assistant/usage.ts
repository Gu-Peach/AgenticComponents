import { randomUUID } from "node:crypto";
import {
  existsSync,
  mkdirSync,
  readFileSync,
  readdirSync,
  renameSync,
  writeFileSync,
} from "node:fs";
import path from "node:path";

export const root = path.join(
  /* turbopackIgnore: true */ process.cwd(),
  ".agentic",
  "assistant",
);
export function limit(env: string, initial: number) {
  const n = Number(process.env[env]);
  return Number.isSafeInteger(n) && n > 0 ? n : initial;
}
export function limits() {
  return {
    modelCallsPerTurn: limit("AC_ASSISTANT_TURN_LIMIT", 24),
    toolCallsPerTurn: limit("AC_ASSISTANT_TOOL_LIMIT", 64),
    modelCallsPerCase: limit("AC_ASSISTANT_CASE_LIMIT", 64),
    modelCallsPerSuite: limit("AC_ASSISTANT_SUITE_LIMIT", 2048),
  };
}
/** Windows may briefly hold a reader on a just-published snapshot. Retry only
 * the atomic rename, never the computation or the external request. */
export function publishFile(tmp: string, dest: string, move = renameSync) {
  const delay = [5, 10, 20, 40, 80];
  for (let i = 0; ; i++) {
    try {
      move(tmp, dest);
      return;
    } catch (error) {
      const code = (error as NodeJS.ErrnoException).code;
      if (
        !code ||
        !["EPERM", "EBUSY", "EACCES"].includes(code) ||
        i >= delay.length
      )
        throw error;
      // This storage layer is synchronous to serialize grants and usage reservations.
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, delay[i]);
    }
  }
}
export function saveJson(dest: string, value: unknown) {
  mkdirSync(path.dirname(dest), { recursive: true });
  const tmp = dest + "." + randomUUID() + ".tmp";
  writeFileSync(tmp, JSON.stringify(value), { flag: "wx", mode: 0o600 });
  publishFile(tmp, dest);
}
export function readJson<T>(file: string): T | undefined {
  if (!existsSync(file)) return;
  return JSON.parse(readFileSync(file, "utf8")) as T;
}
export type Billing = {
  suiteId?: string;
  caseId?: string;
  trialId?: string;
  turnId: string;
  threadId: string;
  parentCallId?: string;
  agentRunId?: string;
  stage: string;
  retryOf?: string;
};
export type Attempt = Billing & {
  attemptId: string;
  startedAt: number;
  provider: "llm";
  model: string;
  outcome: "pending" | "ok" | "failed" | "cancelled" | "timeout";
  elapsedMs?: number;
  http?: number;
  tokens?: number;
  input?: number;
  output?: number;
  ttft?: number;
  finish?: string;
  returnedModel?: string;
  providerId?: string;
  errorCode?: string;
};
function usageDir(batch: string) {
  if (!/^[a-zA-Z0-9_-]{1,72}$/.test(batch)) throw Error("无效批次");
  return path.join(/* turbopackIgnore: true */ root, "usage", batch);
}
export function attempts(batch: string): Attempt[] {
  const dir = usageDir(batch);
  if (!existsSync(dir)) return [];
  return readdirSync(dir)
    .filter((x) => x.endsWith(".json"))
    .map((x) => readJson<Attempt>(path.join(dir, x))!)
    .filter(Boolean);
}
/** A slot is consumed at transport dispatch, not per chunk or per tool. Pending stays charged until reconciled. */
export function reserve(b: Billing, model: string) {
  const batch = b.suiteId || "chat-" + b.threadId,
    dir = usageDir(batch),
    cap = limits();
  mkdirSync(dir, { recursive: true });
  const rows = attempts(batch);
  if (rows.filter((x) => x.turnId === b.turnId).length >= cap.modelCallsPerTurn)
    throw Error("本轮模型请求已达上限");
  if (b.suiteId) {
    if (!b.caseId) throw Error("缺少用例编号");
    if (
      rows.filter((x) => x.caseId === b.caseId).length >= cap.modelCallsPerCase
    )
      throw Error("用例请求已达上限");
    if (rows.length >= cap.modelCallsPerSuite)
      throw Error("批次模型请求已达上限");
  }
  const item: Attempt = {
    ...b,
    attemptId: randomUUID(),
    provider: "llm",
    model,
    startedAt: Date.now(),
    outcome: "pending",
  };
  const file = path.join(
    dir,
    String(rows.length + 1).padStart(6, "0") + ".json",
  );
  // One writer per installation. An exclusive file also prevents a second process claiming the same slot.
  writeFileSync(file, JSON.stringify(item), { flag: "wx", mode: 0o600 });
  return {
    item,
    finish() {
      item.elapsedMs = Date.now() - item.startedAt;
      saveJson(file, item);
    },
  };
}
