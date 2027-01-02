import { members } from "@/features/bom/model";
import { pairing } from "./assistantGeometry";
import { useWorkspace } from "@/stores/workspace";
import { useDisplay } from "@/stores/display";
import {
  projectKey,
  freezeScene,
  runGenerated,
  attachResult,
  useJobs,
} from "@/stores/jobs";
import { artifact } from "./jobArtifacts";
import { useJournal, planningEvent, type RunLog } from "./runtimeJournal";
import { sceneRuntimeController } from "./SceneRuntimeController";
import { runtimeController } from "./RuntimeController";
import type { Frame, Prompt, Report, ResultBlock } from "@/contracts/assistant";
import type { JobResult } from "@/contracts/jobs";

export function sceneContext(): Prompt["scene"] {
  const {
    project,
    sceneMeta,
    selectedSceneDeviceId,
    selectedId,
    documentLocked,
  } = useWorkspace.getState();
  const job = useJobs.getState();
  return {
    key: projectKey(),
    id: sceneMeta?.sceneId ?? "",
    revision: project?.revision ?? 0,
    loaded: !!(project?.instances.length || project?.scenePackages?.length),
    locked: documentLocked,
    selected: selectedSceneDeviceId ?? selectedId ?? undefined,
    jobId: job.key === projectKey() ? job.result?.jobId : undefined,
  };
}
export function runSummary(r: RunLog): Report {
  return {
    runId: r.runId,
    jobId: r.jobId!,
    programHash: r.programHash!,
    status: r.status,
    tick: r.tick,
    delivered: r.delivered,
    total: r.total,
    unit: r.unit,
    verified: r.verified,
    resourcesReleased: r.resourcesReleased,
    fault: r.fault?.message.slice(0, 1000),
  };
}
export async function respond(frame: Frame) {
  const { key, args = {}, prompt } = frame;
  const here = () => projectKey() === key;
  if (!here()) throw Error("已切换场景，原指令停止");
  const state = useWorkspace.getState(),
    project = state.project;
  if (!project) throw Error("现场未就绪");
  if (prompt === "snapshot") {
    if (state.documentLocked || useJobs.getState().busy)
      throw Error("请先结束当前作业或仿真");
    const initial = state.sceneMeta?.sampleOrder;
    const order =
      args.source !== "message" && initial && initial.instruction === args.order
        ? JSON.stringify(initial)
        : args.order;
    const { snapshot, snapshotHash } = await freezeScene(here);
    return {
      sceneId: snapshot.sceneId,
      revision: snapshot.revision,
      snapshotHash,
      order,
    };
  }
  if (prompt === "runtime.status" || prompt === "runtime.diagnose") {
    const r = useJournal.getState().current;
    if (
      !r ||
      r.sceneId !== state.sceneMeta?.sceneId ||
      r.revision !== project.revision
    )
      return {
        kind: "runtime",
        title: "本次修订尚未运行",
        columns: ["状态", "交付", "仿真步", "核验"],
        rows: [
          {
            id: "idle",
            cells: ["尚未运行", "—", "—", "待运行"],
            detail: "目前没有运行回执。生成程序后需由用户确认启动。",
          },
        ],
      } satisfies ResultBlock;
    const last = r.fault ?? r.events.at(-1);
    return {
      kind: "runtime",
      title: "运行 " + r.runId.slice(0, 8),
      columns: ["状态", "交付", "仿真步", "核验"],
      rows: [
        {
          id: r.runId,
          cells: [
            r.status,
            r.delivered + "/" + r.total + " " + r.unit,
            String(r.tick),
            r.verified ? "通过" : "尚未通过",
          ],
          detail: [last?.actor, last?.stepId, last?.node, last?.message]
            .filter(Boolean)
            .join(" · "),
        },
      ],
    } satisfies ResultBlock;
  }
  const list = members(project),
    filter = (args.filter ?? "").toLowerCase();
  const devices =
    prompt === "device.describe"
      ? list.filter((x) => x.id.toLowerCase() === args.device.toLowerCase())
      : list.filter(
          (x) =>
            !filter ||
            [x.name, x.type, x.id].join(" ").toLowerCase().includes(filter) ||
            (/机械臂|机器人|robot/.test(filter) &&
              /robot|机械臂/.test(x.type + " " + x.name)),
        );
  const exits = (project.scenePackages?.[0]?.bundle.environment ?? [])
    .filter((e) => e.kind === "material_takeaway")
    .flatMap((e) => (Array.isArray(e.sources) ? e.sources.map(String) : []));
  return {
    kind: "devices",
    pairing: pairing(project.scenePackages?.[0]?.bundle, exits),
    title: "设备 · " + devices.length + " 项",
    columns: ["编号", "设备", "类型", "接口 / 信号"],
    rows: devices.map((x) => ({
      id: x.id,
      actor: x.id,
      cells: [
        x.id,
        x.name,
        x.type ?? "未知",
        x.ports.length + " / " + x.signals.length,
      ],
      detail: [
        (exits.includes(x.id + ".exit") ? "物料出口 " : "") +
          "行为 " +
          (x.behaviors.join("、") || "未发布"),
        "空间接口 " + (x.ports.join("、") || "无"),
        "信号 " + (x.signals.join("、") || "无"),
        x.bound ? "已绑定模型" : "缺模型绑定",
      ]
        .join(" · ")
        .slice(0, 5500),
    })),
  } satisfies ResultBlock;
}

