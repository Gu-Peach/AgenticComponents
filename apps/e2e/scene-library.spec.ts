import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { openAssetFolder } from "./asset-library";
import { openProjectFolder } from "./scene-library";
import { typeLabels, type DeviceType } from "../src/contracts/device";

test("keeps the asset and scene trees in separate panes and exposes the categorized catalog", async ({
  page,
}) => {
  await page.goto("/");
  const assets = page.getByRole("region", { name: "资产库", exact: true });
  const scenes = page.getByRole("region", { name: "场景库", exact: true });
  await expect(assets).toBeVisible();
  await expect(scenes).toBeVisible();
  const upper = await assets.boundingBox(),
    lower = await scenes.boundingBox();
  if (!upper || !lower) throw new Error("左侧面板未显示");
  expect(upper.y + upper.height).toBeLessThanOrEqual(lower.y + 1);
  const catalog: { entries: { deviceType: DeviceType }[] } = JSON.parse(
    await readFile("public/modles/scene-models.json", "utf8"),
  );
  const counts = new Map([["全部资产", catalog.entries.length]]);
  for (const entry of catalog.entries) {
    const label = typeLabels[entry.deviceType];
    counts.set(label, (counts.get(label) ?? 0) + 1);
  }
  for (const [label, count] of counts) {
    const folder = assets.getByRole("button", { name: label, exact: true });
    await expect(folder).toHaveAttribute("aria-expanded", "false");
    await expect(folder.locator(".folder-count")).toHaveText(String(count));
  }

  const cargo = await openAssetFolder(page, "物料");
  const bottle = cargo.getByRole("button", {
    name: "带瓶盖的套标瓶",
    exact: true,
  });
  await expect(bottle).toBeVisible();
  const search = assets.getByRole("textbox", { name: "搜索资产目录" });
  await search.fill("UR10");
  await expect(
    assets.getByRole("button", { name: /UR10 六轴机械臂及底座/ }),
  ).toBeVisible();
  await expect(assets.getByRole("button", { name: /robot_UR10/ })).toHaveCount(
    1,
  );
  await expect(cargo).toBeHidden();
  await expect(scenes.getByRole("button", { name: /^S06：/ })).toBeVisible();
  await search.clear();
  await bottle.dblclick();
  await expect(page.getByLabel("设备名称")).toHaveValue("带瓶盖的套标瓶 01");
  await expect(
    scenes.getByRole("button", { name: "带瓶盖的套标瓶 01", exact: true }),
  ).toBeVisible();
});

test("drags a catalog GLB onto the floor and restores the model after saving", async ({
  page,
}) => {
  const models: string[] = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (path.startsWith("/modles/") && path.endsWith(".glb")) models.push(path);
  });
  await page.goto("/");
  const assets = page.getByRole("region", { name: "资产库", exact: true });
  const search = assets.getByRole("textbox", { name: "搜索资产目录" });
  await search.fill("S03.C1");
  await expect(
    assets.getByRole("button", { name: /平带输送机/ }),
  ).toBeVisible();
  await search.fill("kuka-kmp-200");
  const name = "KMP 200 移动运输平台";
  const row = assets.getByRole("button", { name, exact: true });
  await row.click();
  await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
  expect(models).toEqual([]);
  const canvas = page.locator("canvas");
  await expect(page.locator("[data-scene-ready]")).toHaveAttribute(
    "data-scene-ready",
    "true",
  );
  const rect = (await canvas.boundingBox())!;
  await row.dragTo(canvas, {
    targetPosition: { x: rect.width * 0.55, y: rect.height * 0.62 },
  });
  await expect(page.getByLabel("设备名称")).toHaveValue(name + " 01");
  await page.getByText("模型节点与类型结构", { exact: true }).click();
  await expect(page.locator(".node-list")).toContainText("kuka-kmp-200");
  expect(models).toEqual(["/modles/agv/kuka-kmp-200.glb"]);
  await search.clear();
  await openAssetFolder(page, "AGV 运输车");
  await page.screenshot({ path: "test-results/asset-library-models.png" });
  const position = await Promise.all(
    ["X", "Y", "Z"].map((axis) =>
      page
        .getByLabel("position-" + axis, { exact: true })
        .inputValue()
        .then(Number),
    ),
  );
  expect(position[1]).toBe(0);
  expect(position).not.toEqual([-3, 0, -2]); // Default button placement of the first instance.
  await page.getByText("文件", { exact: true }).click();
  await page.getByRole("button", { name: /保存到浏览器/ }).click();
  await expect(page.locator(".statusbar")).toContainText("本地项目");
  await page.reload();
  await (
    await openProjectFolder(page)
  )
    .getByRole("button", { name: name + " 01", exact: true })
    .click();
  await page.getByText("模型节点与类型结构", { exact: true }).click();
  await expect(page.locator(".node-list")).toContainText("kuka-kmp-200");
  expect(models).toHaveLength(1);
});

