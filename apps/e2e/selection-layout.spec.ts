import { expect, test } from "@playwright/test";
import {
  installViewportProbe,
  expectVisiblePackage,
  worldPosition,
  idleDraws,
} from "./viewport-probe";
import { openProjectFolder, importSceneFromLibrary } from "./scene-library";
import { writeFile, mkdir } from "node:fs/promises";

test("real GLB picking, idle frames, a movable pinned script, and a maximised split view survive scene-only mode", async ({
  page,
}) => {
  test.setTimeout(185000);
  await installViewportProbe(page);
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/");
  await importSceneFromLibrary(page, "S01");
  await expectVisiblePackage(page);
  const bom = await openProjectFolder(page);
  const count = await idleDraws(page);
  expect(count).toBeLessThan(12);
  // Project the top of C1 roller 26. The centre of the whole conveyor is a gap between rollers.
  const point = await worldPosition(page, [1.7746, 0.196, -1.196711]);
  await page.mouse.click(point.x, point.y);
  const c1 = bom.getByRole("button", { name: "选择 C1", exact: true });
  await expect(c1).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".inspector")).toContainText("Conveyor(1)");
  await bom.getByRole("button", { name: "选择 R1", exact: true }).click();
  await expect(c1).toHaveAttribute("aria-pressed", "false");
  await page
    .locator("canvas")
    .first()
    .click({ position: { x: 74, y: 180 } });
  await expect(page.getByText("场景摘要", { exact: true })).toBeVisible();
  await bom.getByRole("button", { name: /已有工艺/ }).click();
  const dialog = page.getByRole("dialog", { name: /查看/ });
  await expect(dialog).toBeVisible();
  const drag = async (delta: number) => {
    const bounds = (await dialog.boundingBox())!;
    await page.mouse.move(bounds.x + 45, bounds.y + 12);
    await page.mouse.down();
    await page.mouse.move(bounds.x + 45 + delta, bounds.y + 24, { steps: 3 });
    await page.mouse.up();
  };
  const first = (await dialog.boundingBox())!;
  await drag(26);
  const moved = (await dialog.boundingBox())!;
  expect(moved.x - first.x).toBeGreaterThan(10);
  await dialog.getByTitle("固定窗口位置").click();
  await drag(-23);
  expect(await dialog.boundingBox()).toEqual(moved);
  await dialog.getByLabel("关闭脚本").click();
  const left = page.getByRole("separator", { name: "调整左侧栏宽度" });
  await left.press("ArrowRight");
  const adjusted = await left.boundingBox();
  await page.getByRole("tab", { name: "行为控制树" }).click();
  await expect(page.getByRole("region", { name: "程序结构" })).toContainText(
    "S01-O",
  );
  await page.getByLabel("切换设备明细").click();
  await page.getByRole("button", { name: "最大化底部面板" }).click();
  const main = page.locator("main");
  const original = await main.boundingBox();
  const toggle = page.getByRole("button", { name: "进入全局模式" });
  await page.evaluate(() => {
    HTMLElement.prototype.requestFullscreen = () =>
      Promise.reject(new Error("window fallback"));
  });
  await toggle.click();
  await expect(page.getByRole("region", { name: "程序结构" })).toBeHidden();
  await expect(page.locator(".splitter:visible")).toHaveCount(0);
  await expect(page.locator("canvas").first()).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(toggle).toBeFocused();
  await expect.poll(() => main.boundingBox()).toEqual(original);
  await expect(page.getByRole("region", { name: "程序结构" })).toBeVisible();
  expect((await left.boundingBox())!.x).toBe(adjusted!.x);
  await expect(page.locator(".inspector:visible")).toHaveCount(0);
  if (process.env.AC_EVIDENCE) {
    await mkdir(".agentic/evidence", { recursive: true });
    await writeFile(
      ".agentic/evidence/s01-layout.json",
      JSON.stringify({
        idleFrames: 24,
        draws: count,
        clicked: point,
        owner: "C1",
        scriptBefore: first,
        scriptAfter: moved,
        layoutBefore: original,
        layoutAfter: await main.boundingBox(),
      }),
    );
  }
  expect(errors).toEqual([]);
});
