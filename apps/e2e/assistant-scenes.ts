import { expect, type Page } from "@playwright/test";
import { assetModel } from "./asset-library";
import { importSceneFromLibrary } from "./scene-library";
async function place(page: Page, name: string, pos: number[], yaw = 0) {
  const asset = await assetModel(page, name);
  await asset.scrollIntoViewIfNeeded();
  await asset.dragTo(page.locator("canvas").first());
  await expect(page.getByLabel("设备名称")).toHaveValue(new RegExp(name));
  for (const [i, n] of pos.entries()) {
    const field = page.getByLabel("position-" + "XYZ"[i], { exact: true });
    await field.fill(String(n));
    await field.press("Tab");
  }
  if (yaw) {
    const field = page.getByLabel("rotation-Y", { exact: true });
    await field.fill(String(yaw));
    await field.press("Tab");
  }
}

export async function loadScene(page: Page, id: string) {
  if (id === "casting-demo") {
    await expect(page.locator("[data-scene-ready=true]")).toBeVisible({
      timeout: 30000,
    });
    await place(page, "robot_UR10", [0, 0, 0]);
    await place(page, "Conveyor_aankws", [-0.160371, 0, -0.647548]);
    await place(page, "Engine block", [-0.310371, 0.7, -0.647548], 90);
    const mass = page.getByLabel("mass_kg", { exact: true });
    await mass.fill("1");
    await mass.press("Tab");
  } else if (id.startsWith("W")) {
    const btn = page.locator('.library-row[data-scene-id="' + id + '"]');
    await btn.click();
    await expect(btn).toHaveAttribute("aria-current", "true", {
      timeout: 60000,
    });
  } else await importSceneFromLibrary(page, id);
  await page.getByRole("button", { name: "订单", exact: true }).click();
}
