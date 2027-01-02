import { expect, test } from "@playwright/test";
import { importSceneFromLibrary } from "./scene-library";
import { randomUUID } from "node:crypto";
import { mkdir, writeFile } from "node:fs/promises";
import type { Frame } from "../src/contracts/assistant";
const suite = process.env.AC_ASSISTANT_SUITE;
test.skip(!suite, "仅在有真实验收批次时运行");
test.use({ trace: "off" });
test("018 · 对话、只读、澄清、仅生成和历史恢复", async ({ page }) => {
  test.setTimeout(260000);
  const trialId = randomUUID();
  const dir = ".agentic/assistant/runs/" + suite + "/_chat/" + trialId;
  await mkdir(dir, { recursive: true });
  const turns: string[] = [],
    errors: string[] = [];
  let id = "",
    owner = "",
    tab = "";
  page.on("pageerror", (e) => errors.push(e.message));
  const calls: string[] = [];
  page.on("request", (req) => {
    if (req.url().endsWith("/api/scene-snapshots")) calls.push(req.method());
  });
  const cap = await (
    await page.request.get("/api/assistant/capabilities")
  ).json();
  expect(cap.model).toBe("qwen4-35b-a3b");
  expect(cap.suiteId).toBe(suite);
  await page.route("**/api/assistant/turns", async (route) => {
    const req = route.request(),
      body = req.postDataJSON();
    turns.push(body.turnId);
    id = body.threadId;
    owner = req.headers()["x-ac-user"];
    tab = req.headers()["x-ac-page"];
    await route.continue({
      postData: JSON.stringify({ ...body, caseId: "_chat", trialId }),
    });
  });
  const headers = () => ({ "x-ac-user": owner, "x-ac-page": tab });
  const get = async () =>
    (
      await (
        await page.request.get("/api/assistant/threads/" + id, {
          headers: headers(),
        })
      ).json()
    ).events as Frame[];
  const panel = page.locator("[data-assistant=v2]");
  const input = panel.getByLabel("给工作台助手发消息");
  const toggle = page.getByRole("button", { name: "订单", exact: true });
  async function ask(text: string, scope = "发送") {
    const n = await panel.locator("article").count();
    await input.fill(text);
    await panel.getByRole("button", { name: scope, exact: true }).click();
    await expect(panel.locator("article")).toHaveCount(n + 1, {
      timeout: 15000,
    });
    await expect(panel.getByLabel("停止回复")).toHaveCount(0, {
      timeout: 65000,
    });
    await expect(input).toHaveValue("");
    const ev = (await get()).filter((f) => f.turnId === turns.at(-1));
    expect(ev.some((e) => e.type === "problem")).toBeFalsy();
    return ev;
  }
  await page.goto("/");
  await toggle.click();
  await expect(input).toBeVisible();
  await panel.getByRole("button", { name: "深度思考", exact: true }).click();
  await panel.getByRole("button", { name: "显示思考过程" }).click();
  const hi = await ask("你好，请简单介绍你的用途。");
  expect(hi.filter((e) => e.type === "message.delta").length).toBeGreaterThan(
    1,
  );
  expect(
    hi.some((e) => e.type === "job.started" || e.type === "thinking.delta"),
  ).toBe(false);
  expect(calls).toEqual([]);
  await expect(
    panel.locator("summary").filter({ hasText: "模型思考过程" }),
  ).toHaveCount(1);
  await panel.getByRole("button", { name: "显示思考过程" }).click();
  await expect(
    panel.locator("summary").filter({ hasText: "模型思考过程" }),
  ).toHaveCount(0);
  await panel.getByRole("button", { name: "深度思考", exact: true }).click();
  await ask("你能做什么？");
  expect(calls).toEqual([]);
  const other = await page.request.get("/api/assistant/threads/" + id, {
    headers: { ...headers(), "x-ac-user": randomUUID() },
  });
  expect(other.ok()).toBe(false);
  await page.reload();
  await toggle.click();
  await expect(panel.locator("article")).toHaveCount(2);
  await importSceneFromLibrary(page, "S01");
  await toggle.click();
  const lookup = await ask("请读取现场设备列表，列出所有设备和行为。");
  expect(lookup.some((e) => e.block?.kind === "devices")).toBe(true);
  const idle = await ask(
    "请用运行状态工具查一下当前现场的仿真状态。只读查询，不要下单。",
  );
  expect(
    idle.some(
      (e) =>
        e.block?.kind === "runtime" &&
        e.block.rows.some((r) => r.id === "idle"),
    ),
  ).toBe(true);
  expect(idle.some((e) => e.type === "tool.failed")).toBe(false);
  expect(calls).toEqual([]);
  const first = await ask(
    "分拣，A到C4.exit，B到C3.exit，空盘从C2.exit退出，每盘停一次。",
    "仅规划",
  );
  expect(first.some((e) => e.type === "clarification.required")).toBe(true);
  const second = await ask("三盘，每盘6件A和6件B，只规划。");
  expect(second.some((e) => e.job?.status === "planned")).toBe(true);
  const table = panel.locator('[data-block="steps"]').last();
  await table.locator("button").filter({ hasText: "s02" }).click();
  await expect(table.locator("button[aria-pressed=true]")).toHaveCount(1);
  await input.fill("这份未发送草稿不能改变点位");
  await expect(table.locator("button[aria-pressed=true]")).toHaveCount(1);
  await panel.getByRole("button", { name: "仅生成代码", exact: true }).click();
  await expect(panel.locator('[data-block="program"]')).toBeVisible({
    timeout: 50000,
  });
  await expect(panel.getByLabel("停止回复")).toHaveCount(0, { timeout: 55000 });
  await expect(input).toHaveValue("这份未发送草稿不能改变点位");
  await expect(page.getByRole("status", { name: "任务交付进度" })).toHaveCount(
    0,
  );
  const data = await get();
  expect(data.filter((x) => x.type === "approval.required")).toHaveLength(0);
  expect(data.some((x) => x.job?.status === "ready")).toBe(true);
  const end = data.at(-1)!.seq;
  const events = await page.request.get(
    "/api/assistant/threads/" + id + "/events",
    { headers: { ...headers(), "Last-Event-ID": String(end - 2) } },
  );
  const lines = (await events.text())
    .split("\n")
    .filter((x) => x.startsWith("data: "));
  expect(lines.map((x) => JSON.parse(x.slice(6)).seq)).toEqual([end - 1, end]);
  await page.screenshot({ path: dir + "/conversation.png" });
  expect(errors).toEqual([]);
  await writeFile(
    dir + "/check.json",
    JSON.stringify({
      trialId,
      turns,
      deliveryStarted: false,
      checks: [
        "greeting",
        "idle_status",
        "stream",
        "ephemeral",
        "read_only",
        "owner",
        "history",
        "clarification",
        "table",
        "draft",
        "generate_only",
        "cursor",
      ],
    }),
  );
});
