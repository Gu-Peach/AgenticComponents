import { isIP } from "node:net";
import { z } from "zod";
import type { ResultBlock } from "@/contracts/assistant";

const credits = z.number().int().nonnegative();
const allowance = z.object({
  key: z.object({ usage: credits, limit: credits.nullable() }),
  account: z.object({
    current_plan: z.string(),
    plan_limit: credits,
    plan_usage: credits,
    // Researcher can return a null PAYGO cap. Only explicit free-plan
    // credits count as available, regardless of the PAYGO cap.
    paygo_limit: z.literal(0).nullable(),
    paygo_usage: z.literal(0),
  }),
});
export function checkFree(raw: unknown) {
  const r = allowance.safeParse(raw);
  if (!r.success) throw Error("无法确认免费方案或已启用按量付费，未检索");
  const { key, account: a } = r.data;
  if (
    !/^(researcher|free)$/i.test(a.current_plan) ||
    a.plan_usage >= a.plan_limit ||
    (key.limit !== null && key.usage >= key.limit)
  )
    throw Error("免费额度不可用，未检索");
  return Math.min(
    a.plan_limit - a.plan_usage,
    key.limit === null ? Infinity : key.limit - key.usage,
  );
}
export function publicLink(input: string) {
  try {
    const url = new URL(input);
    if (
      url.protocol !== "https:" ||
      url.port ||
      url.username ||
      url.password ||
      isIP(url.hostname) ||
      !url.hostname.includes(".") ||
      /(?:^|\.)(?:localhost|local|internal|test|invalid)\.?$/i.test(
        url.hostname,
      )
    )
      return;
    return url.href;
  } catch {
    return;
  }
}
const clean = (s: string) =>
  s
    .replace(/<[^>]*>/g, " ")
    .replace(/\s+/g, " ")
    .slice(0, 340)
    .trim();
export function safeQuery(q: string) {
  const s = q.normalize("NFKC").trim();
  // Keep instance IDs (S01, R1, C4.exit) out of the service. Only recognize
  // specific public product families, never a generic letter+number code.
  const identifiers = s.replace(
    /\b(?:UR(?:3|5|10|12|16|18|20|30)e?|IRB\s?\d{3,4}|S7-(?:1200|1500))\b/gi,
    "",
  );
  if (
    !s ||
    s.length > 180 ||
    /\b[A-Za-z]{1,6}\d+(?:[._]\w+)?\b/.test(identifiers) ||
    /[\r\n/\\@#={}<>]|https?:|[\w-]{24,}|(?:订单|工单|密钥|凭据|密码|口令|手机号|身份证|家庭住址|联系方式|token|password|api[_ -]?key|sk-|tvly-)|\d{7,}/i.test(
      s,
    )
  )
    throw Error("请改用不含内部编号、订单或私有信息的公开关键词");
  return s;
}
let searching = false;
export async function search(
  q: string,
  signal: AbortSignal,
): Promise<ResultBlock> {
  const token = process.env.TAVILY_API_KEY?.trim();
  if (!token) throw Error("尚未配置 Tavily 免费搜索");
  const query = safeQuery(q);
  if (searching) throw Error("另一个免费查询正在进行，请稍后再试");
  const request = async (query?: string) => {
    signal.throwIfAborted();
    const response = await fetch(
      "https://api.tavily.com/" + (query ? "search" : "usage"),
      {
        method: query ? "POST" : "GET",
        redirect: "error",
        cache: "no-store",
        headers: {
          Authorization: "Bearer " + token,
          "content-type": "application/json",
        },
        body: query
          ? JSON.stringify({
              query,
              search_depth: "basic",
              auto_parameters: false,
              max_results: 5,
              include_answer: false,
              include_raw_content: false,
              include_usage: true,
            })
          : undefined,
        signal: AbortSignal.any([signal, AbortSignal.timeout(12000)]),
      },
    );
    if (!response.ok)
      throw Error(response.status === 429 ? "搜索被限流" : "搜索服务不可用");
    const s = await response.text();
    if (s.length > 250000) throw Error("来源数据过大");
    return JSON.parse(s);
  };
  searching = true;
  try {
    const left = checkFree(await request());
    const res = z
      .object({
        results: z.array(
          z.object({
            url: z.string().max(2048),
            title: z.string(),
            content: z.string(),
            published_date: z.string().nullable().optional(),
          }),
        ),
        usage: z.object({ credits: z.number() }).optional(),
      })
      .parse(await request(query));
    const seen = new Set<string>(),
      now = new Date().toISOString();
    const rows = res.results.slice(0, 5).flatMap((x) => {
      const url = publicLink(x.url);
      if (!url || seen.has(url)) return [];
      seen.add(url);
      return [
        {
          id: String(seen.size),
          cells: [clean(x.title), new URL(url).hostname],
          url,
          detail:
            clean(x.content) +
            " · 发布 " +
            (x.published_date || "未注明") +
            " · 检索 " +
            now,
        },
      ];
    });
    return {
      kind: "sources",
      title:
        "公开资料 · " +
        rows.length +
        " 项 · 查询前免费余额 " +
        left +
        " · 本次积分 " +
        (res.usage?.credits ?? "未知"),
      columns: ["来源", "网站"],
      rows,
    };
  } finally {
    searching = false;
  }
}
