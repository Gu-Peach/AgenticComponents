import { randomUUID } from "node:crypto";
import { z } from "zod";
import type { Turn } from "./history";
import { amendment, quantityEvidence } from "./orders";
import { completion, type CompletionOptions, type Message } from "./model";

const interpretation = z.object({
  intent: z.enum(["order", "amend", "continue", "clarify", "read"]),
  target: z.enum(["deliver", "plan", "build", "none"]),
  decision: z.enum(["reuse", "replan", "none"]).optional().nullable(),
  summary: z.string().min(1).max(360),
  question: z.string().max(360).optional().nullable(),
});
export type Interpretation = z.infer<typeof interpretation>;

/** Only for unrestricted messages attached to a site. No case identifier,
 * expected answer, sample order, execution flag or tools are included here. */
export async function understand(
  t: Turn,
  options: Pick<CompletionOptions, "billing" | "onUsage">,
) {
  const { session: s, p } = t;
  const w = s.work?.key === p.scene.key ? s.work : undefined;
  const evidence = quantityEvidence(p.text);
  const initial: Message[] = [
    {
      role: "system",
      content: [
        '识别用户真实意图，只返回一个 JSON 对象 {"intent":"...","target":"...","decision":"...","summary":"简要说明需求与决策依据","question":"缺项时的一个具体问题，其他情况为空字符串"}。',
        "decision 是你做出的改单选择。仅改备注等不影响工步的变更取 reuse，改变数量或新增执行时限等硬要求取 replan，其他意图取 none。改单一定使用 intent=amend。初次订单用 order。",
        "intent 只允许 order 新生产委托或补齐草稿、amend 修改已有订单、continue 延续已有结果、clarify 需要向用户补充信息、read 问答或查询。",
        "target 只允许 deliver 生产交付（准备程序后等待用户确认，不启动仿真）、plan 只看方案、build 只生成代码、none 问答或澄清。",
        "明确提出产量、生产动作和交付目的属于委托。即使没有说运行，完整生产订单默认 deliver，用户明确要求仅看方案或代码则遵循该限制。问候、解释、咨询属于 read。",
        "按整盘生产、装卸或拆分时，盘数就是本次总量。例如一盘是完整的数量，每盘几件和各层物料由现场清单核对。用户说送到对应支线、沿用原槽等，允许查询现场确定映射，不必追问设备编号或盘内零件数。",
        "总量未定或遗漏时返回 clarify，在 question 中直接追问数量，不允许猜测。成盘出入的任务问几盘，板材问张数，装配问成品套数，无法确定单位则问总量及单位。每盘件数、工位数不能替代生产总量。补量结合待补草稿，继承原业务条件。仅改备注也属于 amend，不触发新生产。",
        "summary 用简短的一句话概括，至多 80 字。不要展开分析或复述整张订单，缺少数量时只问这一个问题。",
        "确定委托时，一件、这件或1件就是明确的单件数量。用户可只描述产出，不必指定设备和工步。若有待补草稿，本轮已给出数量就是补齐后的 order。修订旧单的数量或时限并要求交付时用 amend 与 deliver。",
        "上下文数据 " +
          JSON.stringify({
            quantityPhrases: evidence,
            order: w?.order?.slice(0, 1100),
            draft: w?.draft?.slice(0, 1100),
            priorTarget: w?.target,
            hasPlan: !!w?.planId,
            compiled: !!w?.jobId,
          }),
      ].join("\n"),
    },
    { role: "user", content: p.text },
  ];
  // A validation hint must not become a new user turn. Re-evaluate the same
  // message in the same work context, including when the provider truncated it.
  let review = "";
  for (let i = 0; i < 3; i++) {
    const messages: Message[] = review
      ? [
          {
            role: "system",
            content:
              initial[0].content +
              "\n上一份分类未通过校验。" +
              review +
              " 请重新分类下方原始用户消息，返回完整 JSON。",
          },
          initial[1],
        ]
      : initial;
    let r;
    try {
      r = await completion({
        ...options,
        messages,
        signal: t.abort.signal,
        structured: true,
        maxTokens: 800,
      });
    } catch (err) {
      // Parsing has no side effects. Never execute a partial decision.
      if (
        i >= 2 ||
        t.abort.signal.aborted ||
        !(err instanceof Error) ||
        !/· (INCOMPLETE|EMPTY|STREAM|ECONNRESET|PROVIDER)$|HTTP (500|502|503|504)$/.test(
          err.message,
        )
      )
        throw err;
      review = "上次没有收到完整对象。简短作答，摘要限一句。";
      continue;
    }
    const start = r.content.indexOf("{"),
      end = r.content.lastIndexOf("}");
    try {
      const decoded: unknown = JSON.parse(r.content.slice(start, end + 1));
      // Only an amendment can choose reuse or replan. Some providers echo
      // the delivery target in this unrelated field on a new order.
      const v = interpretation.parse(
        decoded &&
          typeof decoded === "object" &&
          "intent" in decoded &&
          decoded.intent !== "amend"
          ? { ...decoded, decision: "none" }
          : decoded,
      );
      if (
        v.intent === "clarify" &&
        (!v.question || !/[?？请]/.test(v.question))
      )
        throw Error();
      if (["order", "continue"].includes(v.intent) && v.target === "none")
        throw Error();
      if (v.intent === "amend" && !w?.planId) throw Error();
      if (
        !w?.planId &&
        !w?.draft &&
        v.intent === "clarify" &&
        /新建|新订单|新工单|新任务|原有订单|已有订单|已有工单|修改.{0,4}(订单|任务)|改单/.test(
          v.question ?? "",
        )
      )
        throw Error(
          "当前会话没有旧计划或草稿。独立生产目标按新委托识别，不追问是否改旧单。",
        );
      if (
        v.intent === "clarify" &&
        evidence.some((x) => x.endsWith("盘")) &&
        !/未定|待定|未确认|待确认|尚未/.test(p.text) &&
        /几件|多少件|多少盘|几盘|件数|盘数|每层|物料数量/.test(v.question ?? "")
      )
        throw Error(
          "订单已给出盘数。整盘委托由现场查询核对盘内物料，不能重复询问总量或每层件数。",
        );
      if (
        v.intent === "clarify" &&
        /每盘|整盘|空盘|码垛|托盘/.test(p.text) &&
        /几件|多少件|几箱|多少箱/.test(v.question ?? "") &&
        !/盘|单位/.test(v.question ?? "")
      )
        throw Error("成盘作业需核对盘数与件数，请问清批量的计量单位。");
      if (
        w?.planId &&
        /(?:备注|总量|数量|批次名).{0,5}改|新增.{0,5}约束/.test(p.text) &&
        !["amend", "clarify"].includes(v.intent)
      )
        throw Error(
          "已有计划，用户在更改条件。请明确是否可复用，缺少必要信息则先追问。",
        );
      if (v.intent === "continue" && !w?.planId)
        throw Error("现场没有可沿用的计划，请结合草稿判断是否为新订单。");
      if (
        (v.intent === "order" || v.intent === "amend") &&
        v.target === "plan" &&
        /按.{0,10}(?:变更|新条件|新要求).{0,8}交付/.test(p.text)
      )
        throw Error("请核对本轮要求交付还是只看方案，最近一次用户要求优先。");
      if (v.intent === "amend" && w) {
        if (!v.decision || v.decision === "none")
          throw Error("变更现有工单必须决定复用或重排。");
        amendment(w, p.text, v.decision);
        if (v.decision === "replan" && v.target === "none")
          throw Error("变更工艺后应明确交付范围。");
      }
      if (
        v.intent === "order" &&
        !w?.draft &&
        (/总量待确认|数量待定|尚未确定数量/.test(p.text) ||
          (!evidence.length && !p.text.startsWith("{")))
      )
        throw Error("委托缺少生产总量，请就数量提问。");
      if (
        v.intent === "clarify" &&
        evidence.length &&
        /多少|数量|总量|几件|几盘/.test(v.question ?? "") &&
        !/未定|待定|未确认|待确认|每盘.*共|尚未/.test(p.text)
      )
        throw Error(
          "请复核原文明示的数量 " +
            evidence.join("、") +
            "，不要重复询问已经指定的数量。",
        );
      return v;
    } catch (err) {
      review =
        err instanceof Error &&
        !(err instanceof z.ZodError) &&
        /[\u4e00-\u9fff]/.test(err.message)
          ? err.message
          : "请复核数量和既有计划，追问须写明问题。";
    }
  }
  throw Error("未能可靠识别本轮意图，请明确是查询、生产、修改还是只看方案");
}

export function recordInterpretation(t: Turn, v: Interpretation) {
  t.interpretation = v;
  if (v.intent !== "read" && v.intent !== "clarify" && v.target !== "none")
    t.target = v.target;
  t.emit({ type: "intent", intent: v });
  if (v.intent !== "clarify") return false;
  const callId = randomUUID();
  t.emit({
    type: "tool.started",
    callId,
    tool: "clarify",
    args: { question: v.question! },
  });
  const old =
    t.session.work?.key === t.p.scene.key ? t.session.work : undefined;
  t.session.work = {
    key: t.p.scene.key,
    order: old?.order ?? "",
    draft: [old?.draft, t.p.text].filter(Boolean).join(" "),
    scope: t.p.scope,
  };
  t.emit({ type: "clarification.required", text: v.question! });
  t.emit({ type: "tool.completed", tool: "clarify", callId, ms: 0 });
  return true;
}
