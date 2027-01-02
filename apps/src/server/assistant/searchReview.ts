import type { Prompt } from "@/contracts/assistant";
import { safeQuery } from "./search";
import { quantityEvidence } from "./orders";

// Decisions are made only from the current user message. Never turn a model
// answer, conversation history, a job receipt or a scene snapshot into a query.
const explicit =
  /(?:联网|上网|全网|网上|网页|网络)(?:帮我|进行|去|再|先)?(?:查|搜|检索)|(?:请|帮我|麻烦|^)(?:用|使用)?(?:联网|搜索|检索|搜一下|搜一搜)|\b(?:search the web|look up online)\b/i;
const decline =
  /(?:别|不|不要|不必|无需|不用|禁止|不允许|不想|不准|关闭|禁用|取消)(?:再|用|进行|使用|去|从|在|开启|通过)?(?:联网|上网|网上|网络|搜索|检索|网搜|搜|查网)|仅用本地|只看本地|离线回答|do not search|don't search/i;
const aboutSearch =
  /联网(?:搜索|检索|功能|开关|按钮)?(?:怎么|如何|为什么|为何|无法|没有|没|失败|在哪|是否)|(?:怎么|如何|为什么|为何|能否|可以)(?:开启|关闭|触发|使用)?联网(?:搜索|检索|功能)?(?:吗|呢|了)?[?？。]*$/;
const privateContext =
  /现场(?!总线)|(?:当前|这个|本|该)(?:场景|设备|项目|工厂)|本地|内部|同事|客户|私有|公司内|我们公司|工位编号|设备编号|图纸|日志|刚才的|工作台|我家|我朋友|我的|我们厂|我叫|我是谁|同学|联系人|住址|手机号|电话|邮箱|微信|密码|身份证/;
const production =
  /交付|执行时限|新增约束|总量|工艺方案|逐件|整盘|每盘|入库|出库|送出|供料工位|仿真进度|运行状态|输送到|转移至|放回|完成装配|(?:规划|生成|执行|运行).{0,8}(?:工艺|程序|仿真|代码|DSL)/i;
const noLookup =
  /^(?:你好|您好|嗨|早上好|谢谢|谢谢你|好的|再见|你是谁|你能做什么|你会什么|你认识我吗|(?:请)?介绍(?:一下|下)?你自己|hi|hello|thanks)[！!。？?~\s]*$/i;
const timeSensitive =
  /最新|最近|近期|现任|目前|截至|今天|今日|本周|今年|实时|刚发布|新闻|天气|行情|\b(?:latest|today|current)\b/i;
const publicSubject =
  /认识|了解|听说过|知道|介绍一下|介绍下|是谁|谁是|是什么|什么是|什么意思|研究方向|公开资料|创始人|官网|机构|大学|公司|型号|技术参数|规格书|数据手册|术语|机器人参数|\b(?:who is|what is|datasheet)\b/i;
const uncertain =
  /不认识|不太?(?:了解|清楚|熟悉)|不知道|不确定|没(?:有|能|查到|找到|听说).{0,20}(?:信息|资料|记录|数据|结果|听说)|(?:无法|不能|难以).{0,8}(?:确认|核实|确定|查询|检索|获取|回答|访问)|缺乏.{0,6}(?:资料|信息)|知识截止|i (?:don't know|am not sure)/i;

export function explicitlyRequestsWeb(text: string) {
  return explicit.test(text) && !decline.test(text) && !aboutSearch.test(text);
}

export type Lookup = {
  keyword: string;
  priority: boolean;
  required: boolean;
};

function compact(s: string) {
  return s
    .replace(/(?<=\p{Script=Han})\s+(?=\p{Script=Han})/gu, "")
    .replace(/\s+/g, " ")
    .trim();
}

export function publicLookup(p: Prompt): Lookup | undefined {
  if (
    !p.web ||
    p.failureRun ||
    !["auto", "read"].includes(p.scope) ||
    p.text.length > 180
  )
    return;
  const text = compact(p.text.normalize("NFKC"));
  if (
    decline.test(text) ||
    aboutSearch.test(text) ||
    privateContext.test(text) ||
    noLookup.test(text) ||
    production.test(text) ||
    quantityEvidence(text).length
  )
    return;
  // Check the original text *before* extracting a topic. A private prompt
  // must not become admissible by removing the offending part of it.
  try {
    safeQuery(p.text);
  } catch {
    return;
  }
  const required = !!p.webRequired || explicitlyRequestsWeb(text);
  const quoted = text.match(/[“"「《]([^”"」》]{2,100})[”"」》]/u)?.[1];
  const subject = text
    .replace(
      /^(?:你好[,， ]*)?(?:请问|请|麻烦)?(?:你)?(?:能否|能不能|可以|能)?(?:帮我|帮忙|给我)?(?:先|使用|用)?(?:联网|上网|全网|在网上|网上|网页|网络)?(?:搜索|检索|搜一搜|查一查|查查|搜搜|查询|查|搜)?(?:一下|下)?[：:，, ]*/u,
      "",
    )
    .replace(
      /^(?:你)?(?:认不认识|知不知道|知道|认识|听说过|了解|了不了解|介绍一下|介绍下|介绍|解释一下|什么是|谁是|who is |what is )/i,
      "",
    )
    .split(/[,，。;；!！?？]/u)[0]
    .replace(/(?:(?:是谁|是什么|什么意思)[吗呢么吧]?|[吗呢么吧])$/u, "")
    .trim();
  const keyword = quoted || subject;
  if (
    keyword.length < 2 ||
    /^(?:他|她|它|这个人|那个人|一下|这个|那个|刚才|上一个|我|你)(?:是谁|呢|吗)?$/.test(
      keyword,
    )
  )
    return;
  return {
    keyword,
    required,
    priority: required || publicSubject.test(text) || timeSensitive.test(text),
  };
}

// A model may choose a narrower topic. Only accept terms grounded in this
// turn, so a previous order or model-invented employer cannot leak into search.
export function reviewSearch(
  lookup: Lookup,
  answer: string,
  proposed?: string,
): string | undefined {
  if (proposed) {
    const q = compact(safeQuery(proposed));
    if (lookup.keyword.toLowerCase().includes(q.toLowerCase()) && q.length >= 2)
      return q;
  }
  if (proposed || lookup.priority || uncertain.test(answer))
    return safeQuery(lookup.keyword);
}
