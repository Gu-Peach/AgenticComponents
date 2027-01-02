import { openLegacyOrder } from "./legacy-order";
import { expect, test, type Page } from "@playwright/test";
import { assetModel } from "./asset-library";
import { importSceneFromLibrary, openProjectFolder } from "./scene-library";

async function place(page: Page, name: string, position: number[], yaw = 0) {
  const item = await assetModel(page, name);
  await item.scrollIntoViewIfNeeded();
  await item.dragTo(page.locator("canvas").first());
  await expect(page.getByLabel("设备名称")).toHaveValue(new RegExp(name));
  for (const [i, n] of position.entries()) {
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
test("builds a physical workcell and executes only the job's verified DSL", async ({
  page,
}) => {
  test.setTimeout(220000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await expect(page.locator("[data-scene-ready=true]")).toBeVisible();
  await place(page, "robot_UR10", [0, 0, 0]);
  await place(page, "Conveyor_aankws", [-0.160371, 0, -0.647548]);
  await place(page, "Engine block", [-0.310371, 0.7, -0.647548], 90);
  const mass = page.getByLabel("mass_kg", { exact: true });
  await mass.fill("1");
  await mass.press("Tab");
  await page.getByLabel("项目名称").fill("缸体输送与取放");
  await page.keyboard.press("Control+s");
  await expect(page.locator(".statusbar")).toContainText("本地项目");
  await page.reload();
  await expect(page.getByLabel("项目名称")).toHaveValue("缸体输送与取放");
  await page.getByRole("button", { name: "订单", exact: true }).click();
  const agent = page.getByRole("region", { name: "订单与 Agent" });
  await openLegacyOrder(agent);
  await agent.getByRole("button", { name: "仅规划", exact: true }).click();
  await expect(agent).toContainText("规划完成", { timeout: 25000 });
  await expect(agent).toContainText("4 个落点");
  await agent.getByRole("button", { name: "生成并运行" }).click();
  await expect(page.getByTestId("active-simulation")).toContainText("running", {
    timeout: 30000,
  });
  await page.getByLabel("组合播放速度").selectOption("4");
  await page.getByLabel("暂停场景", { exact: true }).click();
  await expect(page.getByTestId("active-simulation")).toContainText("paused");
  await page.getByLabel("继续场景", { exact: true }).click();
  await expect(page.getByTestId("active-simulation")).toContainText(
    "succeeded",
    { timeout: 115000 },
  );
  const bom = await openProjectFolder(page);
  await bom.getByRole("button", { name: /生成工艺/ }).click();
  await expect(page.getByRole("dialog")).toContainText("transport_to_exit");
  await expect(page.getByRole("dialog")).toContainText("pick_and_place");
  await page.getByLabel("关闭脚本").click();
  await page.getByRole("button", { name: "重置场景", exact: true }).click();
  await page.keyboard.press("Control+s");
  await expect(page.locator(".library-row[aria-current=true]")).toContainText(
    "v2",
  );
  await page.reload();
  const restored = await openProjectFolder(page);
  await restored.getByRole("button", { name: /生成版本/ }).click();
  await expect(page.getByRole("dialog")).toContainText("pick_and_place");
  await page.getByLabel("关闭脚本").click();
  await page.getByRole("tab", { name: "PLC ST 树" }).click();
  await expect(page.getByRole("region", { name: "程序结构" })).toContainText(
    "3 个状态",
  );
  expect(errors).toEqual([]);
});
test("a generated welding program drives the original scene and can be stopped", async ({
  page,
}) => {
  test.setTimeout(160000);
  await page.goto("/");
  await importSceneFromLibrary(page, "S08");
  await page.getByRole("button", { name: "订单", exact: true }).click();
  const agent = page.getByRole("region", { name: "订单与 Agent" });
  await openLegacyOrder(agent);
  await agent
    .getByLabel("生产需求")
    .fill("将1件工件上料并在分度转台完成焊接后卸料");
  await agent.getByRole("button", { name: "规划并运行" }).click();
  const state = page.getByTestId("active-simulation");
  await expect(state).toContainText("running", { timeout: 40000 });
  const controls = page.getByRole("group", { name: "场景播放控制" });
  await controls.getByLabel("暂停场景").click();
  const bom = await openProjectFolder(page);
  await bom.getByRole("button", { name: /生成工艺/ }).click();
  await expect(page.getByRole("dialog")).toContainText("op_");
  await page.getByLabel("关闭脚本").click();
  await page.getByRole("tab", { name: "行为控制树" }).click();
  const tree = page.getByRole("region", { name: "程序结构" });
  const turns = tree.locator('[data-dsl-id$="rotate_to_station"]');
  await expect(turns).toHaveCount(2);
  await turns.last().click();
  await expect(tree.getByRole("button", { name: /s04 ·/ })).toBeVisible();
  await tree.getByRole("button", { name: /s04 ·/ }).click();
  await expect(page.getByLabel("工艺图例")).toBeVisible();
  await controls.getByLabel("场景播放速度").fill("2");
  await controls.getByLabel("场景播放速度").press("Enter");
  await controls.getByLabel("继续场景").click();
  // Wait until the workpiece is retained on the table. A human holding it is not a confirmed stop.
  await expect(state).toContainText(/rotate_to_station|process_material/, {
    timeout: 60000,
  });
  await controls.getByLabel("停止场景").click();
  await expect(state).toContainText("cancelled", { timeout: 30000 });
  await controls.getByLabel("重置整场仿真").click();
  await expect(state).toHaveCount(0);
  await expect(page.locator("[data-run]")).toHaveCount(0);
  await expect(page.locator(".statusbar")).toContainText("有未保存修改");
  await bom.getByRole("button", { name: /已有工艺/ }).click();
  await expect(page.getByRole("dialog")).toContainText("M04");
});
