import { expect, test, type Page } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { assetModel } from "./asset-library";

async function fileAction(page: Page, name: string | RegExp) {
  await page.getByText("文件", { exact: true }).click();
  await page
    .getByRole("button", { name, exact: typeof name === "string" })
    .click();
}
async function sceneJSON(page: Page) {
  const file = page.waitForEvent("download");
  await fileAction(page, "导出场景 JSON");
  return JSON.parse(await readFile(await (await file).path(), "utf8"));
}

test("a new assembly, saved revision, generated copy and imported JSON survive switching", async ({
  page,
}) => {
  test.setTimeout(120000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  const library = page
    .getByRole("region", { name: "场景库" })
    .locator(".scene-library");
  await page.getByLabel("项目名称").fill("带尾取件 01");
  await (await assetModel(page, "Conveyor_aankws")).dblclick();
  await expect(page.getByLabel("设备名称")).toHaveValue(/Conveyor/);
  await fileAction(page, /保存到浏览器/);
  const row = library.getByRole("button", { name: "带尾取件 01", exact: true });
  await expect(row).toHaveCount(1);
  await expect(row).toContainText("v1");
  const speed = page.getByLabel("speed_mps", { exact: true });
  await speed.fill("0.2");
  await speed.press("Tab");
  await fileAction(page, /保存到浏览器/);
  await expect(row).toContainText("v2");
  const saved = await sceneJSON(page);
  expect(saved.format).toBe("agentic-scene/1");
  expect(saved.project.instances[0].paramOverrides.speed_mps).toBe(0.2);
  expect(saved.project.definitions[0].asset.sha256).toHaveLength(64);
  page.once("dialog", (dialog) => dialog.accept("生成带尾取件"));
  await fileAction(page, "生成场景副本");
  const copy = library.getByRole("button", { name: "生成带尾取件" });
  await expect(copy).toContainText("生成");
  await page.getByLabel("项目名称").fill("临时修改");
  await row.click();
  await page
    .getByRole("dialog", { name: "切换场景" })
    .getByRole("button", { name: "取消" })
    .click();
  await expect(page.getByLabel("项目名称")).toHaveValue("临时修改");
  await row.click();
  await page.getByRole("button", { name: "放弃修改" }).click();
  await expect(row).toHaveAttribute("aria-current", "true");
  await expect(page.getByLabel("项目名称")).toHaveValue("带尾取件 01");
  await copy.click();
  await expect(copy).toHaveAttribute("aria-current", "true");
  await page.reload();
  await expect(page.getByLabel("项目名称")).toHaveValue("生成带尾取件");
  const reloaded = await sceneJSON(page);
  expect(reloaded.sceneId).not.toBe(saved.sceneId);
  expect(reloaded.project.instances).toEqual(saved.project.instances);
  const upload = async (doc: unknown) => {
    const file = page.waitForEvent("filechooser");
    await fileAction(page, /导入项目 JSON/);
    await (
      await file
    ).setFiles({
      name: "draft.json",
      mimeType: "application/json",
      buffer: Buffer.from(JSON.stringify(doc)),
    });
  };
  const bad = structuredClone(saved);
  bad.project.definitions[0].asset.sha256 = "a".repeat(64);
  await upload(bad);
  await expect(page.locator(".toast[role=alert]")).toContainText("摘要");
  await expect(page.getByLabel("项目名称")).toHaveValue("生成带尾取件");
  await page.getByLabel("关闭提示").click();
  await upload(saved);
  await expect(library.locator(".source-badge.imported")).toHaveCount(1);
  await expect(page.getByLabel("项目名称")).toHaveValue("带尾取件 01");
  expect(errors).toEqual([]);
});

test("a delayed package cannot replace the last clicked scene", async ({
  page,
}) => {
  test.setTimeout(90000);
  await page.goto("/");
  const library = page
    .getByRole("region", { name: "场景库" })
    .locator(".scene-library");
  let release!: () => void;
  const stalled = new Promise<void>((resolve) => (release = resolve));
  await page.route(/\/scene\/S01\/.*scene\.bundle\.json/, async (route) => {
    await stalled;
    await route.continue();
  });
  const old = library.getByRole("button", { name: /^S01：/ }),
    chosen = library.getByRole("button", { name: /^S08：/ });
  await old.click();
  await expect(old).toHaveAttribute("aria-busy", "true");
  await chosen.click();
  try {
    await expect(chosen).toHaveAttribute("aria-current", "true", {
      timeout: 30000,
    });
  } finally {
    release();
  }
  await page.waitForLoadState("networkidle");
  await expect(chosen).toHaveAttribute("aria-current", "true");
  await expect(
    library.getByRole("button", { name: /导入.*整场景/ }),
  ).toHaveCount(0);
});
