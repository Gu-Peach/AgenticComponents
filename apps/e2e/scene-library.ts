import { expect, type Page } from "@playwright/test";
export async function importSceneFromLibrary(page: Page, sceneId: string) {
  const library = page
    .getByRole("region", { name: "场景库" })
    .locator(".scene-library");
  const row = library.getByRole("button", {
    name: new RegExp("^" + sceneId + "："),
  });
  await row.click();
  const discard = page.getByRole("button", { name: "放弃修改", exact: true });
  if (await discard.isVisible()) await discard.click();
  await expect(row).toHaveAttribute("aria-busy", "false", { timeout: 50000 });
}
export async function openProjectFolder(page: Page) {
  await page.getByRole("tab", { name: "场景 BOM", exact: true }).click();
  const project = page.getByRole("region", { name: "当前项目", exact: true });
  await expect(project).toBeVisible();
  const folder = project.locator(".project-folder-toggle").first();
  if (
    (await folder.count()) &&
    (await folder.getAttribute("aria-expanded")) === "false"
  )
    await folder.click();
  return project;
}
