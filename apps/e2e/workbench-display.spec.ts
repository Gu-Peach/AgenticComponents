import { test, expect, type Page } from "@playwright/test";
import { importSceneFromLibrary, openProjectFolder } from "./scene-library";
import { assetModel } from "./asset-library";
import { expectWorkshopLighting, installViewportProbe } from "./viewport-probe";
const widths = [
  { width: 1440, height: 900 },
  { width: 1280, height: 720 },
];
async function theme(page: Page, mode: "dark" | "light") {
  const html = page.locator("html");
  if ((await html.getAttribute("data-theme")) !== mode)
    await page
      .getByRole("button", {
        name: mode === "light" ? "切换到浅色" : "切换到深色",
      })
      .click();
  await expect(html).toHaveAttribute("data-theme", mode);
}
async function screen(page: Page, name: string) {
  if (process.env.AC_EVIDENCE)
    await page.screenshot({
      path: ".agentic/evidence/" + name + ".png",
      animations: "disabled",
    });
}
async function full(page: Page) {
  await page.getByRole("button", { name: "进入全局模式" }).click();
  await expect(page.getByRole("region", { name: "资产库" })).toBeHidden();
  await expect(page.locator(".bottom-dock")).toBeHidden();
  await expect(page.locator(".statusbar")).toBeHidden();
  await expect(page.locator(".splitter:visible")).toHaveCount(0);
  await expect(page.locator(".inspector:visible")).toHaveCount(0);
  await expect
    .poll(() =>
      page
        .locator("canvas")
        .first()
        .evaluate((c) => {
          const r = c.getBoundingClientRect();
          return Math.max(
            Math.abs(r.left),
            Math.abs(r.top),
            Math.abs(r.bottom - innerHeight),
            Math.abs(r.right - innerWidth),
          );
        }),
    )
    .toBeLessThanOrEqual(1);
}

