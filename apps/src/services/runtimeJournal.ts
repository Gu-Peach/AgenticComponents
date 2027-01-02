import { create } from "zustand";
import type { SceneBundle } from "@/contracts/scene-package";
import type {
  SceneRuntimeProgram,
  SceneRuntimeSnapshot,
} from "@/runtime/engine/SceneRuntimeProgram";
import type { JobResult, JobEvent } from "@/contracts/jobs";
import { useWorkspace } from "@/stores/workspace";
import { post } from "./jobArtifacts";

export interface LogRecord {
  eventId: string;
  seq: number;
  runId: string;
  jobId?: string;
  sceneId: string;
  revision: number;
  programHash?: string;
  tick: number;
  when: number;
  level: "error" | "info" | "warning";
  type: string;
  message: string;
  actor?: string;
  behavior?: string;
  node?: string;
  stepId?: string;
  stepIds?: string[];
  activationId?: string;
  requestId?: string;
  material?: string;
}
export interface RunLog {
  runId: string;
  jobId?: string;
  sceneId: string;
  revision: number;
  programHash?: string;
  name: string;
  started: number;
  delivered: number;
  total: number;
  unit: string;
  tick: number;
  status: string;
  events: LogRecord[];
  fault?: LogRecord;
  verified?: boolean;
  resourcesReleased?: boolean;
}
interface Journal {
  runs: RunLog[];
  current?: RunLog;
  sequence: number;
  offline: boolean;
}
export const useJournal = create<Journal>(() => ({
  runs: [],
  sequence: 0,
  offline: false,
}));
const empty = new Set([
  "cancelled",
  "failed",
  "attention_required",
  "succeeded",
]);
type World = {
  active?: string | null;
  tableMaterial?: string | null;
  receipts?: { kind: string; subjectId: string; runId: string }[];
  deliveries?: Record<string, unknown>;
  owners?: Record<string, string>;
  delivered?: boolean | (string | { material: string })[];
  parked?: string[];
  deliveredCount?: number;
  records?: {
    device?: string;
    material?: string;
    subject?: string;
    behavior: string;
    target?: string;
  }[];
  targetSupported?: boolean;
  atExit?: boolean;
  stationary?: boolean;
  held?: boolean;
  supported?: boolean;
  assembled?: boolean;
};
function world(s: SceneRuntimeSnapshot, key: string): World | undefined {
  const row = s.observations.samples[key];
  return row?.quality === "good" && row.runId === s.runId
    ? (row.value as World)
    : undefined;
}
type Destination = { goal: number; unit: string; kind: string };
export function progressTarget(
  bundle?: SceneBundle,
  job?: JobResult,
): Destination {
  if (!bundle) return { kind: "transfer", goal: 1, unit: "件" };
  const profile = bundle.runtime_profile;
  const config = bundle.environment?.[0];
  const material = Number(bundle.process.task.material_count);
  const trays = Number(bundle.process.task.pallet_count);
  if (profile === "indexed-assembly-pipeline@1")
    return {
      goal: (config?.groups as unknown[]).length,
      unit: "套",
      kind: "index",
    };
  if (
    profile === "row-pallet-loading@1" ||
    profile === "parallel-pallet-loading@1" ||
    profile === "layered-packaging@1" ||
    profile === "pallet-machining@1" ||
    bundle.environment?.some((e) => e.kind === "external_pallet_exchange")
  )
    return { goal: trays, unit: "盘", kind: "pallet" };
  if (
    profile === "collaborative-assembly@1" ||
    profile === "conveyor-assembly@1"
  )
    return { goal: 1, unit: "套", kind: "assembly" };
  if (profile === "sheet-cutting-logistics@1")
    return {
      goal: material - Number(config?.threshold),
      unit: "件",
      kind: "cut",
    };
  return { goal: material || job?.batches || 0, unit: "件", kind: "material" };
}

export function deliveredSubjects(
  snapshot: SceneRuntimeSnapshot,
  kind: string,
) {
  const w =
    world(snapshot, "indexing/state") ??
    world(snapshot, "handoff/state") ??
    world(snapshot, "world/state");
  if (!w) return [];
  if (Array.isArray(w.delivered))
    return w.delivered.map((v) => (typeof v === "string" ? v : v.material));
  if (w.parked) return w.parked;
  const records = w.records ?? [];
  if (kind === "assembly" && w.assembled) {
    const last = records.at(-1);
    return last?.behavior === "transport_to_position" &&
      last.target?.endsWith(".exit")
      ? [last.material ?? "assembly"]
      : [];
  }
  if (w.delivered === true || kind === "index")
    return records
      .flatMap((v) =>
        v.behavior === "release_material"
          ? [v.material ?? v.subject ?? ""]
          : [],
      )
      .filter(Boolean);
  if (w.owners)
    return Object.entries(w.owners).flatMap(([k, v]) =>
      v === "@delivered" ? [k] : [],
    );
  const tag = kind === "pallet" ? "carrier_departed" : "material_delivered";
  return (w.receipts ?? []).flatMap((r) =>
    r.kind === tag && r.runId === snapshot.runId ? [r.subjectId] : [],
  );
}

