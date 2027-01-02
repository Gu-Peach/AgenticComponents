import { expect, type Locator } from "@playwright/test";

/** The original 017 regression suite is always local. Never charge an assistant provider. */
export async function openLegacyOrder(panel: Locator) {
  const order = panel.getByRole("button", { name: "工单", exact: true });
  const input = panel.getByLabel("生产需求", { exact: true });
  await expect(order.or(input)).toBeVisible({ timeout: 20000 });
  if (await order.isVisible()) await order.click();
  await expect(input).toBeVisible();
}
