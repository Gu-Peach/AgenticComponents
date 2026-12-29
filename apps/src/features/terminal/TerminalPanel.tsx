import { useEffect, useMemo, useRef, useState } from "react";
import { Download, Trash2, Copy, Terminal } from "lucide-react";
import { useWorkspace } from "@/stores/workspace";
import { executeConsole, reportError } from "@/commands/workspaceCommands";
import { download } from "@/services/BrowserProjectRepository";
import { useJournal, type LogRecord } from "@/services/runtimeJournal";
import { focusActor } from "@/stores/jobs";
import { locateRecord } from "@/features/agent/RunFeedback";
import styles from "./Terminal.module.css";

export function TerminalPanel() {
  const logs = useWorkspace((s) => s.logs);
  const visible = useWorkspace((s) => s.dockOpen && s.dock === "terminal");
  const [command, setCommand] = useState("");
  const [filter, setFilter] = useState("all"),
    [runId, choose] = useState("all"),
    [actor, device] = useState("");
  const [anchor, pause] = useState<number>();
  const [top, scroll] = useState(0);
  const list = useRef<HTMLDivElement>(null);
  const { current, runs, sequence, offline } = useJournal();
  const scenes = runId === "all" ? runs : runs.filter((r) => r.runId === runId);
  const entries = useMemo(() => {
    const events: LogRecord[] = [];
    for (const r of runs) {
      if (runId !== "all" && runId !== r.runId) continue;
      events.push({
        type: "divider",
        seq: 0,
        runId: r.runId,
        sceneId: r.sceneId,
        revision: r.revision,
        tick: 0,
        when: r.started,
        level: "info",
        eventId: "start-" + r.runId,
        message:
          r.name +
          " · " +
          r.runId +
          " · v" +
          r.revision +
          " · " +
          (r.programHash?.slice(0, 12) ?? ""),
      });
      for (const e of r.events) {
        if (
          (filter === "all" || filter === e.level) &&
          (!actor ||
            [e.actor, e.node, e.stepId, ...(e.stepIds ?? []), e.type]
              .join(" ")
              .toLowerCase()
              .includes(actor.toLowerCase()))
        )
          events.push(e);
      }
    }
    return { events, sequence };
  }, [filter, actor, runId, runs, sequence]);
  const rows = entries.events;
  const end =
    anchor === undefined ? rows.length : Math.min(rows.length, anchor);
  const first =
    anchor === undefined
      ? Math.max(0, rows.length - 80)
      : Math.max(0, Math.min(Math.floor(top / 24) - 10, end - 1));
  const until = anchor === undefined ? end : Math.min(end, first + 80);
  const data = runId === "all" ? current : scenes.at(-1);
  useEffect(() => {
    const node = list.current;
    if (visible && node && anchor === undefined)
      node.scrollTop = node.scrollHeight;
  }, [anchor, visible, logs.length, rows.length]);
  const app = logs.filter(
    (l) =>
      (filter === "all" || l.level === filter) && !actor && runId === "all",
  );
  const text = () =>
    [
      ...app.map((l) => l.time + " [" + l.level + "] " + l.message),
      ...rows.map((row) => JSON.stringify(row)),
    ].join("\n");
  const follow = () => {
    pause(undefined);
    scroll(0);
  };
  const hold = () => {
    scroll(list.current?.scrollTop ?? 0);
    pause(end);
  };
  return (
    <div className="terminal-panel">
      <div className={"panel-toolbar " + styles.toolbar}>
        <span>
          <Terminal size={14} />
          终端
        </span>
        <select
          aria-label="选择运行"
          value={runId}
          onChange={(e) => {
            choose(e.target.value);
            follow();
          }}
        >
          <option value="all">全部运行</option>
          {runs.map((r) => (
            <option key={r.runId} value={r.runId}>
              {r.name} · {r.runId.slice(0, 8)}
            </option>
          ))}
        </select>
        <select
          aria-label="日志级别"
          value={filter}
          onChange={(e) => {
            setFilter(e.target.value);
            follow();
          }}
        >
          <option value="all">全部级别</option>
          <option value="info">信息</option>
          <option value="warning">警告</option>
          <option value="error">错误</option>
        </select>
        <input
          aria-label="按设备或阶段筛选"
          placeholder="设备 / 工步 / 阶段"
          value={actor}
          onChange={(e) => {
            device(e.target.value);
            follow();
          }}
        />
        {data && data.total > 0 && (
          <span className={styles.progress}>
            <progress value={data.delivered} max={data.total} />
            已交付 {data.delivered}/{data.total} {data.unit}
          </span>
        )}
        {offline && <span className="warning-text">回传中断 · 本地保留</span>}
        <button
          aria-pressed={anchor === undefined}
          onClick={() => (anchor === undefined ? hold() : follow())}
        >
          {anchor === undefined
            ? "跟随最新"
            : rows.length > end
              ? "有 " + (rows.length - end) + " 条新事件"
              : "恢复跟随"}
        </button>
        <button
          aria-label="复制日志"
          onClick={() =>
            void navigator.clipboard.writeText(text()).catch(reportError)
          }
        >
          <Copy size={13} />
        </button>
        <button
          aria-label="导出日志"
          onClick={() => download("workbench.log", text(), "text/plain")}
        >
          <Download size={13} />
        </button>
        <button
          aria-label="清空日志"
          title="仅清空应用日志，保留运行回执"
          onClick={() => useWorkspace.setState({ logs: [] })}
        >
          <Trash2 size={13} />
        </button>
      </div>
      <div
        ref={list}
        role="log"
        className={styles.list}
        onWheel={(e) => {
          if (e.deltaY < 0 && anchor === undefined) hold();
        }}
        onScroll={(e) => {
          const el = e.currentTarget;
          if (anchor === undefined) {
            if (el.scrollTop + el.clientHeight < el.scrollHeight - 36) hold();
          } else scroll(el.scrollTop);
        }}
      >
        <div style={{ height: first * 24 }} />
        {rows.slice(first, until).map((row) => {
          const same =
            row.sceneId === useWorkspace.getState().sceneMeta?.sceneId &&
            row.revision === useWorkspace.getState().project?.revision;
          return (
            <div
              key={row.eventId}
              data-seq={row.seq}
              data-event={row.eventId}
              data-created={row.when}
              className={styles.entry}
              data-level={row.level}
              data-kind={row.type}
            >
              <time>
                {new Date(row.when).toLocaleTimeString("zh-CN", {
                  hour12: false,
                })}
              </time>
              {row.type !== "divider" ? (
                <>
                  <code>{(row.tick / 60).toFixed(2)}s</code>
                  <small>
                    {row.level === "error"
                      ? "错误"
                      : row.level === "warning"
                        ? "警告"
                        : "信息"}
                  </small>
                  {row.actor ? (
                    <button
                      title={row.actor}
                      disabled={!same}
                      onClick={() => focusActor(row.actor!)}
                    >
                      {row.actor}
                    </button>
                  ) : (
                    <span>{row.type}</span>
                  )}
                  <span title={row.message + " · " + (row.activationId ?? "")}>
                    {row.node &&
                      (row.stepIds?.length
                        ? row.stepIds
                        : [row.stepId ?? row.node]
                      ).map((id) => (
                        <button
                          key={id}
                          disabled={!same}
                          onClick={() =>
                            locateRecord({
                              ...row,
                              stepId: row.stepIds?.includes(id)
                                ? id
                                : row.stepId,
                            })
                          }
                        >
                          {id}
                        </button>
                      ))}
                    {row.material && <code> {row.material} </code>}
                    {row.message}
                    {row.requestId && " · #" + row.requestId}
                  </span>
                </>
              ) : (
                <b>{row.message}</b>
              )}
            </div>
          );
        })}
        <div style={{ height: (end - until) * 24 }} />
        {app
          .filter((l) => !rows.length || l.level === "error")
          .slice(rows.length ? -2 : 0)
          .map((l) => (
            <div className={"log-line " + l.level} key={l.id}>
              <time>{l.time}</time>
              <span>{l.level.toUpperCase()}</span>
              <pre>{l.message}</pre>
            </div>
          ))}
        {!rows.length && !app.length && (
          <p className="muted">暂无日志。输入 help 查看可用命令。</p>
        )}
      </div>
      <form
        className="terminal-input"
        onSubmit={(e) => {
          e.preventDefault();
          executeConsole(command).catch(reportError);
          setCommand("");
        }}
      >
        <span>❯</span>
        <input
          aria-label="应用命令"
          value={command}
          onChange={(e) => setCommand(e.target.value)}
          placeholder="输入 help 查看命令"
          autoComplete="off"
          spellCheck={false}
        />
        <kbd>Enter</kbd>
      </form>
    </div>
  );
}
