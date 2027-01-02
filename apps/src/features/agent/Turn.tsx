import { Check, Bot, LoaderCircle, AlertCircle, Play } from "lucide-react";
import type { Frame } from "@/contracts/assistant";
import { useWorkspace } from "@/stores/workspace";
import { useConversation, decide, send } from "@/stores/conversations";
import {
  projectKey,
  useActiveResult,
  focusActor,
  showGenerated,
} from "@/stores/jobs";
import { reportError } from "@/commands/workspaceCommands";
import { Answer } from "./Answer";
import { ResultTable } from "./ResultTable";
import css from "./Conversation.module.css";

const names: Record<string, string> = {
  scene_inspect: "读取现场",
  device_describe: "查看设备",
  runtime_diagnose: "诊断运行",
  runtime_status: "查询回执",
  plan_create: "规划工步与点位",
  program_build: "生成并编译",
  plan_inspect: "读取工步",
  program_inspect: "读取程序",
  request_confirmation: "申请运行",
  web_search: "检索公开资料",
  clarify: "补充订单",
  order_amend: "核对订单变更",
  program_revise: "修订程序并复核",
};
names.delegate_plan = "委派任务规划";
names.delegate_program = "委派工艺生成";
function Calls({ events }: { events: Frame[] }) {
  const calls = events.filter(
    (x) =>
      x.type === "tool.started" ||
      (x.type === "tool.failed" &&
        !events.some(
          (y) => y.type === "tool.started" && y.callId === x.callId,
        )),
  );
  if (!calls.length) return null;
  const details = calls.map((c) => ({
    call: c,
    end: events.find(
      (x) =>
        x.callId === c.callId &&
        (x.type === "tool.completed" || x.type === "tool.failed"),
    ),
  }));
  const running = details.filter((x) => !x.end);
  const logs = events.filter((x) => x.jobEvent);
  return (
    <details className={css.calls}>
      <summary>
        {running.length ? (
          <>
            <LoaderCircle size={13} />
            {names[running[0].call.tool!] || "使用工具"} · {running.length}{" "}
            项进行中
          </>
        ) : (
          <>工具与依据 · {calls.length} 项</>
        )}
      </summary>
      {details.map(({ call: c, end }) => (
        <div key={c.callId} className={css.call}>
          <div>
            <b>
              {c.parentCallId ? "↳ " : ""}
              {names[c.tool!] || "工具"}
            </b>
            <small>
              {end
                ? end.type === "tool.failed"
                  ? "未完成"
                  : "完成 · " + end.ms + " ms"
                : "执行中"}
            </small>
          </div>
          <code>
            {c.tool?.replace("_", ".")}{" "}
            {c.args && Object.values(c.args).join(" · ").slice(0, 250)}
          </code>
          {c.origin === "job-review" && <span>作业复核 · {c.text}</span>}
          {c.origin === "search-review" && <span>检索复核 · {c.text}</span>}
          {end?.text && <span>{end.text}</span>}
        </div>
      ))}
      {logs.length > 0 && (
        <details>
          <summary>作业记录 · {logs.length} 项</summary>
          {logs.map((e) => (
            <div key={e.seq}>{e.jobEvent?.message}</div>
          ))}
        </details>
      )}
    </details>
  );
}

function SearchStatus({ rows }: { rows: Frame[] }) {
  const mode = rows[0].webMode;
  if (!mode || rows[0].type !== "user") return null;
  const result = rows.find((f) => f.block?.kind === "sources")?.block;
  const last = rows.findLast((f) => f.tool === "web_search");
  const ended = rows.some((f) => f.type === "turn.ended");
  const title = {
    off: "本轮未授权联网",
    auto: "本轮允许按需检索",
    required: "本轮要求先检索",
  }[mode];
  let status = mode === "off" ? "联网关闭" : ended ? "未检索" : "允许联网";
  if (result)
    status = result.rows.length
      ? "已检索 · " + result.rows.length + " 条"
      : "未找到来源";
  else if (last?.type === "tool.failed") status = "检索失败";
  else if (last) status = ended ? "检索中止" : "检索中…";
  return (
    <small data-search={mode} title={title}>
      {status}
    </small>
  );
}

