import type { Page } from "@playwright/test";

export async function openAssetFolder(page: Page, name = "全部资产") {
  await page.getByRole("tab", { name: "资产", exact: true }).click();
  const assets = page.getByRole("region", { name: "资产库", exact: true });
  const folder = assets
    .getByRole("button", { name, exact: true })
    .and(assets.locator("[aria-expanded]"));
  if ((await folder.getAttribute("aria-expanded")) !== "true")
    await folder.click();
  return assets.getByRole("group", { name: name + "列表", exact: true });
}

export async function assetModel(page: Page, name: string) {
  const packages = await openAssetFolder(page, "独立设备包");
  return packages.getByRole("button", { name });
}
