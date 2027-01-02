import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { mkdir, writeFile } from "node:fs/promises";
import { importSceneFromLibrary } from "./scene-library";

const suite = process.env.AC_ASSISTANT_SUITE;
test.skip(!suite, "手动启用的真实模型批次");
test.use({ trace: "off" });
test("018 · 运行期间追问、停答、重复确认与视口进度", async ({ page }) => {
  test.setTimeout(720000);
  const trialId = randomUUID(),
    dir = ".agentic/assistant/runs/" + suite + "/_runtime/" + trialId;
  await mkdir(dir, { recursive: true });
  let claims = 0;
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const caps = await (
    await page.request.get("/api/assistant/capabilities")
  ).json();
  expect(caps.model).toBe("qwen4-35b-a3b");
  expect(caps.suiteId).toBe(suite);
  await page.route("**/api/assistant/turns", async (route) => {
    const body = route.request().postDataJSON();
    await route.continue({
      postData: JSON.stringify({ ...body, caseId: "_runtime", trialId }),
    });
  });
  page.on("request", (r) => {
    if (
      r.url().includes("/actions?threadId") &&
      r.method() === "POST" &&
      r.postDataJSON().type === "confirm"
    )
      claims++;
  });
  await page.goto("/");
  await importSceneFromLibrary(page, "S08");
  const active = page.getByRole("status", { name: "任务交付进度" });
  const p = page.locator("[data-assistant=v2]"),
    q = p.getByLabel("给工作台助手发消息");
  await page.getByRole("button", { name: "订单", exact: true }).click();
  await p.getByText("填入订单", { exact: true }).click();
  await p.getByRole("button", { name: "规划并运行", exact: true }).click();
  const approve = p.getByRole("button", { name: "确认运行", exact: true });
  await expect(approve).toBeEnabled({ timeout: 90000 });
  await expect(active).toHaveCount(0);
  await approve.evaluate((el: HTMLButtonElement) => {
    el.click();
    el.click();
  });
  await expect(active).toHaveAttribute("data-state", "running", {
    timeout: 75000,
  });
  expect(claims).toBe(1);
  const id = await active.getAttribute("data-run");
  const play = page.getByRole("group", { name: "场景播放控制" });
  await play.getByLabel("暂停场景", { exact: true }).click();
  await expect(play).toContainText("已暂停");
  const before = await active.innerText();
  await q.fill("请只读查询当前仿真状态和交付数，列出运行回执。");
  await q.press("Enter");
  // The model may ask for status and diagnostic evidence in parallel.
  // Both cards must refer to the same paused physical session.
  const evidence = p.locator("article").last().locator("[data-block=runtime]");
  await expect(evidence.first()).toBeVisible({
    timeout: 60000,
  });
  await expect(p.getByLabel("停止回复")).toHaveCount(0, { timeout: 60000 });
  for (const card of await evidence.all()) {
    await expect(card).toContainText(id!.slice(0, 8));
    await expect(card).toContainText("paused");
    await expect(card).toContainText(before.match(/\d+\/\d+/)![0]);
  }
  await expect(active).toHaveText(before, { useInnerText: true });
  const positions = [];
  const split = page.getByRole("separator", { name: "调整明细宽度" });
  for (const w of [280, 320, 440]) {
    if ((await split.getAttribute("aria-valuenow")) !== String(w)) {
      const box = (await split.boundingBox())!;
      const dx = Number(await split.getAttribute("aria-valuenow")) - w;
      await page.mouse.move(box.x + 2, box.y + 52);
      await page.mouse.down();
      await page.mouse.move(box.x + 2 + dx, box.y + 52);
      await page.mouse.up();
    }
    await expect(split).toHaveAttribute("aria-valuenow", String(w));
    const a = (await active.boundingBox())!,
      v = (await page.locator("main").boundingBox())!;
    const offset = Math.abs(a.x + a.width / 2 - v.x - v.width / 2);
    expect(offset).toBeLessThanOrEqual(1);
    expect(
      await p.evaluate((el) => el.scrollWidth - el.clientWidth),
    ).toBeLessThanOrEqual(1);
    positions.push({ width: w, offset });
  }
  await page.screenshot({ path: dir + "/paused.png" });
  await play.getByLabel("继续场景").click();
  await p.getByRole("button", { name: "深度思考" }).click();
  await q.fill(
    "请详细解释数字孪生车间调度和路径规划有哪些差异，列出常见问题。",
  );
  const submitted = page.waitForResponse(
    (r) =>
      r.url().endsWith("/api/assistant/turns") &&
      r.request().method() === "POST",
  );
  const stopped = page.waitForResponse(
    (r) =>
      r.url().includes("/actions?threadId") &&
      r.request().postDataJSON().type === "stop",
    { timeout: 18000 },
  );
  await q.press("Enter");
  expect((await submitted).status()).toBe(200);
  await p
    .getByRole("button", { name: "停止回复", exact: true })
    .evaluate((el: HTMLButtonElement) => el.click());
  const acknowledgement = await stopped;
  expect(await acknowledgement.json()).toEqual({ ok: true });
  await expect(p).toContainText("已停止回复", { timeout: 30000 });
  await expect(active).toHaveAttribute("data-run", id!);
  await expect(play).toContainText("播放中");
  await p.getByRole("button", { name: "新对话" }).click();
  await expect(active).toHaveAttribute("data-run", id!);
  const rate = play.getByLabel("场景播放速度");
  await rate.fill("4");
  await rate.press("Enter");
  await expect(active).toContainText("任务通过", { timeout: 510000 });
  await expect(active).toContainText("已交付 4/4 件");
  await page.screenshot({ path: dir + "/completed.png" });
  expect(errors).toEqual([]);
  await writeFile(
    dir + "/check.json",
    JSON.stringify({
      trialId,
      claims,
      positions,
      runId: id,
      final: await active.innerText(),
      errors,
    }),
  );
});
