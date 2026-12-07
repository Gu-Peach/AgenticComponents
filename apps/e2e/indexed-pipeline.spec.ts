import { expect, test } from "@playwright/test";
import { importSceneFromLibrary } from "./scene-library";
import { expectVisiblePackage, installViewportProbe } from "./viewport-probe";

for (const scene of ["S11", "S12", "S13", "S14", "S15", "S16", "S17", "S18"] as const)
  test(`imports ${scene} and starts its production cycle`, async ({
    page,
  }) => {
    test.setTimeout(150000);
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    if (scene === "S16" || scene === "S17") await installViewportProbe(page);
    await page.goto("/");
    await importSceneFromLibrary(page, scene);
    const panel = page.getByRole("region", { name: "场景运行" });
    const prepare = page.getByRole("button", {
      name: "准备候选仿真",
      exact: true,
    });
    await expect(prepare).toBeVisible({ timeout: 90000 });
    if (scene === "S16" || scene === "S17") await expectVisiblePackage(page);
    await prepare.click();
    await expect(panel).toContainText("ready", { timeout: 60000 });
    await panel.getByRole("button", { name: "运行", exact: true }).click();
    await expect(panel).toContainText(/tick [1-9]/, { timeout: 20000 });
    await panel.getByRole("button", { name: "暂停", exact: true }).click();
    await expect(panel).toContainText("paused");
    if (scene === "S16" || scene === "S17") await expectVisiblePackage(page);
    expect(errors).toEqual([]);
  });