const queues = new Map<string, LogRecord[]>();
let sending = false;
async function flush() {
  if (sending) return;
  sending = true;
  try {
    for (const [id, rows] of queues) {
      while (rows.length) {
        const batch = rows.slice(0, 250);
        await post("/api/jobs/" + id + "/runtime-events", batch);
        rows.splice(0, batch.length);
      }
      queues.delete(id);
    }
    if (useJournal.getState().offline) useJournal.setState({ offline: false });
  } catch {
    useJournal.setState({ offline: true });
    setTimeout(() => void flush(), 5000);
  } finally {
    sending = false;
  }
}
let scheduled = false;
function persist(id: string, row: LogRecord) {
  if (typeof window === "undefined") return;
  const rows = queues.get(id) ?? [];
  rows.push(row);
  queues.set(id, rows);
  if (!scheduled) {
    scheduled = true;
    setTimeout(() => {
      scheduled = false;
      void flush();
    }, 250);
  }
}

export function planningEvent(e: JobEvent) {
  const { project, sceneMeta } = useWorkspace.getState();
  let run = useJournal.getState().runs.find((r) => r.runId === e.jobId);
  if (!run) {
    run = {
      runId: e.jobId,
      jobId: e.jobId,
      sceneId: sceneMeta?.sceneId ?? "",
      revision: project?.revision ?? 0,
      name: "订单规划",
      started: e.time,
      delivered: 0,
      total: 0,
      unit: "",
      tick: 0,
      status: "planning",
      events: [],
    };
    const row = run;
    useJournal.setState((s) => ({ runs: [...s.runs, row] }));
  }
  run.events.push({
    eventId: e.jobId + "-plan-" + e.seq,
    seq: e.seq,
    runId: e.jobId,
    jobId: e.jobId,
    sceneId: run.sceneId,
    revision: run.revision,
    tick: 0,
    when: e.time,
    level: e.level,
    message: e.message,
    type: e.stage,
  });
  useJournal.setState((s) => ({ sequence: s.sequence + 1 }));
}

/** Start a trace for a published script without waiting for the network on any physics tick. */
async function registerPlayback(
  run: RunLog,
  bundle: SceneBundle,
  bundleHash: string,
) {
  const { sceneId, revision, programHash } = run;
  const { snapshotHash } = await post<{ snapshotHash: string }>(
    "/api/scene-snapshots",
    {
      sceneId,
      revision,
      programHash,
      package: { id: bundle.id, bundleHash },
    },
  );
  const { jobId } = await post<{ jobId: string }>("/api/jobs", {
    sceneId,
    revision,
    programHash,
    snapshotHash,
    mode: "run-existing",
    clientRequestId: crypto.randomUUID(),
    order: "播放已发布工艺 " + bundle.id,
  });
  run.jobId = jobId;
  for (const row of run.events) {
    row.jobId = jobId;
    persist(jobId, row);
  }
  useJournal.setState((s) => ({ sequence: s.sequence + 1 }));
}

