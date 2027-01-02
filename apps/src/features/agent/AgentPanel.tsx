import { RunFeedback } from "./RunFeedback";
import { useJournal } from "@/services/runtimeJournal";
import { useRef, useSyncExternalStore, useEffect, useState } from "react";
import {
  ArrowUpRight,
  Check,
  FileCode2,
  FolderInput,
  LoaderCircle,
  Play,
  Route,
  TriangleAlert,
  X,
} from "lucide-react";
import { useWorkspace } from "@/stores/workspace";
import {
  useJobs,
  useActiveResult,
  projectKey,
  defaultOrder,
  submitOrder,
  requestOrder,
  cancelOrder,
  artifactURL,
  showGenerated,
  runGenerated,
  selectResult,
  focusActor,
} from "@/stores/jobs";
import { runtimeController } from "@/services/RuntimeController";
import { sceneRuntimeController } from "@/services/SceneRuntimeController";
import { useActiveScene } from "@/hooks/useActiveScene";
import { reportError } from "@/commands/workspaceCommands";
import type { Stage, JobRequest } from "@/contracts/jobs";
import styles from "./AgentPanel.module.css";
const stages: Record<Stage, string> = {
  observation: "观测",
  routes: "工步",
  points: "求点",
  generate: "生成",
  compile: "编译",
  run: "运行",
  accept: "验收",
};

