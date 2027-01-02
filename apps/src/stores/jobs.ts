import { projectRepository } from "@/services/BrowserProjectRepository";
import { sha256 } from "@/domain/validateGlb";
import { planningEvent } from "@/services/runtimeJournal";
import { create } from "zustand";
import type {
  JobEvent,
  JobRequest,
  JobResult,
  PathSegment,
} from "@/contracts/jobs";
import { useWorkspace } from "./workspace";
import { useDisplay } from "./display";
import { currentDocument } from "@/services/SceneLibraryRepository";
import { post, artifact, artifactBytes } from "@/services/jobArtifacts";
import { compileTransferWorkcell } from "@/domain/runtime/compileTransferWorkcell";
export {
  post,
  artifact,
  artifactBytes,
  artifactURL,
} from "@/services/jobArtifacts";
import { showSource } from "@/services/programSources";
import { sceneRuntimeController } from "@/services/SceneRuntimeController";
import { runtimeController } from "@/services/RuntimeController";
import defaults from "../../algorithms/resources/orders.json";

type Provider = JobRequest["provider"];
type Layer = "points" | "interfaces" | PathSegment["kind"];
interface History {
  id: string;
  key: string;
  order: string;
  status: JobResult["status"];
  provider: Provider;
  time: number;
}
interface Jobs {
  key: string;
  token: string;
  busy: boolean;
  order: string;
  provider: Provider;
  jobId: string;
  events: JobEvent[];
  history: History[];
  result?: JobResult;
  error?: string;
  pointId?: string;
  stepId?: string;
  layers: Record<Layer, boolean>;
  xray: boolean;
}
export const useJobs = create<Jobs>(() => ({
  key: "",
  token: "",
  busy: false,
  provider: "local",
  jobId: "",
  order: "",
  events: [],
  history: [],
  layers: {
    points: true,
    loaded: true,
    empty: true,
    logical: true,
    interfaces: true,
  },
  xray: false,
}));
const get = useJobs.getState,
  set = useJobs.setState;
export function projectKey() {
  const { project, sceneMeta, activeSceneId } = useWorkspace.getState();
  return [
    project?.id,
    sceneMeta?.sceneId,
    activeSceneId,
    project?.revision,
  ].join(":");
}
export function defaultOrder() {
  const { project, activeSceneId, sceneMeta } = useWorkspace.getState();
  if (sceneMeta?.sampleOrder) return sceneMeta.sampleOrder.instruction;
  const pkg = project?.scenePackages?.find((p) => p.id === activeSceneId);
  if (pkg) return (defaults as Record<string, string>)[pkg.bundle.id] ?? "";
  if (!project?.instances.length) return "";
  return "将这件缸体输送至带尾，再由机械臂抓取并放回该输送带中心";
}
export function requestOrder(value: string, provider = get().provider) {
  if (useWorkspace.getState().documentLocked) return;
  const previous = get();
  const stale = get().order !== value || get().provider !== provider;
  if (!stale && get().key === projectKey()) return;
  if (previous.busy && previous.jobId)
    void post("/api/jobs/" + previous.jobId + "/actions", {
      action: "cancel",
    }).catch(() => {});
  useDisplay.setState({ view: "scene", script: null, version: "existing" });
  set({
    order: value,
    provider,
    key: projectKey(),
    result: undefined,
    error: undefined,
    pointId: undefined,
    stepId: undefined,
    jobId: "",
    token: "",
    busy: false,
    events: [],
  });
}
export function useActiveResult() {
  const key = useWorkspace(() => projectKey());
  return useJobs((s) => (s.key === key ? s.result : undefined));
}

export function requestScene() {
  const doc = currentDocument();
  const p = doc.project;
  const common = { sceneId: doc.sceneId, name: doc.name, revision: p.revision };
  if (p.scenePackages?.length) {
    const pkg = p.scenePackages.find(
      (s) => s.id === useWorkspace.getState().activeSceneId,
    );
    if (!pkg || p.scenePackages.length !== 1 || p.instances.length)
      throw Error("请仅选择一个装配现场，额外设备需纳入同一物理装配");
    return {
      ...common,
      package: { id: pkg.bundle.id, bundleHash: pkg.bundleHash },
      programHash: pkg.bundle.source_hashes["process.py"],
    };
  }
  if (!p.instances.length) throw Error("请先拖入设备或加载已有场景");
  const used = new Set(p.instances.map((i) => i.specId));
  return {
    ...common,
    coordinate_system: doc.coordinate_system,
    environment: doc.environment,
    drive_groups: doc.drive_groups,
    slots: doc.slots,
    initial: doc.initial,
    locations: doc.locations,
    instances: p.instances,
    connections: p.connections ?? [],
    definitions: p.definitions
      .filter((d) => used.has(d.specId))
      .map(({ specId, revision, deviceType, asset, spatialInterfaces }) => ({
        specId,
        revision,
        deviceType,
        asset,
        spatialInterfaces,
      })),
  };
}

