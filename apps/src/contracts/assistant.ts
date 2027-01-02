import { z } from "zod";
import type { JobEvent, JobResult } from "./jobs";

export const uuid = z.string().uuid();
export const promptSchema = z
  .object({
    threadId: uuid,
    turnId: uuid,
    text: z.string().trim().min(1).max(20000),
    specialists: z.boolean().default(false),
    scope: z.enum(["auto", "plan", "build", "run", "read"]).default("auto"),
    scene: z
      .object({
        key: z.string().min(1).max(500),
        id: z.string().max(160),
        revision: z.number().int().nonnegative(),
        loaded: z.boolean(),
        locked: z.boolean(),
        selected: z.string().max(160).optional(),
        jobId: uuid.optional(),
      })
      .strict(),
    deep: z.boolean().default(false),
    show: z.boolean().default(false),
    web: z.boolean().default(false),
    // A preference within an authorized turn. This flag alone never grants access.
    webRequired: z.boolean().optional(),
    attach: z.boolean().default(false),
    caseId: z
      .string()
      .regex(/^[a-zA-Z0-9_-]{1,64}$/)
      .optional(),
    trialId: uuid.optional(),
    reuse: z.boolean().default(false),
    failureRun: uuid.optional(),
  })
  .strict();
export type Prompt = z.infer<typeof promptSchema>;
export type ResultRow = {
  id: string;
  cells: string[];
  actor?: string;
  step?: string;
  point?: string;
  url?: string;
  detail?: string;
};
export type ResultBlock = {
  pairing?: { a: string; b: string; nearM: number; crossM: number };
  kind: "steps" | "points" | "devices" | "sources" | "runtime" | "program";
  title: string;
  columns: string[];
  rows: ResultRow[];
  jobId?: string;
};
export type RequestKind =
  | "scene.inspect"
  | "device.describe"
  | "snapshot"
  | "runtime.status"
  | "runtime.diagnose";
export type JobCard = {
  jobId: string;
  order: string;
  status: JobResult["status"];
  hash?: string;
  points: number;
  segments: number;
  error?: JobResult["error"];
};
export type Approval = {
  replaces?: {
    runId: string;
    jobId: string;
    node: string;
    before: string;
    after: string;
  };
  id: string;
  jobId: string;
  programHash: string;
  goalHash: string;
  snapshotHash: string;
  expires: number;
  sceneId: string;
  revision: number;
  order: string;
  state: "pending" | "claimed" | "cancelled" | "expired";
};
export type Report = {
  resourcesReleased?: boolean;
  runId: string;
  jobId: string;
  programHash: string;
  tick: number;
  status: string;
  delivered: number;
  total: number;
  unit: string;
  verified?: boolean;
  fault?: string;
};
export type Frame = {
  origin?: "job-review" | "search-review";
  webMode?: "off" | "auto" | "required";
  intent?: {
    intent: string;
    target: string;
    decision?: "reuse" | "replan" | "none" | null;
    summary: string;
    question?: string | null;
  };
  decision?: {
    kind: "reuse" | "replan" | "repair" | "assignment";
    reason: string;
    prior?: string;
    actor?: string;
    node?: string;
  };
  agentRunId?: string;
  parentCallId?: string;
  type:
    | "intent"
    | "user"
    | "runtime.failure"
    | "order.decision"
    | "message.delta"
    | "thinking.delta"
    | "tool.started"
    | "tool.completed"
    | "tool.failed"
    | "client.request"
    | "job.started"
    | "job.progress"
    | "job.result"
    | "result.available"
    | "clarification.required"
    | "approval.required"
    | "approval.changed"
    | "usage.updated"
    | "turn.ended"
    | "runtime.updated"
    | "problem"
    | "thinking.clear";
  seq: number;
  turnId: string;
  threadId: string;
  key: string;
  at: number;
  text?: string;
  callId?: string;
  tool?: string;
  args?: Record<string, string>;
  ms?: number;
  prompt?: RequestKind;
  jobId?: string;
  jobEvent?: JobEvent;
  job?: JobCard;
  block?: ResultBlock;
  approval?: Approval;
  report?: Report;
  usage?: {
    attemptId: string;
    outcome: string;
    tokens?: number;
    model: string;
    batch?: number;
    unit?: number;
  };
};
export type NewFrame = Omit<
  Frame,
  "threadId" | "turnId" | "seq" | "at" | "key"
>;
export interface Features {
  specialists: boolean;
  enabled: boolean;
  model: string;
  configured: boolean;
  stream: boolean;
  tools: boolean;
  thinking: boolean;
  thinkingWithTools: boolean;
  structured: boolean;
  parallel: boolean;
  web: boolean;
  limits: {
    modelCallsPerTurn: number;
    modelCallsPerSuite: number;
    modelCallsPerCase: number;
    toolCallsPerTurn: number;
  };
  suiteId?: string;
}
export interface ThreadInfo {
  id: string;
  name: string;
  updated: number;
  active?: string;
  count: number;
}
export const reportSchema = z
  .object({
    runId: uuid,
    jobId: uuid,
    programHash: z.string().regex(/^[a-f0-9]{64}$/),
    tick: z.number().int().nonnegative(),
    status: z.string().max(48),
    delivered: z.number().int().nonnegative(),
    total: z.number().int().nonnegative(),
    unit: z.string().max(16),
    verified: z.boolean().optional(),
    resourcesReleased: z.boolean().optional(),
    fault: z.string().max(1000).optional(),
  })
  .strict();
export const actionSchema = z.discriminatedUnion("type", [
  z.object({
    type: z.literal("respond"),
    callId: uuid,
    value: z.unknown().default(null),
    error: z.string().max(500).optional(),
  }),
  z.object({
    type: z.literal("confirm"),
    id: uuid,
    key: z.string(),
    jobId: uuid,
    programHash: z.string(),
    snapshotHash: z.string(),
  }),
  z.object({ type: z.literal("reject"), id: uuid }),
  z.object({ type: z.literal("runtime"), id: uuid, report: reportSchema }),
  z.object({ type: z.literal("stop") }),
  z.object({ type: z.literal("cancel"), jobId: uuid }),
]);
export type AssistantAction = z.infer<typeof actionSchema>;