/** A reset ends the active display, while preserving every trace in the run selector. */
export function clearActiveRun(runId: string) {
  if (useJournal.getState().current?.runId === runId)
    useJournal.setState((s) => ({
      current: undefined,
      sequence: s.sequence + 1,
    }));
}
export function watchProgram(
  program: SceneRuntimeProgram,
  bundle?: SceneBundle,
  job?: JobResult,
  existingJobId?: string,
  subjects?: ReadonlyMap<string, number>,
) {
  const materialNames = new Map(
    Array.from(subjects ?? [], ([id, n]) => [String(n), id] as const),
  );
  const { project, sceneMeta } = useWorkspace.getState();
  const target = progressTarget(bundle, job);
  const run: RunLog = {
    sceneId: sceneMeta?.sceneId ?? job?.sceneId ?? program.sceneInstanceId,
    revision: project?.revision ?? job?.revision ?? 0,
    runId: program.runId,
    jobId: job?.jobId ?? existingJobId,
    name: bundle?.name ?? project?.name ?? "组合单元",
    programHash: job?.program?.hash ?? bundle?.source_hashes["process.py"],
    started: Date.now(),
    tick: 0,
    status: "ready",
    delivered: 0,
    total: target.goal,
    unit: target.unit,
    events: [],
  };
  const pkg = project?.scenePackages?.find(
    (s) => s.id === program.sceneInstanceId,
  );
  if (
    !run.jobId &&
    typeof window !== "undefined" &&
    bundle &&
    run.programHash &&
    pkg
  ) {
    void registerPlayback(run, bundle, pkg.bundleHash).catch(() =>
      useWorkspace
        .getState()
        .log("本次播放无法归档，事件仍可从终端导出", "warning"),
    );
  }
  const seen = new Set<string>(),
    waiting = new Map<string, string>();
  const requests = new Map<string, Partial<LogRecord>>();
  let arrived = false,
    held = false,
    released = false,
    finished = false;
  useJournal.setState((s) => ({
    runs: [...s.runs, run],
    current: run,
    sequence: s.sequence + 1,
  }));
  function add(
    type: string,
    message: string,
    ctx: Partial<LogRecord> = {},
    level: LogRecord["level"] = "info",
  ) {
    const seq = run.events.length + 1;
    const row: LogRecord = {
      ...ctx,
      seq,
      eventId: program.runId + "-" + seq,
      when: Date.now(),
      tick: run.tick,
      runId: program.runId,
      sceneId: run.sceneId,
      jobId: run.jobId,
      revision: run.revision,
      programHash: run.programHash,
      type,
      message,
      level,
    };
    run.events.push(row);
    if (level === "error" && !run.fault) run.fault = row;
    if (run.jobId) persist(run.jobId, row);
  }
  const activations = new Map<string, Partial<LogRecord>>();
  return program.observe((s, effects, feedback) => {
    if (finished) return;
    const count = run.events.length;
    run.tick = s.tick;
    if (s.status !== run.status) {
      run.status = s.status;
      add("status", "仿真 · " + s.status);
    }
    for (const a of s.process.activations) {
      const key = a.id;
      if (!activations.has(key))
        activations.set(key, {
          activationId: key,
          node: a.node,
          stepId: job?.program?.lineMap[a.node],
          stepIds: job?.program?.routeMap?.[a.node],
        });
      if (!a.blockedBy.length) {
        waiting.delete(key);
        continue;
      }
      const reason = a.blockedBy.join("、");
      if (waiting.get(key) !== reason) {
        waiting.set(key, reason);
        add("waiting", "等待 " + reason, activations.get(key), "warning");
      }
    }
    const indexed = world(s, "indexing/state");
    for (const { kind, request: r } of effects) {
      const ctx = {
        ...activations.get(r.activationId),
        requestId: r.requestId,
        material:
          (r.subjectId
            ? (materialNames.get(r.subjectId) ?? r.subjectId)
            : undefined) ??
          (r.payload as { fields?: { material?: string } })?.fields?.material ??
          indexed?.tableMaterial ??
          indexed?.active ??
          undefined,
        actor: r.device,
        behavior: r.behavior,
      };
      requests.set(r.requestId, ctx);
      add(kind, (kind === "submit" ? "发起 " : "撤销 ") + r.behavior, ctx);
    }
    for (const f of feedback) {
      if (f.runId !== s.runId) continue;
      const ctx = requests.get(f.requestId);
      if (ctx?.activationId !== f.activationId || ctx?.actor !== f.device)
        continue;
      const text = {
        accepted: "已接受",
        succeeded: "动作完成",
        stopped: "停稳确认",
        failed: "动作失败",
      }[f.status];
      add(
        f.status,
        text + " · " + ctx.behavior + (f.reason ? " · " + f.reason : ""),
        ctx,
        f.status === "failed" ? "error" : "info",
      );
    }
    const cell = world(s, "cell/state");
    if (cell) {
      if (!arrived && cell.atExit && cell.supported) {
        arrived = true;
        add("arrival", "带尾到位并确认支承");
      }
      if (!held && cell.held) {
        held = true;
        add("held", "已建立持件约束");
      }
      if (held && !cell.held && !released) {
        released = true;
        add("release", "已解除持件约束");
      }
    }
    const subjects = cell
      ? arrived && held && released && cell.targetSupported && cell.stationary
        ? [job?.compiled?.selection?.material ?? "工件"]
        : []
      : deliveredSubjects(s, target.kind);
    for (const subject of subjects) {
      if (!subject || seen.has(subject)) continue;
      seen.add(subject);
      run.delivered = seen.size;
      add(
        "delivery",
        "交付确认 · " +
          run.delivered +
          "/" +
          (target.goal || "—") +
          " " +
          run.unit,
        { material: subject },
      );
    }
    const issue = s.error ?? s.process.error;
    if (
      (issue || ["attention_required", "failed"].includes(s.status)) &&
      !run.fault
    ) {
      const failed = [...s.process.activations]
        .reverse()
        .find(
          (a) => a.requestId && !["succeeded", "cancelled"].includes(a.state),
        );
      const ctx = failed?.requestId
        ? (requests.get(failed.requestId) ?? activations.get(failed.id))
        : undefined;
      add("fault", issue ?? "未能确认系统已停稳", ctx, "error");
    }
    if (empty.has(s.status) && !program.needsStep()) {
      finished = true;
      const clean = Object.keys(s.process.resources).length === 0;
      run.resourcesReleased = clean;
      run.verified =
        s.status === "succeeded" &&
        clean &&
        (!target.goal || seen.size === target.goal);
      if (s.status === "succeeded")
        add(
          "accept",
          run.verified
            ? "验收通过 · 物理回执与资源释放已核对"
            : "回执数量或资源释放不完整",
          {},
          run.verified ? "info" : "error",
        );
      else if (s.status !== "attention_required")
        add(
          "stop",
          clean ? "已停止，资源已释放" : "已停止，仍有资源待确认",
          {},
          "warning",
        );
    }
    if (count !== run.events.length || s.tick % 60 === 0)
      useJournal.setState((old) => ({ sequence: old.sequence + 1 }));
  });
}