function stream(job: string, receive: (e: JobEvent) => void) {
  return new Promise<void>((resolve, reject) => {
    const events = new EventSource("/api/jobs/" + job + "/events");
    let last = 0;
    let attempts = 0;
    const timeout = setTimeout(() => {
      events.close();
      reject(Error("任务事件超时，请查看服务状态"));
    }, 260000);
    function finish(error?: string) {
      events.close();
      clearTimeout(timeout);
      if (error) reject(Error(error));
      else resolve();
    }
    events.onerror = () => {
      if (++attempts >= 5 || events.readyState === EventSource.CLOSED)
        finish("任务连接中断，请重试");
    };
    events.onmessage = ({ data }) => {
      const event: JobEvent = JSON.parse(data);
      if (event.jobId !== job || event.seq <= last) return;
      if (event.seq !== last + 1) return finish("任务事件缺失");
      last = event.seq;
      if (event.type === "end") {
        finish();
        return;
      }
      receive(event);
    };
  });
}
function remember(key: string, order: string, result: JobResult) {
  const entry: History = {
    id: result.jobId,
    key,
    order,
    provider: result.provider as Provider,
    status: result.status,
    time: Date.now(),
  };
  set((s) => ({
    history: [entry, ...s.history.filter((item) => item.id !== entry.id)].slice(
      0,
      60,
    ),
  }));
}
export async function selectResult(h: History) {
  if (get().busy || useWorkspace.getState().documentLocked) return;
  if (projectKey() !== h.key) {
    set({ error: "该记录属于其他修订，只可查看原始产物。" });
    return;
  }
  const token = crypto.randomUUID();
  set({ token });
  const result = await artifact<JobResult>(h.id, "result");
  if (
    projectKey() !== h.key ||
    get().busy ||
    get().token !== token ||
    useWorkspace.getState().documentLocked
  )
    return;
  if (result.jobId !== h.id) throw Error("历史任务版本不一致");
  useDisplay.setState({
    version: result.program ? "generated" : "existing",
    script: null,
  });
  set({
    jobId: h.id,
    order: h.order,
    provider: h.provider,
    key: h.key,
    result,
    events: [],
    pointId: undefined,
    stepId: undefined,
    error: undefined,
  });
}
export function showGenerated(result: JobResult, line?: number) {
  if (!result.program) return;
  const { program } = result;
  return showSource(async () => ({
    name: "生成版/process.py",
    version: "生成工艺 · " + result.jobId.slice(0, 8),
    hash: program.hash,
    text: program.source,
    language: "python",
    line,
  }));
}
export function focusActor(actor: string) {
  const state = useWorkspace.getState();
  const pkg = state.project?.scenePackages?.find(
    (p) => p.id === state.activeSceneId,
  );
  if (pkg) state.select(pkg.id, actor);
  else state.select(actor);
  useDisplay.setState({ left: "bom", right: "device" });
}

export async function freezeScene(active: () => boolean) {
  const snapshot = requestScene();
  const { snapshotHash, missing } = await post<{
    snapshotHash: string;
    missing: string[];
  }>("/api/scene-snapshots", snapshot);
  for (const hash of missing) {
    if (!active()) throw Error("现场已变化，快照已失效");
    const d =
      "definitions" in snapshot &&
      snapshot.definitions?.find((d) => d.asset.sha256 === hash);
    const blob =
      d &&
      d.asset.assetId &&
      (await projectRepository.getAsset(d.asset.assetId));
    if (!blob || (await sha256(await blob.arrayBuffer())) !== hash)
      throw Error("模型缺失或摘要不符 · " + hash.slice(0, 12));
    const res = await fetch("/api/scene-snapshots", {
      method: "PUT",
      headers: { "X-AC-Snapshot": snapshotHash, "X-AC-Model": hash },
      body: blob,
    });
    if (!res.ok) throw Error("模型上传校验失败 · " + hash.slice(0, 12));
  }
  if (!active()) throw Error("现场已变化，快照已失效");

  return { snapshot, snapshotHash };
}