export function Turn({ rows, latest }: { rows: Frame[]; latest: boolean }) {
  const { active, claiming, temp } = useConversation();
  const user = rows[0],
    busy = active === user.turnId;
  const key = useWorkspace(() => projectKey()),
    locked = useWorkspace((s) => s.documentLocked),
    result = useActiveResult();
  const current = user.key === key,
    approval = rows.findLast((x) => x.approval),
    a = approval?.approval;
  const job = rows.findLast((x) => x.job)?.job;
  const report = rows.findLast((x) => x.report)?.report;
  const response = rows
    .filter((x) => x.type === "message.delta")
    .map((x) => x.text)
    .join("");
  const ask = rows.find((x) => x.type === "clarification.required");
  const problem = rows.findLast(
    (f) => f.type === "problem" || f.type === "tool.failed",
  )?.text;
  const end = rows.find((x) => x.type === "turn.ended");
  const usage = rows.filter((x) => x.usage);
  const error = job?.error;
  const canContinue =
    latest &&
    current &&
    !locked &&
    !active &&
    result?.jobId === job?.jobId &&
    !!job;
  const lastJob = rows.findLast((x) => x.jobEvent);
  return (
    <article className={css.turn} data-turn={user.turnId}>
      {user.type === "runtime.failure" ? (
        <div className={css.fault}>仿真故障 · 自动核对运行回执</div>
      ) : (
        <div className={css.user}>{user.text}</div>
      )}
      <div className={css.speaker}>
        <Bot size={15} /> 工作台助手
        {!current && <small>其他场景修订</small>}
        <SearchStatus rows={rows} />
        {!!usage.length && (
          <small
            title={usage
              .map(
                (f) =>
                  f.usage!.model +
                  " · " +
                  f.usage?.outcome +
                  " · " +
                  (f.usage?.tokens ?? "—") +
                  " tokens",
              )
              .join("\n")}
          >
            模型 {usage.length} 次
          </small>
        )}
      </div>
      {temp[user.turnId] && (
        <details className={css.thinking} open>
          <summary>模型思考过程 · 临时</summary>
          <div>{temp[user.turnId]}</div>
        </details>
      )}
      {response && <Answer text={response} />}
      <Calls events={rows} />
      {rows.find((x) => x.intent)?.intent && (
        <small>需求识别 · {rows.find((x) => x.intent)?.intent?.summary}</small>
      )}
      {rows
        .filter((x) => x.decision)
        .map((f) => (
          <div key={f.seq} className={css.ask}>
            <b>
              {
                {
                  reuse: "复用原计划",
                  replan: "重新规划",
                  repair: "修订执行时限",
                  assignment: "设备选择",
                }[f.decision!.kind]
              }
            </b>
            　{f.decision!.reason}
          </div>
        ))}
      {busy && (
        <div className={css.busy}>
          <LoaderCircle size={13} />
          {lastJob && !job ? lastJob.jobEvent?.message : "正在处理…"}
        </div>
      )}
      {problem && (
        <div className={css.fault} role="alert">
          <AlertCircle size={14} />
          {problem}
        </div>
      )}
      {ask && <div className={css.ask}>{ask.text}</div>}
      {error && !ask && (
        <div className={css.fault} role="alert">
          <b>{error.code}</b> {error.message}
          {error.device && current && (
            <button onClick={() => focusActor(error.device!)}>定位设备</button>
          )}
        </div>
      )}
      {rows
        .filter((f) => f.block)
        .map((f) => (
          <ResultTable key={f.seq} block={f.block!} current={current} />
        ))}
      {canContinue && !a && job?.status === "planned" && (
        <div className={css.actions}>
          <button
            onClick={() =>
              void send("build", "根据刚才的计划仅生成代码，先不运行。")
            }
          >
            仅生成代码
          </button>
          <button
            onClick={() =>
              void send("run", "复用刚才的计划生成程序并申请运行。")
            }
          >
            生成并运行
          </button>
        </div>
      )}
      {canContinue && job?.status === "ready" && result?.program && (
        <div className={css.actions}>
          <button
            onClick={() => void showGenerated(result)?.catch(reportError)}
          >
            查看生成版
          </button>
          {!a && (
            <button
              onClick={() => void send("run", "请运行刚才编译好的程序。")}
            >
              申请运行
            </button>
          )}
        </div>
      )}
      {a && approval && a.state === "pending" && (
        <div className={css.approval}>
          <b>确认启动仿真</b>
          <small>
            {a.sceneId} · 修订 {a.revision} · {a.programHash.slice(0, 10)}
          </small>
          <p>{a.order}</p>
          {a.replaces && (
            <p>
              已停稳，尚未交付。确认后将从初态重启修订版。
              <br />
              {a.replaces.node} · {a.replaces.before} → {a.replaces.after}
            </p>
          )}
          {current && result?.jobId === a.jobId ? (
            <div className={css.actions}>
              <button
                disabled={!!claiming || !!active}
                onClick={() => void decide(approval, false)}
              >
                取消
              </button>
              <button
                className="primary"
                disabled={(locked && !a.replaces) || !!active || !!claiming}
                onClick={() => void decide(approval, true)}
              >
                <Play size={12} />
                确认运行
              </button>
            </div>
          ) : (
            <small>版本已失效，请核对当前计划。</small>
          )}
        </div>
      )}
      {a && a.state === "cancelled" && <small>已取消运行申请</small>}
      {a && a.state === "expired" && <small>申请已过期</small>}
      {report && (
        <p className={report.verified ? css.ok : css.report}>
          {report.verified && <Check size={13} />}{" "}
          {report.verified
            ? "验收通过，已核对物理回执"
            : report.fault || "运行记录 · " + report.status}{" "}
          · {report.runId.slice(0, 8)}
        </p>
      )}
      {end?.text && end.text !== problem && <small>{end.text}</small>}
    </article>
  );
}