export function AgentPanel() {
  const { documentLocked, project } = useWorkspace();
  const job = useJobs(),
    key = projectKey(),
    result = useActiveResult();
  const order = job.key === key ? job.order : defaultOrder();
  const cell = useSyncExternalStore(
    runtimeController.subscribe,
    runtimeController.snapshot,
    runtimeController.snapshot,
  );
  const active = useActiveScene();
  const runtime = useSyncExternalStore(
    sceneRuntimeController.subscribe,
    () => (active ? sceneRuntimeController.snapshot(active.id) : undefined),
    () => undefined,
  );
  const simulation = runtime?.status ?? cell.workcell?.status;
  const accepted = useJournal((s) => s.current?.verified);
  const file = useRef<HTMLInputElement>(null);
  const same = job.key === key,
    events = same ? job.events : [];
  const busy = same && job.busy;
  const [budget, setBudget] = useState<{
    llm: number;
    dashscope: number;
    limit: number;
  }>();
  const remote = job.provider !== "local";
  const remaining =
    job.provider !== "local" && budget
      ? Math.max(0, budget.limit - budget[job.provider])
      : undefined;
  const disabled = busy || documentLocked || !order.trim() || remaining === 0;
  useEffect(() => {
    if (!remote || busy) return;
    const request = new AbortController();
    void fetch("/api/jobs", { cache: "no-store", signal: request.signal })
      .then((r) => (r.ok ? r.json() : undefined))
      .then((answer) => {
        if (!request.signal.aborted) setBudget(answer);
      })
      .catch(() => {
        if (!request.signal.aborted) setBudget(undefined);
      });
    return () => request.abort();
  }, [remote, job.provider, busy]);
  const issue = result?.error;
  const history = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const node = history.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [events.length, job.error, result?.jobId]);
  return (
    <section className={styles.panel} aria-label="订单与 Agent">
      <div className={styles.head}>
        <b>工艺助手</b>
        <small>
          修订 {project?.revision}{" "}
          {same && job.jobId ? "· " + job.jobId.slice(0, 8) : ""}
        </small>
      </div>
      <div className={styles.stages}>
        {(Object.keys(stages) as Stage[]).map((stage, i) => {
          const records = events.filter((e) => e.stage === stage);
          const last = records.at(-1);
          const state =
            (stage === "run" || stage === "accept") && simulation
              ? simulation === "succeeded"
                ? stage === "run" || accepted
                  ? "done"
                  : "failed"
                : simulation === "running" ||
                    simulation === "paused" ||
                    simulation === "stopping"
                  ? stage === "run"
                    ? "running"
                    : "pending"
                  : "failed"
              : issue?.stage === stage
                ? "failed"
                : last?.done
                  ? "done"
                  : last && busy
                    ? "running"
                    : result?.status === "planned" && i > 2
                      ? "skipped"
                      : "pending";
          const elapsed =
            last && records.length > 1
              ? ((last.time - records[0].time) / 1000).toFixed(1) + " s"
              : "";
          return (
            <span
              key={stage}
              data-status={state}
              title={last?.message ?? stages[stage]}
            >
              {state === "done" ? (
                <Check size={11} />
              ) : state === "running" ? (
                <LoaderCircle size={11} />
              ) : (
                <i />
              )}
              {stages[stage]}
              <small>{state === "skipped" ? "跳过" : elapsed}</small>
            </span>
          );
        })}
      </div>
      <RunFeedback />
      <div ref={history} className={styles.history}>
        {!result && !busy && (
          <p>
            基于当前场景的设备契约与几何规划。可以先查看落点，再生成程序并仿真。
          </p>
        )}
        {same && job.jobId && <p className={styles.user}>{order}</p>}
        {simulation && (
          <p data-testid="active-simulation">
            {runtime?.runId?.slice(0, 8) ?? "组合工艺"} · {simulation} · tick{" "}
            {runtime?.tick ?? cell.tick} ·{" "}
            {runtime?.process.activations
              .filter(
                (a) =>
                  a.requestId &&
                  !["succeeded", "cancelled", "failed"].includes(a.state),
              )
              .map((a) => a.node)
              .join(" · ") ?? cell.workcell?.step}
          </p>
        )}
        {events.map((event) => (
          <div
            key={event.seq}
            className={styles.event}
            data-level={event.level}
          >
            <small>{stages[event.stage]}</small>
            {event.message}
          </div>
        ))}
        {same && job.error && (
          <p className="warning-note" role="status">
            {job.error}
          </p>
        )}
        {issue && (
          <div role="alert" className={styles.problem}>
            <b>
              <TriangleAlert size={13} /> {stages[issue.stage]} · {issue.code}
            </b>
            <p>{issue.message}</p>
            {issue.device && (
              <button onClick={() => focusActor(issue.device!)}>
                定位设备 {issue.device}
              </button>
            )}
          </div>
        )}
        {result && (
          <>
            <h4>
              {result.status === "planned"
                ? "规划完成"
                : result.status === "ready"
                  ? "工艺已编译"
                  : result.status === "clarify"
                    ? "需要补充订单"
                    : result.status === "cancelled"
                      ? "任务已取消"
                      : "已阻断"}
            </h4>
            {result.proposal && !result.proposal.valid && (
              <p className="warning-text">
                已拒绝模型首稿 · {result.proposal.reason}
                。采用经校验的本地调度。
              </p>
            )}
            {result.order && (
              <p>
                {result.order.quantity} {result.order.unit} ·{" "}
                {result.points?.points.length ?? 0} 个落点 ·{" "}
                {result.duration_s?.toFixed(2)} s
              </p>
            )}
            {result.steps?.map((s) => (
              <button
                key={s.id}
                className={styles.step}
                aria-pressed={s.id === job.stepId}
                onClick={() =>
                  useJobs.setState({
                    stepId: job.stepId === s.id ? undefined : s.id,
                    pointId: undefined,
                  })
                }
              >
                <small>{s.id}</small>
                <span>{s.name}</span>
                <code>{s.transitions[0].actor}</code>
              </button>
            ))}
            {result.program && !documentLocked && (
              <button
                className="primary full-width"
                onClick={() => void runGenerated(result).catch(reportError)}
              >
                运行生成版本
              </button>
            )}
            {result.program && (
              <button
                className="script-row"
                onClick={() => void showGenerated(result)}
              >
                <FileCode2 size={14} />
                生成工艺 · process.py
              </button>
            )}
            <details>
              <summary>任务证据与版本</summary>
              <div className={styles.artifacts}>
                {Object.entries({
                  result: "任务",
                  scene: "观测",
                  mapping: "编号",
                  top: "俯视",
                  oblique: "斜视",
                  ...(result.steps ? { steps: "工步", execution: "展开" } : {}),
                  ...(result.points
                    ? { points: "点表", trajectory: "轨迹" }
                    : {}),
                  ...(result.program
                    ? {
                        program: "源码",
                        goal: "任务书",
                        tree: "控制树",
                        st: "PLC ST",
                        nodes: "节点映射",
                        schedule: "调度",
                        calls: "工步与调用",
                        bindings: "条件",
                      }
                    : {}),
                }).map(([k, label]) => (
                  <a
                    key={k}
                    href={artifactURL(result.jobId, k)}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {label}
                    <ArrowUpRight size={11} />
                  </a>
                ))}
              </div>
            </details>
          </>
        )}
        {job.history.length > 0 && (
          <details>
            <summary>本次工作记录 · {job.history.length}</summary>
            {job.history.map((item) => (
              <div key={item.id} className={styles.event}>
                <button
                  disabled={busy || documentLocked || item.key !== key}
                  onClick={() => void selectResult(item).catch(reportError)}
                >
                  {item.id.slice(0, 8)} · {item.status}
                </button>
                <a
                  href={artifactURL(item.id, "result")}
                  target="_blank"
                  rel="noreferrer"
                >
                  结果
                </a>
              </div>
            ))}
          </details>
        )}
      </div>
      <div className={styles.composer}>
        <div className="row space-between">
          <select
            aria-label="规划模型"
            disabled={busy || documentLocked}
            value={job.provider}
            onChange={(e) =>
              requestOrder(
                order,
                e.currentTarget.value as JobRequest["provider"],
              )
            }
          >
            <option value="local">本地约束规划</option>
            <option value="dashscope">DashScope</option>
            <option value="llm">配置模型 · LLM</option>
          </select>
          <button
            title="导入订单 JSON"
            disabled={documentLocked || busy}
            onClick={() => file.current?.click()}
          >
            <FolderInput size={13} />
            导入订单
          </button>
          <input
            hidden
            ref={file}
            type="file"
            accept=".json"
            onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (f)
                void f
                  .text()
                  .then((t) => requestOrder(t))
                  .catch(reportError);
            }}
          />
        </div>
        {job.provider !== "local" && (
          <small>
            {remaining !== undefined && (
              <b>
                剩余 {remaining}/{budget!.limit} 次 ·{" "}
              </b>
            )}
            {remaining === 0
              ? "已达请求上限，可切回本地规划。"
              : "将发送订单、工步、双视图或工艺点，可能计费。"}
          </small>
        )}
        <textarea
          aria-label="生产需求"
          placeholder="描述要生产的物料、数量与交付位置…"
          disabled={documentLocked}
          value={order}
          rows={3}
          onChange={(e) => requestOrder(e.target.value)}
        />
        <div className="row">
          {busy || documentLocked ? (
            <button
              className="full-width"
              disabled={
                !!simulation &&
                [
                  "succeeded",
                  "cancelled",
                  "attention_required",
                  "failed",
                ].includes(simulation)
              }
              onClick={() => void cancelOrder().catch(reportError)}
            >
              <X size={14} />
              {busy
                ? "取消任务"
                : simulation === "succeeded"
                  ? "已完成 · 请重置"
                  : "停止运行"}
            </button>
          ) : (
            <>
              <button
                disabled={disabled}
                onClick={() => void submitOrder("plan")}
              >
                <Route size={14} />
                仅规划
              </button>
              <button
                className="primary"
                disabled={disabled}
                onClick={() =>
                  void submitOrder(
                    result?.status === "planned" ? "generate" : "plan-and-run",
                    true,
                  )
                }
              >
                <Play size={13} />
                {result?.status === "planned" ? "生成并运行" : "规划并运行"}
              </button>
            </>
          )}
        </div>
      </div>
    </section>
  );
}