export async function attachResult(
  key: string,
  order: string,
  result: JobResult,
  active: () => boolean,
) {
  const jobId = result.jobId;
  const provider = result.provider as Provider;
  remember(key, order, result);
  if (!active()) return;
  if (result.program && result.compiled) {
    const design = await designHash();
    if (!active()) return;
    useWorkspace.setState((s) =>
      s.sceneMeta
        ? {
            dirty: true,
            sceneMeta: {
              ...s.sceneMeta,
              artifacts: [
                {
                  kind: "generated",
                  jobId,
                  design,
                  order,
                  provider,
                  hash: result.program!.hash,
                  time: Date.now(),
                },
                ...s.sceneMeta.artifacts.filter((a) => a.jobId !== jobId),
              ].slice(0, 32),
            },
          }
        : {},
    );
  }
  set({
    key,
    jobId,
    order,
    provider,
    result,
    busy: false,
    error: undefined,
    pointId: undefined,
    stepId: undefined,
  });
  useDisplay.setState({ version: result.program ? "generated" : "existing" });
  if (result.points && !useWorkspace.getState().selectedSceneDeviceId)
    useWorkspace.getState().select(null);
}

export async function submitOrder(
  mode: JobRequest["mode"],
  start = mode === "plan-and-run" || mode === "run-existing",
) {
  const key = projectKey(),
    state = get();
  if (
    (state.busy && state.key === key) ||
    useWorkspace.getState().documentLocked
  )
    return;
  const token = crypto.randomUUID();
  const active = () => get().token === token && key === projectKey();
  const order = state.key === key ? state.order : defaultOrder();
  const provider = state.provider;
  set({
    key,
    token,
    order,
    busy: true,
    jobId: "",
    result: undefined,
    error: undefined,
    events: [],
    pointId: undefined,
    stepId: undefined,
  });
  useDisplay.setState({ script: null, view: "scene" });
  try {
    const { snapshot, snapshotHash } = await freezeScene(active);
    if (!active()) return;
    const initial = useWorkspace.getState().sceneMeta?.sampleOrder;
    const submitted =
      initial && initial.instruction === order
        ? JSON.stringify(initial)
        : order;
    const parentJobId =
      state.key === key &&
      state.result?.snapshotHash === snapshotHash &&
      state.result?.provider === provider
        ? state.result.jobId
        : undefined;
    const { jobId } = await post<{ jobId: string }>("/api/jobs", {
      sceneId: snapshot.sceneId,
      revision: snapshot.revision,
      snapshotHash,
      clientRequestId: token,
      parentJobId,
      order: submitted,
      provider,
      mode,
      resume: mode === "generate" ? state.result?.jobId : undefined,
      controlCall: provider !== "local" && mode !== "plan",
      programHash: "programHash" in snapshot ? snapshot.programHash : undefined,
    });
    if (get().token !== token) {
      await post("/api/jobs/" + jobId + "/actions", { action: "cancel" });
      return;
    }
    if (active()) set({ jobId });
    await stream(jobId, (event) => {
      if (!active()) return;
      planningEvent(event);
      set((s) => ({ events: [...s.events, event] }));
      useWorkspace
        .getState()
        .log(
          event.stage + " · " + event.message,
          event.level === "error" ? "warning" : event.level,
        );
    });
    const result = await artifact<JobResult>(jobId, "result");
    if (
      result.jobId !== jobId ||
      result.sceneId !== snapshot.sceneId ||
      result.snapshotHash !== snapshotHash ||
      result.revision !== snapshot.revision
    )
      throw Error("任务版本不匹配");
    await attachResult(key, order, result, active);
    if (start && result.status === "ready" && active()) {
      if (mode !== "run-existing") {
        await runGenerated(result);
        return;
      }
      const scene = useWorkspace.getState().project?.scenePackages?.[0];
      if (mode === "run-existing" && scene) {
        const run = await sceneRuntimeController.prepare(
          scene,
          "validation",
          undefined,
          result.jobId,
        );
        if (run && active()) sceneRuntimeController.start(scene.id);
      }
    }
  } catch (e) {
    if (active())
      set({ error: e instanceof Error ? e.message : String(e), busy: false });
  } finally {
    if (get().token === token) set({ busy: false });
  }
}

export async function cancelOrder() {
  const { jobId } = get();
  const id = sceneRuntimeController.activeSessionId();
  if (id) {
    if (sceneRuntimeController.readiness(id)?.status === "preparing")
      sceneRuntimeController.cancelPrepare(id);
    else sceneRuntimeController.stop(id);
    return;
  }
  if (runtimeController.isBusy()) {
    runtimeController.stop();
    return;
  }
  return cancelPlanning(jobId);
}

export async function cancelPlanning(jobId: string) {
  if (get().jobId === jobId)
    set({ token: "", busy: false, error: "已取消任务" });
  if (jobId)
    await post("/api/jobs/" + jobId + "/actions", { action: "cancel" });
}

