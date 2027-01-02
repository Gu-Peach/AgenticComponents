import { openLegacyOrder } from "./legacy-order";
import { expect, test, type Page } from "@playwright/test";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { openProjectFolder } from "./scene-library";

async function menu(page: Page, button: RegExp) {
  await page.getByText("文件", { exact: true }).click();
  await page.getByRole("button", { name: button }).click();
}
test("all five unprogrammed workcell files load and replan in a new browser storage partition", async ({
  browser,
  page,
  baseURL,
}) => {
  test.setTimeout(460000);
  const layouts = ["W01", "W02", "W03", "W04", "W05"];
  const counts = [4, 5, 9, 8, 9];
  const documents: Buffer[] = [];
  await page.goto("/");
  for (const id of layouts) {
    const row = page.locator('.library-row[data-scene-id="' + id + '"]');
    await row.click();
    await expect(row).toHaveAttribute("aria-current", "true", {
      timeout: 45000,
    });
    const download = page.waitForEvent("download");
    await menu(page, /导出场景 JSON/);
    const bytes = await readFile(await (await download).path());
    const doc = JSON.parse(bytes.toString());
    expect(doc.format).toBe("agentic-scene/1");
    expect(doc.sceneId).toBe(id);
    expect(doc.artifacts).toEqual([]);
    expect(doc.sampleOrder.instruction).toBeTruthy();
    expect(doc.coordinate_system.length_unit).toBe("m");
    if (id === "W01") expect(doc.project.instances).toHaveLength(4);
    else
      expect(
        doc.project.scenePackages[0].bundle.source_hashes["process.py"],
      ).toBeUndefined();
    documents.push(bytes);
  }
  await page.close();
  const other = await browser.newPage({ baseURL });
  try {
    await other.goto("/");
    await expect(other.getByLabel("项目名称")).toBeVisible();
    for (const [index, id] of layouts.entries()) {
      const file = other.waitForEvent("filechooser");
      await menu(other, /导入项目 JSON/);
      await (
        await file
      ).setFiles({
        name: id + ".scene.json",
        mimeType: "application/json",
        buffer: documents[index],
      });
      const imported = other.locator(
        '.library-row[aria-current="true"] .source-badge.imported',
      );
      await expect(
        other.locator(".library-row .source-badge.imported"),
      ).toHaveCount(index + 1, { timeout: 30000 });
      await expect(imported).toHaveCount(1);
      const bom = await openProjectFolder(other);
      await expect(bom.locator("[data-member]")).toHaveCount(counts[index]);
      await other
        .getByRole("banner")
        .getByRole("button", { name: "订单", exact: true })
        .click();
      const panel = other.getByRole("region", { name: "订单与 Agent" });
      await openLegacyOrder(panel);
      await expect(panel.getByLabel("生产需求")).toHaveValue(
        JSON.parse(documents[index].toString()).sampleOrder.instruction,
      );
      await panel.getByRole("button", { name: "仅规划", exact: true }).click();
      await expect(panel).toContainText("规划完成", { timeout: 45000 });
      if (process.env.AC_EVIDENCE) {
        await mkdir(".agentic/evidence/scenes", { recursive: true });
        await writeFile(
          ".agentic/evidence/scenes/" + id + ".scene.json",
          documents[index],
        );
      }
    }
  } finally {
    await other.close();
  }
});
