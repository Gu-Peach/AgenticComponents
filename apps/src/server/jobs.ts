import { randomUUID, createHash } from "node:crypto";
import { spawn, type ChildProcess } from "node:child_process";
import {
  readFile,
  readdir,
  writeFile,
  mkdir,
  appendFile,
  copyFile,
  stat,
} from "node:fs/promises";
import path from "node:path";
import { createInterface } from "node:readline";
import { z } from "zod";
import { validateGlb } from "@/domain/validateGlb";
import {
  sha,
  jobRequest,
  type JobEvent,
  type JobRequest,
  type JobResult,
} from "@/contracts/jobs";

const root = path.join(/* turbopackIgnore: true */ process.cwd(), ".agentic");
const jobsRoot = path.join(root, "jobs");
const snapshots = path.join(root, "snapshots");
/** Return counters only, never the endpoint or the API key. The worker enforces the limit atomically. */
export async function requestBudget() {
  const count = async (provider: string) => {
    const names = await readdir(path.join(root, "usage", provider)).catch(
      (error) => {
        if (error.code === "ENOENT") return [];
        throw error;
      },
    );
    return names.filter((n) => /^\d{3}\.json$/.test(n)).length;
  };
  return Response.json(
    { limit: 40, dashscope: await count("dashscope"), llm: await count("llm") },
    { headers: { "Cache-Control": "no-store" } },
  );
}
const limit = 16 * 1024 * 1024;
const hash = (b: Buffer | string) =>
  createHash("sha256").update(b).digest("hex");
const artifacts: Record<string, string> = {
  result: "result.json",
  steps: "stage1/steps.json",
  execution: "stage1/execution.json",
  validation: "stage1/validation.json",
  sag: "sag.json",
  scene: "observation/scene.json",
  mapping: "observation/id-map.json",
  top: "observation/top.png",
  oblique: "observation/oblique.png",
  points: "points.json",
  trajectory: "trajectory.json",
  request: "request.json",
  input: "tasks.json",
  proposal: "proposal.json",
  model: "model-calls.json",
  program: "process.py",
  tree: "tree.json",
  goal: "task-spec.json",
  bundle: "scene.bundle.json",
  compiled: "compiled.json",
  view: "program-view.json",
  calls: "call-map.json",
  schedule: "schedule.json",
  runtime: "runtime.jsonl",
  events: "events.jsonl",
  st: "program.st",
  nodes: "node-map.json",
  ports: "ports.json",
  bindings: "binding-map.json",
};
interface Job {
  id: string;
  input: JobRequest;
  folder: string;
  events: JobEvent[];
  listeners: Set<() => void>;
  done: boolean;
  finishing?: boolean;
  programHash?: string;
  child?: ChildProcess;
  runtime: Set<string>;
  writing: Promise<void>;
}
interface Registry {
  jobs: Map<string, Job>;
  requests: Map<string, Job>;
  loading: Map<string, Promise<Job>>;
}
const globalStore = globalThis as typeof globalThis & {
  acWorkbenchJobs?: Registry;
};
const registry = (globalStore.acWorkbenchJobs ??= {
  jobs: new Map(),
  requests: new Map(),
  loading: new Map(),
});

