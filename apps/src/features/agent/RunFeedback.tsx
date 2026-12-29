import { useJournal, type LogRecord } from "@/services/runtimeJournal";
import { useWorkspace } from "@/stores/workspace";
import { useDisplay } from "@/stores/display";
import { focusActor, showGenerated, useJobs } from "@/stores/jobs";
import { showProcess } from "@/services/programSources";
import { AlertTriangle, CheckCircle2 } from "lucide-react";
import styles from "./AgentPanel.module.css";

export function locateRecord(row: LogRecord, source = false) {
  const { project, sceneMeta } = useWorkspace.getState();
  const job = useJobs.getState().result;
  if (sceneMeta?.sceneId !== row.sceneId || project?.revision !== row.revision)
    return;
  const generated =
    job && job.program && job.program.hash === row.programHash
      ? job
      : undefined;
  const scene = project?.scenePackages?.find(
    (s) => s.bundle.source_hashes["process.py"] === row.programHash,
  );
  if (!generated && !scene) {
    useWorkspace
      .getState()
      .log("所选事件属于历史版本，请在工作记录中选择对应程序", "warning");
    return;
  }
  const root = generated?.program?.body ?? scene?.bundle.process.body;
  const stack: unknown[] = [root];
  let line: number | undefined;
  while (stack.length) {
    const el = stack.pop();
    if (!el || typeof el !== "object") continue;
    const node = el as { id?: string; source?: { line?: number } };
    if (node.id && node.id === row.node) {
      line = node.source?.line;
      break;
    }
    stack.push(...Object.values(el));
  }
  useJobs.setState({ stepId: row.stepId });
  useDisplay.setState({
    view: "process",
    script: null,
    version: generated ? "generated" : "existing",
    focusNode: row.node,
  });
  if (source) {
    if (generated) void showGenerated(generated, line);
    else if (scene) void showProcess(scene, line);
  }
}
export function RunFeedback() {
  const { current: r, offline } = useJournal();
  const meta = useWorkspace((s) => s.sceneMeta);
  const rev = useWorkspace((s) => s.project?.revision);
  if (!r || r.sceneId !== meta?.sceneId || rev !== r.revision) return null;
  const fault = r.fault;
  const issued = fault?.requestId
    ? r.events.find(
        (e) => e.type === "submit" && e.requestId === fault.requestId,
      )
    : undefined;
  const waiting = issued && fault ? fault.tick - issued.tick : undefined;
  const reason = fault?.message ?? "";
  const diagnosis = reason.includes("waiting_acceptance")
    ? "未等到该请求的接单确认。请检查设备是否就绪，核对请求号和应答信号。"
    : /deadline|timeout|超时/i.test(reason)
      ? "动作超过时限。请核对指令目标、实测到位信号及发起时间。"
      : /interlock|持续条件|互锁/i.test(reason)
        ? "动作期间互锁失效。请检查支承、工装持件和设备撤离状态。"
        : /clearance|collision|净空|干涉/i.test(reason)
          ? "运动空间不足。请检查带载尺寸和沿途净空，调整装配后重新规划。"
          : "请核对当前工件、目标位置和设备反馈。";
  return (
    <div className={styles.feedback} data-run={r.runId}>
      <small>
        {r.jobId && (
          <a
            href={"/api/jobs/" + r.jobId + "/artifacts/runtime"}
            target="_blank"
            rel="noreferrer"
            title="当前会话的运行记录"
          >
            回执
          </a>
        )}{" "}
        运行 {r.runId.slice(0, 8)} · tick {r.tick} · {r.status}
      </small>
      {r.total > 0 && (
        <div>
          <progress max={r.total} value={r.delivered} /> 已交付 {r.delivered}/
          {r.total} {r.unit}
        </div>
      )}
      {offline && (
        <div className="warning-text">事件回传暂时中断，记录保存在本机。</div>
      )}
      {r.verified && (
        <b className={styles.ok}>
          <CheckCircle2 size={14} />
          任务通过 · 交付已核对
        </b>
      )}
      {fault && (
        <div className={styles.problem} role="alert">
          <b>
            <AlertTriangle size={14} />{" "}
            {[fault.actor, fault.material, fault.node]
              .filter(Boolean)
              .join(" · ") || "仿真故障"}
          </b>
          <p>{diagnosis}</p>
          <p>{fault.message}</p>
          <p>
            {r.status === "attention_required"
              ? "停稳或持件处置未确认，请核查现场和请求回执，禁止自动重启。"
              : r.status === "stopping"
                ? "已停止接单，正在确认驱动停稳。"
                : "已中止后续工步。重置后可重新验收。"}
          </p>
          <small>
            {fault.requestId && "请求 " + fault.requestId + " · "}tick{" "}
            {fault.tick}
            {waiting !== undefined &&
              waiting >= 0 &&
              " · 已等待 " + (waiting / 60).toFixed(2) + " s"}
          </small>
          <div className={"row " + styles.faultLinks}>
            {fault.actor && (
              <button onClick={() => focusActor(fault.actor!)}>定位设备</button>
            )}
            {fault.node && (
              <>
                <button onClick={() => locateRecord(fault)}>定位工步</button>
                <button onClick={() => locateRecord(fault, true)}>
                  打开源码
                </button>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
export function JournalErrorCount() {
  const { current: r } = useJournal();
  const active = useWorkspace(
    (s) =>
      r?.sceneId === s.sceneMeta?.sceneId &&
      s.project?.revision === r?.revision,
  );
  const count = r?.events.filter((e) => e.level === "error").length ?? 0;
  const application = useWorkspace(
    (s) => s.logs.filter((l) => l.level === "error").length,
  );
  return <>{application + (active ? count : 0)} 条错误</>;
}
export function JournalStatus() {
  const { current: r, offline } = useJournal();
  const { busy, events } = useJobs();
  const active = useWorkspace(
    (s) =>
      s.sceneMeta?.sceneId === r?.sceneId &&
      s.project?.revision === r?.revision,
  );
  if (busy) return <span>{events.at(-1)?.message ?? "正在提交订单"}</span>;
  if (!active || !r) return null;
  return (
    <span>
      {offline ? "回传中断 · " : ""}
      {r.status} · tick {r.tick} · 已交付 {r.delivered}/{r.total || "—"}
    </span>
  );
}

export function FaultToast() {
  const { current: r } = useJournal();
  const right = useDisplay((s) => s.right),
    full = useDisplay((s) => s.full);
  const { sceneMeta, project, documentLocked } = useWorkspace();
  if (
    !r?.fault ||
    !documentLocked ||
    full ||
    right === "agent" ||
    r.sceneId !== sceneMeta?.sceneId ||
    r.revision !== project?.revision
  )
    return null;
  return (
    <div className="toast" role="alert">
      <AlertTriangle size={17} />
      <p>
        {[r.fault.actor, r.fault.material, r.fault.node, r.fault.message]
          .filter(Boolean)
          .join(" · ")}
      </p>
      <button onClick={() => useDisplay.setState({ right: "agent" })}>
        查看详情
      </button>
    </div>
  );
}