export async function jobUpdate(f: Frame) {
  const active = () => f.key === projectKey();
  if (!active()) return;
  if (f.type === "job.started") {
    useJobs.setState({
      key: f.key,
      token: f.turnId,
      provider: "local",
      busy: true,
      events: [],
      jobId: f.jobId!,
      order: f.text!,
      error: undefined,
      result: undefined,
      stepId: undefined,
      pointId: undefined,
    });
    return;
  }
  const owned = () => active() && useJobs.getState().token === f.turnId;
  if (!owned()) return;
  if (f.jobEvent) {
    const event = f.jobEvent;
    planningEvent(event);
    useJobs.setState((s) => ({ events: [...s.events, event] }));
    useWorkspace
      .getState()
      .log(event.message, event.level === "error" ? "warning" : event.level);
  }
  if (f.job) {
    const { jobId, order } = f.job;
    try {
      const r = await artifact<JobResult>(jobId, "result");
      const context = sceneContext();
      if (
        !owned() ||
        r.jobId !== jobId ||
        r.sceneId !== context.id ||
        r.revision !== context.revision
      )
        throw Error("产物已过期");
      await attachResult(f.key, order, r, owned);
      if (owned())
        useDisplay.setState({
          version: r.program ? "generated" : "existing",
          view: "scene",
        });
    } finally {
      if (owned()) useJobs.setState({ busy: false });
    }
  }
}
export function checkedProgram(f: Frame) {
  const a = f.approval,
    state = useWorkspace.getState(),
    job = useJobs.getState();
  const r = job.result;
  const prior = useJournal.getState().current;
  const retry = a?.replaces;
  if (
    retry &&
    (!prior ||
      prior.runId !== retry.runId ||
      prior.jobId !== retry.jobId ||
      prior.status !== "failed" ||
      prior.delivered !== 0 ||
      !prior.resourcesReleased)
  )
    throw Error("仅可对尚未交付且已停稳的原版本确认重跑");
  if (
    !a ||
    Date.now() > a.expires ||
    (state.documentLocked && !retry) ||
    job.busy ||
    job.key !== f.key ||
    projectKey() !== f.key ||
    !r ||
    r.jobId !== a.jobId ||
    r.program?.hash !== a.programHash ||
    r.compiled?.goalHash !== a.goalHash ||
    r.snapshotHash !== a.snapshotHash ||
    r.revision !== a.revision ||
    r.sceneId !== a.sceneId
  )
    throw Error("运行许可已过期或现场版本变化，请重新核对");
  return r;
}
export async function launch(f: Frame) {
  const r = checkedProgram(f);
  const id = useWorkspace.getState().activeSceneId;
  const prior = id && sceneRuntimeController.snapshot(id);
  if (f.approval?.replaces && !id) runtimeController.reset();
  if (
    id &&
    prior &&
    ["succeeded", "cancelled", "failed"].includes(prior.status)
  )
    sceneRuntimeController.detach(id);
  await runGenerated(r);
  const run = useJournal.getState().current;
  if (!run || run.jobId !== r.jobId || run.programHash !== r.program?.hash)
    throw Error("未收到本次运行的启动回执");
  return run;
}