export function allowed(req: Request) {
  const origin = req.headers.get("origin");
  return (
    (!origin || new URL(origin).host === req.headers.get("host")) &&
    req.headers.get("sec-fetch-site") !== "cross-site"
  );
}
export async function safe(req: Request, handler: () => Promise<Response>) {
  try {
    if (!allowed(req))
      return Response.json({ error: "仅接受同源工作台请求" }, { status: 403 });
    return await handler();
  } catch (e) {
    const message =
      e instanceof z.ZodError
        ? "任务参数无效 · " + e.issues[0]?.path.join(".")
        : e instanceof Error && !Object.hasOwn(e, "code")
          ? e.message
          : "任务文件无法访问";
    return Response.json({ error: message }, { status: 400 });
  }
}
async function bytesOf(req: Request, max: number) {
  if (Number(req.headers.get("content-length")) > max)
    throw Error("请求体超出限制");
  const reader = req.body?.getReader();
  if (!reader) throw Error("缺少请求内容");
  const chunks: Uint8Array[] = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > max) {
      await reader.cancel();
      throw Error("任务数据超出限制");
    }
    chunks.push(value);
  }
  return Buffer.concat(chunks);
}
export async function body(req: Request) {
  return JSON.parse((await bytesOf(req, limit)).toString("utf8"));
}
const models = path.join(root, "assets");
const resources = z.object({
  definitions: z
    .array(z.object({ asset: z.object({ sha256: sha.optional() }) }))
    .max(256)
    .default([]),
});
async function missing(raw: unknown) {
  const defs = resources.parse(raw).definitions;
  if (!defs.length) return [];
  const local = new Set<string>();
  for (const filename of ["index", "scene-models"]) {
    const index = JSON.parse(
      await readFile(
        path.join(process.cwd(), "public", "modles", filename + ".json"),
        "utf8",
      ),
    );
    for (const model of index.entries)
      local.add(model.modelSha256 ?? model.sha256);
  }
  const absent: string[] = [];
  for (const { asset } of defs) {
    const id = asset.sha256;
    if (!id || local.has(id) || absent.includes(id)) continue;
    if (
      !(await stat(path.join(models, id + ".glb")).then(
        (s) => s.isFile(),
        () => false,
      ))
    )
      absent.push(id);
  }
  return absent;
}
export async function upload(req: Request) {
  const snapshot = sha.parse(req.headers.get("x-ac-snapshot")),
    key = sha.parse(req.headers.get("x-ac-model"));
  const file = await readFile(path.join(snapshots, snapshot + ".json"));
  if (
    hash(file) !== snapshot ||
    !(await missing(JSON.parse(file.toString("utf8")))).includes(key)
  )
    throw Error("模型没有被该任务请求或已存在");
  const data = await bytesOf(req, 100 * 1024 * 1024);
  if (hash(data) !== key) throw Error("GLB 摘要不匹配");
  validateGlb(Uint8Array.from(data).buffer);
  await mkdir(models, { recursive: true });
  await writeFile(path.join(models, key + ".glb"), data, { flag: "wx" });
  return Response.json({ hash: key });
}
export async function snapshot(req: Request) {
  const bytes = await body(req);
  const meta = z
    .object({
      sceneId: z.string().min(1).max(160),
      revision: z.number().int().nonnegative(),
    })
    .parse(bytes);
  const json = JSON.stringify(bytes);
  const snapshotHash = hash(json);
  await mkdir(snapshots, { recursive: true });
  await writeFile(path.join(snapshots, snapshotHash + ".json"), json);
  return Response.json({
    ...meta,
    snapshotHash,
    missing: await missing(bytes),
  });
}
function push(
  job: Job,
  stage: JobEvent["stage"],
  message: string,
  flags: Partial<JobEvent> = {},
) {
  if (job.done) return;
  const entry: JobEvent = {
    ...flags,
    stage,
    message,
    level: flags.level ?? "info",
    seq: job.events.length + 1,
    jobId: job.id,
    time: Date.now(),
  };
  job.events.push(entry);
  job.writing = job.writing
    .then(() =>
      appendFile(
        path.join(job.folder, "events.jsonl"),
        JSON.stringify(entry) + "\n",
      ),
    )
    .catch(() => {});
  for (const f of [...job.listeners]) f();
}
async function complete(job: Job, reason?: string, code?: string) {
  if (job.done || job.finishing) return;
  job.finishing = true;
  let status = "blocked";
  if (!reason) {
    try {
      const result = JSON.parse(
        await readFile(
          /*turbopackIgnore: true*/ path.join(
            /*turbopackIgnore: true*/ job.folder,
            "result.json",
          ),
          "utf8",
        ),
      );
      if (
        result.jobId !== job.id ||
        result.sceneId !== job.input.sceneId ||
        result.snapshotHash !== job.input.snapshotHash ||
        result.revision !== job.input.revision
      )
        throw Error();
      status = result.status;
      if (status === "ready")
        job.programHash = result.compiled?.hash ?? result.programHash;
    } catch {
      reason = "工作进程未返回与场景一致的结果";
    }
  }
  if (reason) {
    status = code === "CANCELLED" ? "cancelled" : "blocked";
    const stage = job.events.at(-1)?.stage ?? "observation";
    await writeFile(
      path.join(job.folder, "result.json"),
      JSON.stringify({
        jobId: job.id,
        sceneId: job.input.sceneId,
        revision: job.input.revision,
        snapshotHash: job.input.snapshotHash,
        provider: job.input.provider,
        status,
        error: { stage, code: code ?? "WORKER", message: reason },
      }),
    );
  }
  push(
    job,
    job.events.at(-1)?.stage ?? "observation",
    reason ?? "任务阶段结束",
    { type: "end", code: status, level: reason ? "warning" : "info" },
  );
  job.done = true;
  job.finishing = false;
  job.child = undefined;
  job.listeners.clear();
}
function launch(job: Job) {
  const proc = spawn(
    /*turbopackIgnore: true*/ process.env.AC_PYTHON || "python",
    ["-B", "-X", "utf8", "-m", "algorithms.harness", job.folder],
    {
      windowsHide: true,
      stdio: ["ignore", "pipe", "pipe"],
      env: {
        ...process.env,
        OPENBLAS_NUM_THREADS: "1",
        PYTHONIOENCODING: "utf-8",
      },
    },
  );
  job.child = proc;
  const timer = setTimeout(() => {
    if (!job.done) {
      proc.kill();
      void complete(job, "任务超时，已停止后续工具", "TIMEOUT");
    }
  }, 240000);
  createInterface({ input: proc.stdout }).on("line", (line) => {
    try {
      const event = JSON.parse(line);
      if (!job.finishing && event.message && event.stage)
        push(job, event.stage, event.message, event);
    } catch {
      /* The job result, never raw stderr, is the public diagnostic. */
    }
  });
  proc.stderr.resume();
  proc.once(
    "error",
    () =>
      void complete(
        job,
        "无法启动平台 Python 环境，请检查 AC_PYTHON 与依赖清单",
      ),
  );
  proc.once("close", (code) => {
    clearTimeout(timer);
    if (!job.done)
      void complete(
        job,
        code === 0 ? undefined : "算法进程提前退出，请核对平台依赖及任务资源",
      );
  });
}
async function create(input: JobRequest) {
  const file = path.join(snapshots, input.snapshotHash + ".json");
  const data = await readFile(file);
  const doc = JSON.parse(data.toString("utf8"));
  if (
    hash(data) !== input.snapshotHash ||
    doc.sceneId !== input.sceneId ||
    doc.revision !== input.revision
  )
    throw Error("输入快照与当前场景版本不一致");
  if ((await missing(doc)).length) throw Error("场景仍缺少模型资源");
  if (
    input.mode === "run-existing" &&
    (!input.programHash || doc.programHash !== input.programHash)
  )
    throw Error("已有程序版本不一致");
  if (input.mode === "run-existing") {
    const sid = z
      .string()
      .regex(/^S[0-9]{2}$/)
      .parse(doc.package?.id);
    const source = path.join(process.cwd(), "public", "scene", sid);
    const [bundle, program] = await Promise.all([
      readFile(path.join(source, ".generated", "scene.bundle.json")),
      readFile(path.join(source, "process.py")),
    ]);
    if (
      hash(bundle) !== doc.package.bundleHash ||
      hash(program) !== doc.programHash ||
      JSON.parse(bundle.toString("utf8")).source_hashes["process.py"] !==
        doc.programHash
    )
      throw Error("已发布脚本或运行包摘要不一致");
  }
  if (input.parentJobId) {
    const parent = await get(input.parentJobId);
    if (
      parent.input.snapshotHash !== input.snapshotHash ||
      parent.input.provider !== input.provider
    )
      throw Error("上次任务与当前版本不一致");
  }
  if ((input.mode === "generate") !== !!input.resume)
    throw Error("请先选择已完成的规划任务");
  if ([...registry.jobs.values()].filter((j) => !j.done).length >= 4)
    throw Error("当前并发任务已满，请在任务结束后重试");
  const id = randomUUID(),
    folder = path.join(/* turbopackIgnore: true */ jobsRoot, id);
  const job: Job = {
    id,
    folder,
    input,
    done: false,
    events: [],
    listeners: new Set(),
    writing: Promise.resolve(),
    runtime: new Set(),
  };
  await mkdir(folder, { recursive: true });
  await copyFile(file, path.join(folder, "snapshot.json"));
  await writeFile(path.join(folder, "input.json"), JSON.stringify(input));
  registry.jobs.set(id, job);
  registry.requests.set(input.clientRequestId, job);
  push(job, "observation", "场景版本已冻结 · v" + input.revision);
  if (input.mode === "run-existing") {
    await writeFile(
      path.join(folder, "result.json"),
      JSON.stringify({
        jobId: id,
        sceneId: input.sceneId,
        revision: input.revision,
        provider: "local",
        snapshotHash: input.snapshotHash,
        status: "ready",
        programHash: input.programHash,
      }),
    );
    await complete(job);
  } else launch(job);
  return job;
}
async function submitJob(raw: unknown) {
  const input = jobRequest.parse(raw);
  const key = input.clientRequestId;
  const known = registry.requests.get(key);
  if (!known && !registry.loading.has(key))
    registry.loading.set(key, create(input));
  let job;
  try {
    job = known ?? (await registry.loading.get(key)!);
  } finally {
    registry.loading.delete(key);
  }
  if (JSON.stringify(input) !== JSON.stringify(job.input))
    throw Error("同一请求标识不可重复提交不同的内容");
  return job;
}
export async function submit(raw: unknown) {
  const job = await submitJob(raw);
  return Response.json({
    jobId: job.id,
    status: job.done ? "finished" : "running",
  });
}

