/** No order, scene, key or response text is logged. Supply --env-file=.env when run outside Next. */
import { randomUUID } from "node:crypto";
import {
  completion,
  config,
  type Capabilities,
  type Message,
  type ToolDef,
} from "../src/server/assistant/model";
import { saveJson } from "../src/server/assistant/usage";
const suiteId = process.env.AC_ASSISTANT_SUITE;
if (
  !suiteId ||
  config().model !== "qwen4-35b-a3b" ||
  config().url.hostname !== "api.3stooges.chat"
)
  throw Error("请核对本轮模型和批次");
const caps: Capabilities = {
  stream: false,
  tools: false,
  parallel: false,
  thinking: false,
  thinkingWithTools: false,
  structured: false,
};
const threadId = randomUUID();
const tools: ToolDef[] = ["alpha", "beta"].map((name) => ({
  type: "function",
  function: {
    name: "read_" + name,
    description: "读取 " + name + " 的代号，无副作用。",
    parameters: { type: "object", properties: {}, additionalProperties: false },
  },
}));
const send = (
  stage: string,
  messages: Message[],
  thinking = false,
  withTools = false,
  structured = false,
) =>
  completion({
    messages,
    tools: withTools ? tools : undefined,
    structured,
    thinking,
    maxTokens: thinking ? 2400 : 450,
    signal: new AbortController().signal,
    billing: {
      suiteId,
      caseId: "_probe",
      threadId,
      turnId: randomUUID(),
      stage,
    },
    onUsage: (r) =>
      console.log(
        r.stage,
        r.outcome,
        r.http,
        r.errorCode,
        r.finish,
        r.tokens,
        r.elapsedMs,
      ),
  });
const user = (content: string): Message => ({ role: "user", content });
async function loop(thinking: boolean) {
  const id = thinking ? "combined" : "native";
  const msgs = [
    user(
      "请同时调用 read_alpha 和 read_beta，得到两个代号后直接输出这两个代号。",
    ),
  ];
  const a = await send(id, msgs, thinking, true);
  if (
    !a.calls.length ||
    a.calls.some((c) => !tools.some((t) => t.function.name === c.function.name))
  )
    return false;
  if (!thinking) caps.parallel = a.calls.length === 2;
  const seen = new Set<string>();
  msgs.push({
    role: "assistant",
    content: a.content || null,
    tool_calls: a.calls,
    ...(thinking && a.reasoning ? { reasoning_content: a.reasoning } : {}),
  });
  for (const call of a.calls) {
    const token = call.function.name === "read_alpha" ? "AX51" : "BY62";
    seen.add(token);
    msgs.push({
      role: "tool",
      tool_call_id: call.id,
      content: JSON.stringify({ token }),
    });
  }
  const b = await send(id + "-return", msgs, thinking, true);
  return (
    [...seen].every((x) => b.content.includes(x)) &&
    (!thinking || !!a.reasoning || !!b.reasoning)
  );
}
async function main() {
  const a = await send("text", [
    user("请用两句话介绍坐标系，以及如何描述三维物体的位置。"),
  ]);
  caps.stream = a.fragments > 1;
  if (!caps.stream) throw Error("未验证流式输出");
  try {
    caps.tools = await loop(false);
  } catch {
    console.log("native tools unsupported");
  }
  try {
    const r = await send(
      "deep",
      [user("比较 7×9 和 8×8 的大小，给出较大的数。")],
      true,
    );
    caps.thinking = !!r.reasoning && r.content.includes("64");
  } catch {
    console.log("deep mode unsupported");
  }
  if (caps.tools && caps.thinking)
    try {
      caps.thinkingWithTools = await loop(true);
    } catch {
      console.log("joint mode unsupported");
    }
  if (!caps.tools)
    try {
      const r = await send(
        "structured",
        [user('只输出 JSON 对象 {"ok":true}。')],
        false,
        false,
        true,
      );
      caps.structured = JSON.parse(r.content).ok === true;
    } catch {
      console.log("structured unsupported");
    }
  caps.testedAt = new Date().toISOString();
  saveJson(config().capsFile, caps);
  console.log(caps);
}
main().catch((e) => {
  console.error(e.message);
  process.exitCode = 1;
});
