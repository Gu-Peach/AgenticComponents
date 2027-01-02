import { z } from "zod";

export const sha = z.string().regex(/^[a-f0-9]{64}$/);
export const jobRequest = z
  .object({
    clientRequestId: z.string().uuid(),
    sceneId: z.string().min(1).max(160),
    revision: z.number().int().nonnegative(),
    snapshotHash: sha,
    order: z.string().min(1).max(20000),
    provider: z.enum(["local", "dashscope", "llm"]).default("local"),
    mode: z.enum(["plan", "plan-and-run", "generate", "run-existing"]),
    programHash: sha.optional(),
    resume: z.string().uuid().optional(),
    parentJobId: z.string().uuid().optional(),
    controlCall: z.boolean().default(false),
    trialLimitMs: z.number().int().positive().max(86400000).optional(),
  })
  .strict();
export type JobRequest = z.infer<typeof jobRequest>;
export type Stage =
  | "observation"
  | "routes"
  | "points"
  | "generate"
  | "compile"
  | "run"
  | "accept";
export interface JobEvent {
  jobId: string;
  seq: number;
  stage: Stage;
  message: string;
  level: "info" | "warning" | "error";
  time: number;
  done?: boolean;
  event?: string;
  code?: string;
  type?: string;
  details?: Record<string, unknown>;
}
export interface PointRecord {
  id: string;
  step: string;
  transition: string;
  actor: string;
  label: string;
  subject: string;
  role: string;
  frame: string;
  position_m: [number, number, number];
  reference: string;
  origin: string;
  slot?: string;
  batches?: number[];
}
export interface PathSegment {
  id: string;
  step: string;
  transition: string;
  subject: string;
  from: string;
  to: string;
  kind: "loaded" | "empty" | "logical";
  path_m?: [number, number, number][];
}
export interface ProcessPlan {
  geometry_feasible: boolean;
  points: PointRecord[];
  segments: PathSegment[];
  candidate_sha256: string;
  bindings: Record<string, unknown>;
  checks: Record<string, unknown>[];
}
export interface DraftProgram {
  hash: string;
  source: string;
  body: Record<string, unknown>;
  lineMap: Record<string, string>;
  routeMap?: Record<string, string[]>;
  bindingHash?: string;
  kind: string;
}
export interface JobResult {
  orderHash?: string;
  jobId: string;
  parentJobId?: string;
  sceneId: string;
  revision: number;
  snapshotHash: string;
  provider: string;
  duration_s: number;
  status: "planned" | "ready" | "blocked" | "clarify" | "cancelled";
  steps?: {
    id: string;
    name: string;
    after: string[];
    transitions: { actor: string; behavior_id: string }[];
  }[];
  mapping?: Record<string, string>;
  batches?: number;
  order?: { instruction: string; quantity: number; unit: string; kind: string };
  points?: ProcessPlan;
  program?: DraftProgram;
  proposal?: {
    source: string;
    valid: boolean;
    reason?: string;
    waves: string[][];
  };
  compiled?: {
    kind: string;
    hash: string;
    goalHash: string;
    pointsHash: string;
    treeHash: string;
    selection?: {
      robot: string;
      material: string;
      conveyor: string;
      support: string;
    };
    bundleHash?: string;
  };
  error?: {
    stage: Stage;
    code: string;
    message: string;
    device?: string;
    reference?: string;
    material?: string;
  };
  modelCalls?: { role: string; model: string; ok: boolean; seconds: number }[];
}