/** The web assistant shares the validated one-shot worker path. It cannot select a remote worker. */
export async function domainJob(
  input: JobRequest,
  onStart: (id: string) => void,
  progress: (event: JobEvent) => void,
) {
  if (
    input.provider !== "local" ||
    input.controlCall ||
    !["plan", "generate"].includes(input.mode)
  )
    throw Error("助手只可调用本地规划和编译");
  const job = await submitJob(input);
  onStart(job.id);
  await new Promise<void>((resolve) => {
    let seen = 0;
    const send = () => {
      while (seen < job.events.length) {
        const e = job.events[seen++];
        if (e.type === "end") {
          job.listeners.delete(send);
          resolve();
          return;
        }
        progress(e);
      }
      if (job.done) {
        job.listeners.delete(send);
        resolve();
      }
    };
    job.listeners.add(send);
    send();
  });
  return domainResult(job.id);
}
export async function domainResult(id: string): Promise<JobResult> {
  const job = await get(id);
  if (!job.done || job.input.provider !== "local")
    throw Error("作业尚未完成或来源不匹配");
  const result = (await (await artifact(id, "result")).json()) as JobResult;
  if (
    result.jobId !== id ||
    result.snapshotHash !== job.input.snapshotHash ||
    result.revision !== job.input.revision ||
    result.sceneId !== job.input.sceneId
  )
    throw Error("作业版本失效");
  return result;
}
async function get(id: string) {
  z.string().uuid().parse(id);
  const current = registry.jobs.get(id);
  if (current) return current;
  const folder = path.join(/* turbopackIgnore: true */ jobsRoot, id);
  const input = jobRequest.parse(
    JSON.parse(await readFile(path.join(folder, "input.json"), "utf8")),
  );
  const events = (await readFile(path.join(folder, "events.jsonl"), "utf8"))
    .split("\n")
    .filter(Boolean)
    .map((line) => JSON.parse(line));
  const saved = JSON.parse(
    await readFile(path.join(folder, "result.json"), "utf8"),
  );
  const runtime = new Set<string>();
  try {
    for (const line of (
      await readFile(path.join(folder, "runtime.jsonl"), "utf8")
    ).split("\n"))
      if (line) runtime.add(JSON.parse(line).eventId);
  } catch {}
  const job: Job = {
    id,
    folder,
    input,
    events,
    done: true,
    programHash:
      saved.status === "ready"
        ? (saved.compiled?.hash ?? saved.programHash)
        : undefined,
    listeners: new Set(),
    runtime,
    writing: Promise.resolve(),
  };
  if (events.at(-1)?.type !== "end") throw Error("任务中断，请重新提交");
  registry.jobs.set(id, job);
  registry.requests.set(input.clientRequestId, job);
  return job;
}
export async function artifact(id: string, key: string) {
  if (!Object.hasOwn(artifacts, key))
    return Response.json({ error: "未知产物" }, { status: 404 });
  const job = await get(id);
  await job.writing;
  const data = await readFile(
    /*turbopackIgnore: true*/ path.join(
      /*turbopackIgnore: true*/ job.folder,
      artifacts[key],
    ),
  );
  const type =
    key === "top" || key === "oblique"
      ? "image/png"
      : /\.(st|py|jsonl)$/.test(artifacts[key])
        ? "text/plain; charset=utf-8"
        : "application/json";
  return new Response(new Uint8Array(data), {
    headers: {
      "Content-Type": type,
      "X-Content-Type-Options": "nosniff",
      "X-Content-SHA256": hash(data),
      "Cache-Control": "no-store",
    },
  });
}
export async function events(req: Request, id: string) {
  const job = await get(id);
  let cursor = Math.max(
    0,
    Number(
      req.headers.get("last-event-id") ||
        new URL(req.url).searchParams.get("after") ||
        0,
    ),
  );
  if (!Number.isSafeInteger(cursor) || cursor > job.events.length)
    throw Error("事件游标无效");
  const encoder = new TextEncoder();
  let unsubscribe = () => {};
  const stream = new ReadableStream({
    start(controller) {
      let closed = false;
      const send = () => {
        while (!closed && cursor < job.events.length) {
          const entry = job.events[cursor++];
          controller.enqueue(
            encoder.encode(
              "id: " + entry.seq + "\ndata: " + JSON.stringify(entry) + "\n\n",
            ),
          );
          if (entry.type === "end") {
            unsubscribe();
            controller.close();
            return;
          }
        }
        if (job.done && !closed) {
          unsubscribe();
          controller.close();
        }
      };
      unsubscribe = () => {
        closed = true;
        job.listeners.delete(send);
        req.signal.removeEventListener("abort", unsubscribe);
      };
      job.listeners.add(send);
      req.signal.addEventListener("abort", unsubscribe, { once: true });
      send();
    },
    cancel() {
      unsubscribe();
    },
  });
  return new Response(stream, {
    headers: {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-store, no-transform",
      "X-Accel-Buffering": "no",
    },
  });
}
export async function action(id: string, raw: unknown) {
  const job = await get(id);
  const cmd = z
    .object({
      action: z.enum(["cancel", "retry", "clarify", "generate"]),
      order: z.string().optional(),
      clientRequestId: z.string().uuid().optional(),
    })
    .parse(raw);
  if (cmd.action === "cancel") {
    if (!job.done) {
      if (job.finishing)
        return Response.json({ jobId: id, status: "finishing" });
      job.child?.kill();
      await complete(job, "已取消任务", "CANCELLED");
    }
    return Response.json({
      jobId: id,
      status: job.events.at(-1)?.code ?? "cancelled",
    });
  }
  if (!job.done) throw Error("原任务尚未结束");
  return submit({
    ...job.input,
    parentJobId: id,
    clientRequestId: cmd.clientRequestId ?? randomUUID(),
    order: cmd.order ?? job.input.order,
    ...(cmd.action === "generate"
      ? { mode: "generate", resume: id }
      : cmd.action === "retry"
        ? {}
        : { mode: "plan-and-run", resume: undefined }),
  });
}
export async function runtimeEvents(id: string, raw: unknown) {
  const job = await get(id);
  if (!job.done || !job.programHash) throw Error("此任务没有可执行程序");
  const rows = z
    .array(
      z
        .object({
          eventId: z.string().min(1).max(160),
          jobId: z.literal(id),
          programHash: z.literal(job.programHash),
          runId: z.string().min(1),
          tick: z.number().int().nonnegative(),
        })
        .passthrough(),
    )
    .max(500)
    .parse(raw);
  const fresh = rows.filter((r) => {
    if (job.runtime.has(r.eventId)) return false;
    job.runtime.add(r.eventId);
    return true;
  });
  const seq = job.runtime.size - fresh.length;
  if (fresh.length) {
    const file = path.join(job.folder, "runtime.jsonl");
    const write = job.writing.then(() =>
      appendFile(
        file,
        fresh
          .map((row, i) =>
            JSON.stringify({ ...row, jobId: id, seq: seq + i + 1 }),
          )
          .join("\n") + "\n",
      ),
    );
    job.writing = write.catch(() => {
      for (const r of fresh) job.runtime.delete(r.eventId);
    });
    await write;
  }
  return Response.json({
    jobId: id,
    accepted: fresh.length,
    total: job.runtime.size,
  });
}