test("browses and searches scene folders in the asset tree before importing a scene", async ({
  page,
}) => {
  const sceneModels: string[] = [];
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (url.pathname.startsWith("/scene/") && url.pathname.endsWith(".glb"))
      sceneModels.push(url.pathname);
  });
  await page.goto("/");
  const library = page.getByRole("region", { name: "场景库" });
  const warehouseName = "S06：四件分层入库后按订单出库";
  const warehouse = library.getByRole("button", {
    name: warehouseName,
    exact: true,
  });
  const welding = library.getByRole("button", {
    name: "S08：人工搬运与转台分度焊接",
    exact: true,
  });
  const importWarehouse = library.getByRole("button", {
    name: "导入 S06 整场景",
    exact: true,
  });

  await expect(page.getByRole("tab")).toHaveCount(2);
  await expect(
    page.getByRole("tab", { name: "资产", exact: true }),
  ).toHaveCount(0);
  await expect(page.getByRole("tab", { name: /终端/ })).toBeVisible();
  await expect(warehouse).toHaveAttribute("aria-expanded", "false");
  await expect(importWarehouse).toBeHidden();
  await warehouse.click();
  await expect(library).toContainText("STORE");
  await welding.click();
  await expect(welding).toHaveAttribute("aria-expanded", "true");
  await expect(warehouse).toHaveAttribute("aria-expanded", "true");
  await warehouse.click();
  await expect(welding).toHaveAttribute("aria-expanded", "true");

  const search = library.getByRole("textbox", { name: "搜索场景" });
  await search.fill("STORE");
  await expect(welding).toBeHidden();
  await expect(warehouse).toBeVisible();
  await expect(library).toContainText("STORE");
  await search.clear();
  await expect(welding).toHaveAttribute("aria-expanded", "true");
  await expect(warehouse).toHaveAttribute("aria-expanded", "false");

  await warehouse.click();
  expect(sceneModels).toEqual([]);
  await expect(
    page.getByRole("tab", { name: "PLC", exact: true }),
  ).toHaveAttribute("aria-selected", "true");
  await importWarehouse.click();
  await expect(
    page.getByRole("tab", { name: "PLC", exact: true }),
  ).toHaveAttribute("aria-selected", "true");
  const projectScene = page.getByRole("button", {
    name: warehouseName + " · 场景",
    exact: true,
  });
  await expect(projectScene).toHaveAttribute("aria-expanded", "false");
  await library
    .getByRole("button", { name: "可导入场景", exact: true })
    .click();
  await projectScene.click();
  await expect(projectScene).toHaveAttribute("aria-expanded", "true");
  const rack = library.getByRole("button", { name: "选择 STORE", exact: true });
  await rack.click();
  await expect(rack).toHaveAttribute("aria-pressed", "true");
  await library
    .getByRole("button", { name: "隐藏 STORE", exact: true })
    .click();
  await expect(
    library.getByRole("button", { name: "显示 STORE", exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("region", { name: "场景运行" })).toContainText(
    "场景运行",
  );
  await page.getByText("文件", { exact: true }).click();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "导出项目数据", exact: true }).click();
  const saved = JSON.parse(
    await readFile(await (await download).path(), "utf8"),
  );
  expect(saved.scenePackages[0].hiddenDeviceIds).toContain("STORE");
  await library
    .getByRole("button", { name: "显示 STORE", exact: true })
    .click();
  await projectScene.click();
  await expect(rack).toBeHidden();
});
