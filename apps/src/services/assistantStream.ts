import type { AssistantAction, Frame } from "@/contracts/assistant";
import { dataFrames } from "@/lib/eventStream";
let tab: string | undefined;
function headers() {
  let id = localStorage.getItem("ac.assistant.owner");
  if (!id) {
    id = crypto.randomUUID();
    localStorage.setItem("ac.assistant.owner", id);
  }
  return {
    "Content-Type": "application/json",
    "X-AC-User": id,
    "X-AC-Page": (tab ??= crypto.randomUUID()),
  };
}
export async function assistantApi(
  path: string,
  method = "GET",
  params?: unknown,
) {
  const r = await fetch("/api/assistant/" + path, {
    headers: headers(),
    cache: "no-store",
    method,
    body: params ? JSON.stringify(params) : undefined,
  });
  if (!r.ok)
    throw Error((await r.json().catch(() => ({}))).error || "助手连接失败");
  return r;
}
export async function action(
  frame: Pick<Frame, "threadId" | "turnId">,
  a: AssistantAction,
) {
  return (
    await assistantApi(
      "turns/" + frame.turnId + "/actions?threadId=" + frame.threadId,
      "POST",
      a,
    )
  ).json();
}
export async function readAssistant(
  r: Response,
  accept: (frame: Frame) => Promise<void>,
) {
  if (!r.body) throw Error("缺少事件流");
  for await (const text of dataFrames(r.body, 24_000_000))
    await accept(JSON.parse(text) as Frame);
}
