import { expect, test, type Page } from "@playwright/test";
import type { Frame, Prompt } from "../src/contracts/assistant";

// The default tests do not need credentials or contact any provider.
test.use({
  ...(process.env.AC_SEARCH_DEV === "1"
    ? { baseURL: "http://127.0.0.1:3000" }
    : {}),
  trace: "off",
});
async function chat(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "订单", exact: true }).click();
  const panel = page.locator("[data-assistant=v2]");
  const input = panel.getByLabel("给工作台助手发消息");
  await expect(input).toBeVisible();
  const toggle = panel.getByRole("button", { name: "联网", exact: true });
  const mode = panel.getByLabel("联网模式");
  async function ask(text: string) {
    const turns = panel.locator("article");
    const before = await turns.count();
    await input.fill(text);
    await input.press("Enter");
    await expect(turns).toHaveCount(before + 1, { timeout: 15000 });
    await expect(panel.getByLabel("停止回复")).toHaveCount(0, {
      timeout: 90000,
    });
    return turns.last();
  }
  return { panel, toggle, mode, ask };
}
async function intercept(page: Page, tools = true) {
  const posted: Prompt[] = [];
  let seq = 0;
  await page.route("**/api/assistant/**", async (route) => {
    const request = route.request();
    if (request.url().endsWith("/capabilities"))
      return route.fulfill({
        json: {
          configured: true,
          enabled: true,
          model: "test",
          web: true,
          tools,
          structured: false,
          limits: { modelCallsPerTurn: 24 },
        },
      });
    if (!request.url().endsWith("/turns")) return route.abort();
    const p: Prompt = request.postDataJSON();
    posted.push(p);
    const frame = (f: Partial<Frame>) =>
      "data: " +
      JSON.stringify({
        ...f,
        threadId: p.threadId,
        turnId: p.turnId,
        key: p.scene.key,
        seq: ++seq,
        at: Date.now(),
      }) +
      "\n\n";
    await route.fulfill({
      contentType: "text/event-stream",
      body: [
        frame({
          type: "user",
          text: p.text,
          webMode: !p.web ? "off" : p.webRequired ? "required" : "auto",
        }),
        frame({ type: "message.delta", text: "本轮完成" }),
        frame({ type: "turn.ended" }),
      ].join(""),
    });
  });
  return posted;
}
test("联网授权可选本轮或会话，刷新和新会话都不继承", async ({ page }) => {
  const posted = await intercept(page);
  const { panel, mode, toggle, ask } = await chat(page);
  await expect(toggle).toHaveAttribute("aria-pressed", "false");
  await expect(await ask("你好")).toContainText("联网关闭");
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-pressed", "true");
  await expect(await ask("谢谢")).toContainText("未检索");
  await expect(mode).toHaveValue("off");
  await mode.selectOption("required");
  await ask("机械臂型号");
  await expect(mode).toHaveValue("off");
  await mode.selectOption("session");
  await ask("你好");
  await ask("谢谢");
  await expect(mode).toHaveValue("session");
  expect(posted.map((x) => [x.web, !!x.webRequired])).toEqual([
    [false, false],
    [true, false],
    [true, true],
    [true, false],
    [true, false],
  ]);
  await panel.getByLabel("新对话").click();
  await expect(mode).toHaveValue("off");
  await mode.selectOption("session");
  await page.reload();
  await page.getByRole("button", { name: "订单", exact: true }).click();
  await expect(mode).toHaveValue("off");
});
test("纯文本端点不能点亮联网", async ({ page }) => {
  await intercept(page, false);
  const { toggle, mode } = await chat(page);
  await expect(toggle).toBeDisabled();
  await expect(mode).toBeDisabled();
});
test("真实公开人物问答从工具调用到来源引用和历史恢复", async ({
  page,
}, info) => {
  test.skip(
    process.env.AC_SEARCH_LIVE !== "1",
    "仅显式启用时调用真实模型和 Tavily 免费检索",
  );
  test.setTimeout(160000);
  const { panel, toggle, mode, ask } = await chat(page);
  await expect(toggle).toBeEnabled();
  await toggle.click();
  const article = await ask("你认不认识钱学 森");
  await expect(mode).toHaveValue("off");
  await expect(article.locator('[data-search="auto"]')).toContainText("已检索");
  const sources = article.locator('[data-block="sources"]');
  await expect(sources.getByRole("link").first()).toBeVisible();
  await expect(sources.getByRole("link").first()).toHaveAttribute(
    "href",
    /^https:\/\//,
  );
  await expect(article.getByRole("alert")).toHaveCount(0);
  const number = await sources.getByRole("link").count();
  const answer = (await article.innerText()).split("工具与依据")[0];
  const ids = [...answer.matchAll(/\[(\d+)\]/g)].map((x) => Number(x[1]));
  expect(ids.length).toBeGreaterThan(0);
  expect(ids.every((i) => i >= 1 && i <= number)).toBe(true);
  await article.locator("summary").filter({ hasText: "工具与依据" }).click();
  await expect(article.getByText("检索公开资料", { exact: true })).toHaveCount(
    1,
  );
  await expect(
    article.locator("code").filter({ hasText: /^web\.search\s+钱学森$/ }),
  ).toBeVisible();
  await panel.screenshot({ path: info.outputPath("search.png") });
  console.log(
    JSON.stringify({
      sources: number,
      citations: ids,
      reviewed: await article.getByText(/检索复核/).count(),
      calls: await article.getByText(/模型 \d+ 次/).innerText(),
    }),
  );
  await page.reload();
  await page.getByRole("button", { name: "订单", exact: true }).click();
  await expect(panel.locator('[data-search="auto"]')).toContainText("已检索");
  await expect(mode).toHaveValue("off");
});
