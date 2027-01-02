import { body, action, domainResult } from "@/server/jobs";
import {
  actionSchema,
  promptSchema,
  uuid,
  type AssistantAction,
  type Features,
} from "@/contracts/assistant";
import {
  session,
  summary,
  save,
  emit,
  begin,
  live,
  remove,
  history,
  type Session,
} from "./history";
import { runTurn } from "./loop";
import { config, capabilities } from "./model";
import { limits } from "./usage";

const json = (value: unknown) =>
  Response.json(value, { headers: { "Cache-Control": "no-store" } });
function features(): Features {
  let settings = {
    configured: false,
    model: "未配置",
    stream: false,
    tools: false,
    thinking: false,
    thinkingWithTools: false,
    structured: false,
    parallel: false,
  };
  try {
    settings = { configured: true, model: config().model, ...capabilities() };
  } catch {}
  return {
    ...settings,
    specialists: process.env.AC_ASSISTANT_SPECIALISTS === "1",
    enabled: process.env.AC_ASSISTANT_V2 !== "0",
    limits: limits(),
    web: !!process.env.TAVILY_API_KEY?.trim(),
    suiteId: process.env.AC_ASSISTANT_SUITE,
  };
}
export async function act(
  s: Session,
  page: string,
  turnId: string,
  a: AssistantAction,
) {
  const t = s.turn;
  if (
    a.type === "stop" &&
    s.events.some((f) => f.turnId === turnId && f.type === "turn.ended")
  )
    return { ok: true, alreadyFinished: true };
  if (a.type === "stop" || a.type === "respond" || a.type === "cancel") {
    if (!t || t.page !== page || t.p.turnId !== turnId)
      throw Error("当前标签页没有该任务的控制权");
    if (a.type === "stop") {
      t.abort.abort();
      return { ok: true };
    }
    if (a.type === "cancel") {
      if (t.jobId !== a.jobId) throw Error("作业已结束或已换版");
      t.abort.abort();
      await action(a.jobId, { action: "cancel" });
      return { ok: true };
    }
    const resolve = t.pending.get(a.callId);
    if (!resolve) throw Error("该工具请求已过期");
    resolve(a.value, a.error);
    return { ok: true };
  }
  const grant = s.approval;
  if (
    !grant ||
    grant.id !== a.id ||
    grant.page !== page ||
    grant.turnId !== turnId
  )
    throw Error("当前页面没有该运行许可");
  const work = s.work;
  if (a.type === "runtime") {
    const r = a.report;
    if (
      grant.state !== "claimed" ||
      grant.programHash !== r.programHash ||
      grant.jobId !== r.jobId ||
      (grant.runId && grant.runId !== r.runId)
    )
      throw Error("回执的版本或运行编号不一致");
    const last = s.events.findLast((f) => f.report?.runId === r.runId)?.report;
    if (
      last &&
      (last.tick > r.tick ||
        ["succeeded", "cancelled", "failed"].includes(last.status))
    )
      return { ok: true };
    if (r.verified && (r.delivered !== r.total || r.status !== "succeeded"))
      throw Error("交付数量与验收结果不一致");
    grant.runId = r.runId;
    emit(s, turnId, work?.key ?? "", { type: "runtime.updated", report: r });
    return { ok: true };
  }
  if (!work || grant.state !== "pending" || grant.expires < Date.now())
    throw Error("许可已使用或过期，请重新申请");
  if (a.type === "confirm") {
    if (
      a.key !== work.key ||
      a.jobId !== work.jobId ||
      a.jobId !== grant.jobId ||
      a.programHash !== grant.programHash ||
      a.snapshotHash !== grant.snapshotHash
    )
      throw Error("计划或程序已变更，请重新核对");
    const r = await domainResult(a.jobId);
    if (
      r.status !== "ready" ||
      r.compiled?.hash !== grant.programHash ||
      r.program?.hash !== grant.programHash ||
      r.compiled.goalHash !== grant.goalHash ||
      r.snapshotHash !== grant.snapshotHash ||
      r.revision !== grant.revision
    )
      throw Error("程序、点表或任务书已失效");
    if (
      s.approval !== grant ||
      s.work !== work ||
      grant.state !== "pending" ||
      Date.now() > grant.expires
    )
      throw Error("此运行操作已处理");
    grant.state = "claimed";
  } else grant.state = "cancelled";
  emit(s, turnId, work.key, {
    type: "approval.changed",
    approval: { ...grant },
  });
  return { ok: true, seq: s.events.length };
}
export async function handle(req: Request, parts: string[]) {
  const [route, id, sub] = parts,
    url = new URL(req.url);
  if (route === "capabilities" && req.method === "GET") return json(features());
  if (process.env.AC_ASSISTANT_V2 === "0") throw Error("新助手暂未启用");
  const owner = uuid.parse(req.headers.get("x-ac-user")),
    page = uuid.parse(req.headers.get("x-ac-page"));
  if (route === "threads") {
    if (!id && req.method === "GET") return json(history(owner));
    const s = session(owner, id);
    if (sub === "events" && req.method === "GET")
      return live(
        s,
        page,
        Number(
          req.headers.get("last-event-id") ||
            url.searchParams.get("after") ||
            0,
        ),
        req.signal,
      );
    if (req.method === "GET") return json({ ...summary(s), events: s.events });
    if (req.method === "DELETE") {
      remove(s);
      return json({ ok: true });
    }
  }
  if (route === "turns" && req.method === "POST") {
    const data = await body(req);
    if (!id) {
      const p = promptSchema.parse(data);
      if (p.specialists && process.env.AC_ASSISTANT_SPECIALISTS !== "1")
        throw Error("专业协作实验未启用");
      const s = session(owner, p.threadId, true);
      const prior = s.events.find(
        (f) =>
          f.turnId === p.turnId &&
          (f.type === "user" || f.type === "runtime.failure"),
      );
      if (prior) {
        if (prior.text !== p.text || prior.key !== p.scene.key)
          throw Error("重复请求内容不一致");
        return live(s, page, prior.seq - 1, req.signal);
      }
      if (p.failureRun) {
        const last = s.events.findLast((f) => f.report)?.report;
        if (
          !last ||
          last.status !== "failed" ||
          last.runId !== p.failureRun ||
          last.jobId !== s.work?.jobId ||
          s.approval?.runId !== last.runId ||
          s.approval.page !== page ||
          s.work?.key !== p.scene.key ||
          s.events.some(
            (f) => f.type === "runtime.failure" && f.text?.includes(last.runId),
          )
        )
          throw Error("该运行不具备自动诊断条件");
        p.text = "运行故障回执 " + last.runId;
        p.scope = "auto";
        p.web = false;
        p.webRequired = false;
        p.specialists = false;
      }
      const cursor = s.events.length,
        t = begin(s, page, p),
        stream = live(s, page, cursor, req.signal);
      // A validation-only transport setting, kept out of model messages. It
      // changes the generated DSL, not the scheduler result or observation.
      if (
        !p.failureRun &&
        process.env.AC_VALIDATION_BUILD === "1" &&
        process.env.AC_ASSISTANT_SUITE &&
        req.headers.get("x-ac-trial-bound") === "1"
      )
        t.trialLimitMs = 1;
      // Explicitly revocable simulation-only overlay; a hard order deadline
      // must never be interpreted as a revocable trial setting.
      const trial =
        /试运行.{0,24}首个动作临时时限(?:为|设为)?\s*(\d+)\s*毫秒/.exec(p.text);
      if (
        trial &&
        !p.failureRun &&
        p.text.includes("允许撤回临时时限") &&
        Number(trial[1]) > 0 &&
        Number(trial[1]) <= 86400000
      )
        t.trialLimitMs = Number(trial[1]);
      void runTurn(t).catch(() => {
        t.abort.abort();
        save(s);
      });
      return stream;
    }
    const s = session(owner, uuid.parse(url.searchParams.get("threadId")));
    const a = actionSchema.parse(sub === "stop" ? { type: "stop" } : data);
    return json(await act(s, page, uuid.parse(id), a));
  }
  throw Error("未知的助手操作");
}
