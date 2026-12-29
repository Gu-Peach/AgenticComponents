import { expect, test } from "@playwright/test";
import { importSceneFromLibrary } from "./scene-library";

test("matches all four rotations to exact ST states and walks back to DSL source", async ({
  page,
}) => {
  test.setTimeout(95000);
  await page.goto("/");
  await importSceneFromLibrary(page, "S08");
  await page.getByRole("tab", { name: "行为控制树" }).click();
  const tree = page.getByRole("region", { name: "程序结构" });
  await expect(tree).toContainText("7 个节点 · 25 个状态", { timeout: 20000 });
  await expect(tree).toContainText("OpenPLC · S08-O");
  await tree.locator('[data-dsl-id="index_to_robot"]').click();
  await expect(tree).toContainText("angleDeg[4] = 180°");
  if (process.env.AC_EVIDENCE)
    await page.screenshot({ path: ".agentic/evidence/tree-S08.png" });
  await page.getByRole("tab", { name: "PLC ST 树" }).click();
  await expect(tree.locator('[data-state="4"]')).toHaveAttribute(
    "data-current",
    "true",
  );
  for (const state of [4, 10, 16, 22]) {
    await tree.locator('[data-state="' + state + '"]').click();
    await expect(tree).toContainText("angleDeg[" + state + "] = 180°");
  }
  await tree.locator('[data-state="6"]').click();
  await expect(tree).toContainText("angleDeg[6] = 0°");
  if (process.env.AC_EVIDENCE)
    await page.screenshot({ path: ".agentic/evidence/st-S08.png" });
  await tree.getByRole("button", { name: /process.py · 第 17 行/ }).click();
  await expect(
    page.getByRole("dialog").locator("[aria-current=true]"),
  ).toContainText("index_to_operator");
  await page.getByLabel("关闭脚本").click();
  await tree.getByRole("button", { name: "语句结构" }).click();
  await expect(tree.getByText(/PROGRAM ACMain/).first()).toBeVisible();
  await page.getByRole("tab", { name: "三维", exact: true }).click();
  await expect(tree).toBeHidden();
});