for (const size of widths)
  test(
    "theme, BOM, sources, stage and layout restoration at " + size.width,
    async ({ page }) => {
      test.setTimeout(245000);
      const errors: string[] = [];
      page.on("pageerror", (e) => errors.push(e.message));
      await installViewportProbe(page);
      await page.setViewportSize(size);
      await page.emulateMedia({ colorScheme: "dark" });
      await page.goto("/");
      await expect(page.locator("[data-scene-ready=true]")).toBeVisible({
        timeout: 30000,
      });
      await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
      await screen(page, "empty-dark-" + size.width);
      await theme(page, "light");
      await screen(page, "empty-light-" + size.width);
      await page.reload();
      await expect(page.getByLabel("项目名称")).toBeVisible();
      await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
      await importSceneFromLibrary(page, "S01");
      await expectWorkshopLighting(page);
      const bom = await openProjectFolder(page);
      await expect(bom.locator(".bom-member")).toHaveCount(9);
      const c1 = bom.getByRole("button", { name: "选择 C1", exact: true });
      await c1.click();
      await expect(page.locator(".inspector")).toContainText("Conveyor(1)");
      await expect(page.locator(".inspector")).toContainText("0.2 m/s");
      await expect(page.locator(".inspector")).toContainText("默认 0.4");
      await expect(page.locator(".inspector")).toContainText(
        "C2.end_negative_x",
      );
      await expect(page.locator(".inspector")).toContainText("IN · runTag");
      await expect(page.locator(".inspector")).toContainText(
        "OUT · runningTag",
      );
      await page.getByRole("tab", { name: "资产", exact: true }).click();
      await openProjectFolder(page);
      await expect(c1).toHaveAttribute("aria-expanded", "true");
      const port = page.locator(
        '[data-device-id="C1"][data-interface-id="end_positive_x"]',
      );
      await expect(port).toBeVisible({ timeout: 15000 });
      await port.click();
      await expect(
        page.locator("#inspector-spatial-end_positive_x"),
      ).toHaveAttribute("open", "");
      await screen(page, "s01-bom-light-" + size.width);
      await importSceneFromLibrary(page, "S08");
      await expect(bom.locator(".bom-member")).toHaveCount(5);
      await bom.getByRole("button", { name: "选择 T1", exact: true }).click();
      await bom.getByRole("button", { name: /行为脚本/ }).click();
      const viewer = page.getByRole("dialog", { name: /查看/ });
      await expect(viewer).toContainText("RotaryIndexMotion");
      await page.getByLabel("关闭脚本").click();
      await bom.getByRole("button", { name: /已有工艺/ }).click();
      await expect(viewer).toContainText("index_to_robot");
      await viewer.getByLabel("查找源码").fill("index_to_robot");
      await viewer.getByLabel("查找源码").press("Enter");
      await expect(viewer.locator('[aria-current="true"]')).toContainText(
        "index_to_robot",
      );
      await screen(page, "s08-source-" + size.width);
      const before = await page.locator("main").boundingBox();
      await full(page);
      await expect(viewer).toBeHidden();
      await page.keyboard.press("Escape");
      if (
        await page
          .locator("main")
          .evaluate(() => Boolean(document.fullscreenElement))
      )
        await page.evaluate(() => document.exitFullscreen());
      await expect(viewer).toBeVisible();
      await expect
        .poll(() => page.locator("main").boundingBox())
        .toEqual(before);
      await page.getByLabel("关闭脚本").click();
      const playback = page.getByRole("group", { name: "场景播放控制" });
      await playback
        .getByRole("button", { name: "播放场景", exact: true })
        .click();
      const run = page.getByRole("region", { name: "场景运行" });
      await expect(run).toContainText(/tick [1-9]/, { timeout: 45000 });
      await expectWorkshopLighting(page);
      const session = /run (\S+) · tick/.exec(await run.innerText())![1];
      await page.getByRole("tab", { name: /终端/ }).click();
      const index = page
        .getByRole("log")
        .locator('[data-kind="submit"]')
        .filter({ hasText: "index_to_robot" });
      await expect(index).toBeVisible({ timeout: 65000 });
      // Keep both theme captures inside the first real turning interval, even on a slow renderer.
      const speed = playback.getByLabel("场景播放速度");
      await speed.fill("0.1");
      await speed.press("Enter");
      const measure = async (theme: string) => {
        const marker = await page.locator(".statusbar").innerText();
        const [elapsed] = await index.locator("code").allTextContents();
        expect(marker).toContain("tick");
        await screen(page, "s08-playing-" + theme + "-" + size.width);
        const after = await page.locator(".statusbar").innerText();
        const visibleTicks = [marker, after].map((v) =>
          Number(/tick (\d+)/.exec(v)?.[1]),
        );
        expect(Math.min(...visibleTicks)).toBeGreaterThanOrEqual(434);
        expect(Math.max(...visibleTicks)).toBeLessThan(764);
        if (process.env.AC_EVIDENCE) {
          const { writeFile } = await import("node:fs/promises");
          await writeFile(
            ".agentic/evidence/s08-playing-" +
              theme +
              "-" +
              size.width +
              ".json",
            JSON.stringify({
              session,
              marker,
              visibleTicks,
              elapsed,
              theme,
              size,
              dpr: await page.evaluate(() => devicePixelRatio),
            }),
          );
        }
      };
      await measure("light");
      await theme(page, "dark");
      await measure("dark");
      await speed.fill("1");
      await speed.press("Enter");
      await page
        .getByRole("tablist", { name: "底部工作面板" })
        .getByRole("tab", { name: /PLC/ })
        .click();
      await expect(run).toContainText(session);
      await playback.getByLabel("暂停场景").click();
      await expect(run).toContainText("paused");
      const paused = await run.innerText();
      await page.evaluate(() => {
        HTMLElement.prototype.requestFullscreen = () =>
          Promise.reject(new Error("Denied"));
      });
      await full(page);
      await page.mouse.move(160, 180);
      await screen(page, "s08-full-" + size.width);
      await expectWorkshopLighting(page);
      const exit = page.getByRole("button", {
        name: "退出全局模式",
        exact: true,
      });
      await page.mouse.move(180, 201);
      await exit.focus();
      await exit.click({ timeout: 10000 });
      await expect(run).toBeVisible();
      expect(await run.innerText()).toEqual(paused);
      await playback.getByLabel("继续场景").click();
      await full(page);
      await page.keyboard.press("Escape");
      await expect(run).toContainText(session);
      await expect(run).not.toHaveText(paused);
      await playback.getByLabel("停止场景").click();
      expect(errors).toEqual([]);
    },
  );

test("a grid drop and two copies have three separate editable BOM rows", async ({
  page,
}) => {
  test.setTimeout(100000);
  await page.goto("/");
  const first = await assetModel(page, "Conveyor_aankws");
  await page.getByRole("button", { name: "切换缩略图" }).click();
  await first.scrollIntoViewIfNeeded();
  await expect(first.locator(".thumb i")).toBeVisible({ timeout: 30000 });
  await first.dragTo(page.locator("canvas").first());
  await expect(page.locator(".statusbar")).toContainText("1 个实例");
  await first.dblclick();
  await expect(page.locator(".statusbar")).toContainText("2 个实例");
  await (await assetModel(page, "robot_UR10")).dblclick();
  await expect(page.locator(".statusbar")).toContainText("3 个实例");
  const bom = await openProjectFolder(page);
  const members = bom.locator("[data-member]");
  await expect(members).toHaveCount(3);
  const ids = await members.evaluateAll((nodes) =>
    nodes.map((n) => n.getAttribute("data-member")),
  );
  expect(new Set(ids).size).toBe(3);
  await members.first().locator(".tree-select").click();
  await page.getByRole("button", { name: "移除", exact: true }).click();
  await expect(members).toHaveCount(2);
  await page.keyboard.press("Control+s");
  await expect(page.locator(".statusbar")).toContainText("本地项目");
  await page.reload();
  await openProjectFolder(page);
  await expect(members).toHaveCount(2);
  expect(
    await members.evaluateAll((nodes) =>
      nodes.map((n) => n.getAttribute("data-member")),
    ),
  ).toEqual(ids.slice(1));
});
