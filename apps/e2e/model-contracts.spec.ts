import { openLegacyOrder } from "./legacy-order";
import { expect, test, type Page } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { openProjectFolder } from "./scene-library";

async function choose(page: Page, id: string, name: RegExp) {
  const assets = page.getByRole("region", { name: "资产库", exact: true });
  await assets.getByRole("textbox", { name: "搜索资产目录" }).fill(id);
  return assets.getByRole("button", { name }).first();
}
async function position(page: Page, values: number[]) {
  for (const [i, x] of values.entries()) {
    const field = page.getByLabel("position-" + "XYZ"[i], { exact: true });
    await field.fill(String(x));
    await field.press("Tab");
  }
}
test("selects, drags and connects ordinary GLBs by their own contract, including after reload", async ({
  page,
}) => {
  const errors: string[] = [],
    requests: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("request", (r) => requests.push(new URL(r.url()).pathname));
  await page.goto("/");
  await expect(page.locator("[data-scene-ready=true]")).toBeVisible();
  const first = await choose(page, "flat-belt-1500x626", /平带输送机/);
  await first.click();
  await expect(page.getByRole("heading", { name: /平带输送机/ })).toBeVisible();
  await expect(page.locator(".inspector")).toContainText("进料端");
  await expect(
    page.getByRole("link", { name: "下载型号契约" }),
  ).toHaveAttribute(
    "href",
    "/modles/conveyor/contracts/flat-belt-1500x626.json",
  );
  await page.screenshot({ path: "test-results/ordinary-model-contract.png" });
  expect(requests.filter((p) => p.endsWith(".glb"))).toHaveLength(0);
  await first.dragTo(page.locator("canvas").first());
  await expect(page.getByLabel("设备名称")).toHaveValue(/平带输送机/);
  await page.getByText("模型节点与类型结构", { exact: true }).click();
  await expect(page.locator(".node-list")).toContainText("flat-belt-1500x626");
  await position(page, [0, 0, 0]);
  // Frame the origin in plan view, then move the installed belt one span to the left.
  await page.getByLabel("标准视角").selectOption("top");
  await position(page, [-1.501, 0, 0]);
  const second = await choose(page, "guided-belt-1500x323", /窄幅导向/);
  const canvas = page.locator("canvas").first();
  const bounds = (await canvas.boundingBox())!;
  await second.dragTo(canvas, {
    targetPosition: { x: bounds.width / 2 + 18, y: bounds.height / 2 },
  });
  await expect(page.getByLabel("设备名称")).toHaveValue(/窄幅导向/);
  await expect(page.getByLabel("position-X", { exact: true })).toHaveValue("0");
  await page.getByRole("button", { name: "复位视角", exact: true }).click();
  await page.getByLabel("项目名称").fill("带面连接");
  await page.keyboard.press("Control+s");
  await expect(page.locator(".statusbar")).toContainText("本地项目");
  await page.reload();
  await expect(page.getByLabel("项目名称")).toHaveValue("带面连接");
  const bom = await openProjectFolder(page);
  await bom
    .getByRole("button", { name: /窄幅导向/ })
    .first()
    .click();
  await page.locator("#inspector-spatial > summary").click();
  await page.locator("#interface-end_negative_x > summary").click();
  await expect(page.locator("#interface-end_negative_x")).toContainText(
    "end_positive_x",
  );
  await page.getByLabel("标准视角").selectOption("side");
  await page.screenshot({ path: "test-results/ordinary-belt-ports.png" });
  await page.getByText("文件", { exact: true }).click();
  const pending = page.waitForEvent("download");
  await page.getByRole("button", { name: "导出项目数据", exact: true }).click();
  const project = JSON.parse(
    await readFile(await (await pending).path(), "utf8"),
  );
  expect(project.connections).toHaveLength(1);
  expect(
    project.definitions.map(
      (d: { source: { device_spec_id: string } }) => d.source.device_spec_id,
    ),
  ).toEqual([
    "model.conveyor.flat-belt-1500x626",
    "model.conveyor.guided-belt-1500x323",
  ]);
  expect(
    requests.filter((p) => p.endsWith("/default-template.json")),
  ).toHaveLength(0);
  expect(
    requests.filter((p) => p.includes("/conveyor/contracts/")),
  ).toHaveLength(2);
  expect(errors).toEqual([]);
});

test("runs a generated transfer with three ordinary catalog models and no device packages", async ({
  page,
}) => {
  test.setTimeout(130000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await expect(page.locator("[data-scene-ready=true]")).toBeVisible();
  for (const [id, name, point] of [
    ["ur10-pedestal", /UR10 六轴机械臂及底座/, [0, 0, 0]],
    ["flat-belt-1500x626", /平带输送机/, [-0.27, 0, -0.56]],
    ["stepped-bored-lathe-part", /带中心孔/, [-0.42, 0.7, -0.56]],
  ] as const) {
    const item = await choose(page, id, name);
    await item.dblclick();
    await expect(page.getByLabel("设备名称")).toHaveValue(name);
    await position(page, [...point]);
  }
  await page.getByRole("button", { name: "复位视角", exact: true }).click();
  await page.getByRole("button", { name: "订单", exact: true }).click();
  const agent = page.getByRole("region", { name: "订单与 Agent" });
  await openLegacyOrder(agent);
  await agent
    .getByLabel("生产需求")
    .fill("输送这件工件至带尾，再抓取放回原带中心");
  await agent.getByRole("button", { name: "规划并运行" }).click();
  const state = page.getByTestId("active-simulation");
  await expect(state).toContainText("running", { timeout: 35000 });
  await page.getByLabel("组合播放速度").selectOption("4");
  await expect(state).toContainText("succeeded", { timeout: 75000 });
  await expect(
    page.getByRole("status", { name: "任务交付进度" }),
  ).toContainText("已交付 1/1");
  await page.screenshot({ path: "test-results/ordinary-model-transfer.png" });
  expect(errors).toEqual([]);
});
