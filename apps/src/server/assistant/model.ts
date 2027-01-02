import { createHash } from "node:crypto";
import path from "node:path";
import { dataFrames } from "@/lib/eventStream";
import { readJson, reserve, root, type Billing, type Attempt } from "./usage";
export type Call = {
  id: string;
  type: "function";
  function: { name: string; arguments: string };
};
export type Message = {
  role: "user" | "assistant" | "tool" | "system";
  content: string | null;
  tool_calls?: Call[];
  tool_call_id?: string;
  reasoning_content?: string;
};
export type ToolDef = {
  type: "function";
  function: {
    name: string;
    description: string;
    parameters: Record<string, unknown>;
  };
};
export type Capabilities = {
  stream: boolean;
  tools: boolean;
  parallel: boolean;
  thinking: boolean;
  thinkingWithTools: boolean;
  structured: boolean;
  testedAt?: string;
};
export function config() {
  const model = process.env.LLM_MODEL?.trim() || "",
    key = process.env.LLM_API_KEY?.trim();
  const url = new URL(
    process.env.LLM_BASE_URL?.trim() || "https://missing.invalid/",
  );
  if (
    !key ||
    !model ||
    !/^[a-zA-Z0-9_./:-]{1,120}$/.test(model) ||
    /^sk-/i.test(model) ||
    url.protocol !== "https:" ||
    url.username ||
    url.password ||
    url.search ||
    url.hash ||
    url.hostname === "missing.invalid"
  )
    throw Error("请在服务端检查 LLM 模型、地址和凭据");
  const base = url.pathname.replace(/\/+$/, "") || "/v1";
  url.pathname = base.endsWith("/chat/completions")
    ? base
    : base + "/chat/completions";
  const fingerprint = createHash("sha256")
    .update(url.href + "|" + model)
    .digest("hex")
    .slice(0, 20);
  return {
    model,
    key,
    url,
    capsFile: path.join(root, "capabilities", fingerprint + ".json"),
  };
}
export function capabilities(): Capabilities {
  return (
    readJson<Capabilities>(config().capsFile) ?? {
      stream: false,
      tools: false,
      parallel: false,
      thinking: false,
      thinkingWithTools: false,
      structured: false,
    }
  );
}
type Part = {
  id?: string;
  model?: string;
  usage?: {
    total_tokens?: number;
    prompt_tokens?: number;
    completion_tokens?: number;
  };
  choices?: {
    index?: number;
    finish_reason?: string;
    delta?: {
      content?: string;
      reasoning_content?: string;
      tool_calls?: (Partial<Call> & { index?: number })[];
    };
  }[];
  error?: object;
};
export interface CompletionOptions {
  messages: Message[];
  tools?: ToolDef[];
  signal: AbortSignal;
  thinking?: boolean;
  maxTokens?: number;
  structured?: boolean;
  billing: Billing;
  delta?: (text: string, kind: "text" | "thinking") => void;
  onUsage?: (record: Attempt) => void;
}
export async function completion(o: CompletionOptions) {
  const { model, key, url } = config();
  const payload = JSON.stringify({
    model,
    messages: o.messages,
    stream: true,
    stream_options: { include_usage: true },
    enable_thinking: !!o.thinking,
    temperature: 0,
    max_tokens: o.maxTokens ?? (o.thinking ? 6144 : 2048),
    ...(o.tools?.length ? { tools: o.tools, tool_choice: "auto" } : {}),
    ...(o.structured ? { response_format: { type: "json_object" } } : {}),
  });
  const timeout = AbortSignal.timeout(120000),
    signal = AbortSignal.any([timeout, o.signal]);
  signal.throwIfAborted();
  const { item, finish } = reserve(o.billing, model);
  let content = "",
    reasoning = "",
    done = false,
    fragments = 0;
  const parts = new Map<number, Call>();
  try {
    const response = await fetch(url, {
      method: "POST",
      redirect: "error",
      cache: "no-store",
      signal,
      headers: {
        "content-type": "application/json",
        Authorization: "Bearer " + key,
      },
      body: payload,
    });
    item.http = response.status;
    if (!response.ok || !response.body) throw Error("HTTP");
    for await (const frame of dataFrames(response.body)) {
      if (frame.trim() === "[DONE]") {
        done = true;
        break;
      }
      const chunk: Part = JSON.parse(frame);
      if (chunk.error) throw Error("PROVIDER");
      if (chunk.model && /^[\w.\/:-]{1,120}$/.test(chunk.model))
        item.returnedModel = chunk.model;
      if (chunk.id && /^[\w.:-]{1,140}$/.test(chunk.id))
        item.providerId = chunk.id;
      if (chunk.usage) {
        item.tokens = chunk.usage.total_tokens;
        item.input = chunk.usage.prompt_tokens;
        item.output = chunk.usage.completion_tokens;
      }
      for (const choice of chunk.choices ?? []) {
        if (choice.index && choice.index !== 0) continue;
        if (choice.finish_reason) item.finish = choice.finish_reason;
        const d = choice.delta;
        if (!d) continue;
        for (const type of ["thinking", "text"] as const) {
          const text = type === "thinking" ? d.reasoning_content : d.content;
          if (typeof text !== "string" || !text) continue;
          item.ttft ??= Date.now() - item.startedAt;
          if (type === "text") {
            content += text;
            fragments++;
          } else if (o.thinking) reasoning += text;
          else continue;
          o.delta?.(text, type);
        }
        for (const c of d.tool_calls ?? []) {
          const i = c.index ?? 0;
          if (!Number.isInteger(i) || i < 0 || i >= 32)
            throw Error("TOOL_INDEX");
          const call = parts.get(i) ?? {
            id: "",
            type: "function",
            function: { name: "", arguments: "" },
          };
          if (c.id && call.id && c.id !== call.id) throw Error("CALL_ID");
          if (c.id) call.id = c.id;
          if (c.function?.name) call.function.name += c.function.name;
          if (c.function?.arguments)
            call.function.arguments += c.function.arguments;
          if (call.function.arguments.length > 32000) throw Error("ARG_SIZE");
          parts.set(i, call);
        }
      }
    }
    signal.throwIfAborted();
    if (
      (!done && !item.finish) ||
      (item.finish && !["stop", "tool_calls"].includes(item.finish))
    )
      throw Error("INCOMPLETE");
    const calls = [...parts].sort(([a], [b]) => a - b).map(([, v]) => v);
    if (calls.length) {
      if (
        !item.finish ||
        calls.some((c) => !c.id || !c.function.name) ||
        new Set(calls.map((c) => c.id)).size !== calls.length
      )
        throw Error("INCOMPLETE");
      for (const c of calls) JSON.parse(c.function.arguments);
    } else if (!content.trim() || item.finish === "tool_calls")
      throw Error("EMPTY");
    item.outcome = "ok";
    return { content, calls, reasoning, fragments, attemptId: item.attemptId };
  } catch (error) {
    const code = (error as { cause?: { code?: string } }).cause?.code;
    item.outcome = o.signal.aborted
      ? "cancelled"
      : timeout.aborted
        ? "timeout"
        : "failed";
    item.errorCode =
      code && /^[A-Z_0-9]+$/.test(code)
        ? code
        : error instanceof Error && /^[A-Z_0-9]+$/.test(error.message)
          ? error.message
          : "STREAM";
    throw Error(
      o.signal.aborted
        ? "已停止回复"
        : timeout.aborted
          ? "模型请求超时"
          : item.http && item.http >= 400
            ? "模型服务返回 HTTP " + item.http
            : "模型响应中断或格式不完整 · " + item.errorCode,
    );
  } finally {
    finish();
    o.onUsage?.(item);
  }
}