export async function runGenerated(result: JobResult) {
  const { project, documentLocked } = useWorkspace.getState();
  const { compiled, program, points, jobId } = result;
  const valid = () =>
    get().result === result &&
    get().key === projectKey() &&
    useWorkspace.getState().project === project;
  if (
    !project ||
    documentLocked ||
    !valid() ||
    !compiled ||
    !program ||
    !points?.geometry_feasible ||
    program.hash !== compiled.hash ||
    points.candidate_sha256 !== compiled.pointsHash
  )
    throw Error("生成版本不可用或已过期，请重新规划");
  const lockedPoints = await artifact<NonNullable<JobResult["points"]>>(
    jobId,
    "points",
  );
  if (JSON.stringify(lockedPoints) !== JSON.stringify(points) || !valid())
    throw Error("点表内容或当前任务已变更");
  if (program.bindingHash) {
    const links = await artifact<
      Record<string, { step: string; stepIds: string[]; transitions: string[] }>
    >(jobId, "calls", program.bindingHash);
    const selected = new Set(points.points.map((p) => p.transition));
    const attached = new Set(
      Object.values(links).flatMap((v) => v.transitions),
    );
    if (
      !valid() ||
      Object.keys(links).length !== Object.keys(program.lineMap).length ||
      selected.size !== attached.size ||
      ![...selected].every((id) => attached.has(id)) ||
      Object.entries(links).some(
        ([id, row]) =>
          program.lineMap[id] !== row.step ||
          JSON.stringify(row.stepIds) !==
            JSON.stringify(program.routeMap?.[id]),
      )
    )
      throw Error("调用映射已变化，请重新生成并验收");
  }
  if (compiled.kind === "transfer") {
    const [raw, tree, goal] = await Promise.all([
      artifactBytes(jobId, "program", program.hash),
      artifact<{ body: unknown }>(jobId, "tree", compiled.treeHash),
      artifact<{ material: string; target: string }>(
        jobId,
        "goal",
        compiled.goalHash,
      ),
    ]);
    const selection = compiled.selection;
    if (
      !selection ||
      new TextDecoder().decode(raw) !== program.source ||
      JSON.stringify(tree.body) !== JSON.stringify(program.body) ||
      !valid()
    )
      throw Error("生成 DSL 校验失败");
    const cell = compileTransferWorkcell(project, selection, tree.body);
    const target = points.bindings.placement_center_m as number[];
    if (
      goal.material !== selection.material ||
      goal.target !== cell.destination ||
      !cell.robot.placementCenter?.every(
        (v, i) => Math.abs(target[i] - v) < 0.001,
      )
    )
      throw Error("取放目标与任务书、点表不一致");
    await runtimeController.prepareTransfer(
      project,
      selection,
      tree.body,
      result,
    );
  } else {
    const active = project.scenePackages?.find(
      (s) => s.id === useWorkspace.getState().activeSceneId,
    );
    if (!active) throw Error("找不到运行场景");
    const run = await sceneRuntimeController.prepare(
      active,
      "validation",
      result,
    );
    if (run && valid()) sceneRuntimeController.start(active.id);
  }
}

async function designHash() {
  const snapshot = requestScene();
  const physics =
    "package" in snapshot
      ? { package: snapshot.package }
      : {
          definitions: snapshot.definitions,
          instances: snapshot.instances,
          connections: snapshot.connections,
          environment: snapshot.environment,
          initial: snapshot.initial,
          slots: snapshot.slots,
          locations: snapshot.locations,
          drive_groups: snapshot.drive_groups,
        };
  const text = JSON.stringify(physics, (_key, v) =>
    v && typeof v === "object" && !Array.isArray(v)
      ? Object.fromEntries(
          Object.keys(v)
            .sort()
            .map((k) => [k, v[k]]),
        )
      : v,
  );
  return sha256(new TextEncoder().encode(text).buffer);
}

/** Reattach a source by both its digest and the complete current design, never by case id. */
export async function restoreGenerated(reference: Record<string, unknown>) {
  const key = projectKey();
  if (useWorkspace.getState().documentLocked || get().busy) return;
  if (
    typeof reference.jobId !== "string" ||
    !/^[a-f0-9-]{36}$/.test(reference.jobId) ||
    (await designHash()) !== reference.design
  )
    throw Error("场景装配或源模型与生成版本不一致，请重新规划");
  const candidate = await artifact<JobResult>(reference.jobId, "result");
  if (
    key !== projectKey() ||
    get().busy ||
    useWorkspace.getState().documentLocked
  )
    return;
  if (
    !candidate.compiled ||
    candidate.program?.hash !== reference.hash ||
    candidate.compiled.hash !== reference.hash
  )
    throw Error("工艺版本或程序摘要已变化");
  const order = String(reference.order);
  remember(key, order, candidate);
  set({
    key,
    jobId: reference.jobId,
    result: candidate,
    order,
    provider: candidate.provider as Provider,
    error: undefined,
    events: [],
    pointId: undefined,
    stepId: undefined,
  });
  useDisplay.setState({ version: "generated" });
  await showGenerated(candidate);
}
