import { openAssetFolder } from "./asset-library";
import { test, expect, type Page } from "@playwright/test";
import { readFile } from "node:fs/promises";
import type { ProjectDocument } from "../src/contracts/device";
import earlyProfiles from "../tests/fixtures/legacy-workcell-early-profiles.json";
import { expectOnlyFloor, installViewportProbe } from "./viewport-probe";

async function reopenLegacySave(page: Page, armOnly = false) {
  const legacy: ProjectDocument = JSON.parse(
    await readFile("tests/fixtures/legacy-workcell.json", "utf8"),
  );
  const arm = legacy.definitions.find(
    (d) => d.specId === "template.robot_arm",
  )!;
  Object.assign(arm, earlyProfiles["template.robot_arm"]);
  if (armOnly) {
    legacy.name = "未命名项目";
    legacy.plc = "";
    legacy.definitions = [arm];
    legacy.instances = legacy.instances.filter((i) => i.specId === arm.specId);
  }
  await page.evaluate(
    (old) =>
      new Promise<void>((resolve, reject) => {
        const request = indexedDB.open("agentic-workbench");
        request.onerror = () => reject(request.error);
        request.onsuccess = () => {
          const db = request.result;
          const tx = db.transaction(["project", "versions"], "readwrite");
          tx.oncomplete = () => {
            db.close();
            resolve();
          };
          tx.onabort = () => {
            db.close();
            reject(tx.error);
          };
          const store = tx.objectStore("project");
          const pointer = store.get("currentVersion");
          pointer.onsuccess = () => {
            const ptr = pointer.result;
            const current = ptr
              ? tx.objectStore("versions").get([ptr.sceneId, ptr.revision])
              : store.get("current");
            current.onsuccess = () => {
              store.delete("currentVersion");
              const saved = ptr ? current.result?.project : current.result;
              store.put(
                {
                  ...old,
                  ...saved,
                  id: old.id,
                  name: old.name,
                  plc: old.plc,
                  definitions: [
                    ...old.definitions,
                    ...(saved?.definitions ?? []),
                  ],
                  instances: [...old.instances, ...(saved?.instances ?? [])],
                },
                "current",
              );
            };
          };
        };
      }),
    legacy,
  );

  await page.reload();
}

test("an old arm-only draft opens with just the grid and available scenes", async ({
  page,
}) => {
  await installViewportProbe(page);
  await page.goto("/");
  await expect(page.getByLabel("项目名称")).toHaveValue("");
  await reopenLegacySave(page, true);
  await expect(page.locator(".statusbar")).toContainText("0 个实例");
  await expect(page.getByLabel("项目名称")).toHaveValue("");
  await expect(page.locator(".active-bom .bom-member")).toHaveCount(0);
  await expect(page.locator(".viewport-title")).toHaveCount(0);
  await expect(page.getByText("可导入场景", { exact: true })).toBeVisible();
  await expectOnlyFloor(page);
  await page.screenshot({ path: "test-results/legacy-arm-cleaned.png" });
});

test("restores a saved forklift from the retired workstation and starts the next project empty", async ({
  page,
}) => {
  await page.goto("/");
  await (
    await openAssetFolder(page, "AGV 运输车")
  )
    .getByRole("button", { name: "叉车搬运车", exact: true })
    .dblclick();
  await page.getByLabel("设备名称").fill("叉车搬运车 09");
  await page.keyboard.press("Control+s");
  await expect(page.locator(".statusbar")).toContainText("本地项目");
  await reopenLegacySave(page);
  await expect(page.locator(".statusbar")).toContainText("1 个实例");
  await page.getByRole("tab", { name: "场景 BOM" }).click();
  await expect(page.locator(".bom-member")).toHaveCount(1);
  await expect(
    page
      .getByRole("region", { name: "当前项目", exact: true })
      .getByRole("button", { name: "叉车搬运车 09", exact: true }),
  ).toBeVisible();
  await expect(page.getByLabel("设备名称")).toHaveValue("叉车搬运车 09");
  await expect(page.getByLabel("PLC 程序")).toHaveValue("");
  await expect(page.getByText("柔性搬运工作站", { exact: true })).toHaveCount(
    0,
  );
  await expect(
    page.getByRole("button", { name: "项目定义", exact: true }),
  ).toHaveCount(0);
  await page.getByText("模型节点与类型结构", { exact: true }).click();
  await expect(page.locator(".node-list")).toContainText("forklift-resource");

  await page.getByText("文件", { exact: true }).click();
  await page.getByRole("button", { name: "新建项目", exact: true }).click();
  await expect(page.locator(".statusbar")).toContainText("0 个实例");
  await expect(page.getByLabel("设备名称")).toHaveCount(0);
  await expect(page.locator(".active-bom .bom-member")).toHaveCount(0);
  await expect(page.locator(".viewport-title")).toHaveCount(0);
});
test("selection, parameters, preview, docking and persistence", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await (
    await openAssetFolder(page, "传送带")
  )
    .getByRole("button", { name: "平带输送机 · 1500 × 626 mm", exact: true })
    .dblclick();
  await page.getByLabel("选择设备行为").selectOption("start_conveying");
  const preview = page.getByRole("button", { name: "单动作预览不可用" });
  await expect(preview).toBeVisible();
  await expect(preview).toBeDisabled();
  await expect(page.getByText("接触式输送实验", { exact: true })).toBeVisible();
  await expect(page.locator("canvas")).toBeVisible();
  await page.getByLabel("capacity", { exact: true }).fill("0");
  await page.getByLabel("capacity", { exact: true }).press("Tab");
  await expect(page.locator(".error-banner")).toContainText("超出范围");
  await page.getByLabel("capacity", { exact: true }).fill("5");
  await page.getByLabel("capacity", { exact: true }).press("Tab");
  await expect(page.locator(".error-banner")).toHaveCount(0);
  await page.getByLabel("演示模式").check();
  await page.getByRole("button", { name: "启动演示预览" }).click();
  await expect(page.locator(".statusbar")).toContainText("running");
  await page.getByRole("button", { name: "暂停预览", exact: true }).click();
  await expect(page.locator(".statusbar")).toContainText("paused");
  await expect(page.getByLabel("capacity", { exact: true })).toBeDisabled();
  await page.getByRole("tab", { name: "PLC", exact: true }).click();
  await page.getByRole("tab", { name: /终端/ }).click();
  await expect(page.locator(".statusbar")).toContainText("paused");
  await page.getByRole("button", { name: "停止预览", exact: true }).click();
  await expect(page.locator(".statusbar")).toContainText("cancelled");
  await page.getByLabel("应用命令").fill("save");
  await page.getByLabel("应用命令").press("Enter");
  await expect(page.locator(".statusbar")).toContainText("本地项目");
  await page.reload();
  await expect(page.getByLabel("capacity", { exact: true })).toHaveValue("5");
  await page.getByRole("tab", { name: /终端/ }).click();
  await expect(page.getByLabel("设备名称")).toHaveValue(
    "平带输送机 · 1500 × 626 mm 01",
  );
  expect(errors).toEqual([]);
});
test("asset insertion, old spec import, project export and responsive shell", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.locator(".statusbar")).toContainText("0 个实例");
  await expect(
    page.getByRole("button", { name: "项目定义", exact: true }),
  ).toHaveCount(0);
  await expect(page.getByText("柔性搬运工作站", { exact: true })).toHaveCount(
    0,
  );
  await expect(page.locator("canvas")).toBeVisible();
  await expect(page.locator(".scene-label")).toHaveCount(0);
  await expect(page.locator("[data-scene-ready]")).toHaveAttribute(
    "data-scene-ready",
    "true",
  );
  await expect(
    page.getByText("示意资产 · 非物理仿真", { exact: true }),
  ).toHaveCount(0);
  await page.screenshot({ path: "test-results/workbench-1440.png" });
  await (
    await openAssetFolder(page, "机械臂")
  )
    .getByRole("button", { name: "通用六轴机械臂 V4", exact: true })
    .click();
  await page.getByRole("button", { name: "添加到现场" }).click();
  await expect(page.locator(".statusbar")).toContainText("1 个实例");
  await expect(page.getByLabel("设备名称")).toHaveValue("通用六轴机械臂 V4 01");
  await page.getByLabel("项目名称").fill("装配验证线");
  await expect(page.locator(".viewport-title")).toContainText("装配验证线");
  await page.getByRole("tab", { name: "场景 BOM" }).click();
  await expect(
    page.getByRole("button", { name: "装配验证线", exact: true }),
  ).toBeVisible();
  await page.getByRole("tab", { name: "资产", exact: true }).click();
  await page.getByLabel("导入已有样例").selectOption("robot_arm_1");
  const definitions = await openAssetFolder(page, "项目定义");
  await expect(definitions.locator("button[aria-pressed]")).toHaveCount(1);
  await expect(
    page.getByRole("tab", { name: "PLC", exact: true }),
  ).toHaveAttribute("aria-selected", "true");
  await page.getByLabel("PLC 程序").fill("PROGRAM Main\nEND_PROGRAM");
  await page.getByText("文件", { exact: true }).click();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "导出项目数据", exact: true }).click();
  expect((await download).suggestedFilename()).toContain(".json");
  await page.setViewportSize({ width: 1280, height: 720 });
  await expect(page.locator("canvas")).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({ path: "test-results/workbench-1280.png" });
});
function triangleGlb() {
  const bin = Buffer.from(new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0]).buffer);
  const source = Buffer.from(
    JSON.stringify({
      asset: { version: "2.0" },
      scene: 0,
      scenes: [{ nodes: [0] }],
      nodes: [{ name: "PreviewTestNode", mesh: 0 }],
      meshes: [{ primitives: [{ attributes: { POSITION: 0 } }] }],
      buffers: [{ byteLength: bin.length }],
      bufferViews: [{ buffer: 0, byteOffset: 0, byteLength: bin.length }],
      accessors: [
        {
          bufferView: 0,
          componentType: 5126,
          count: 3,
          type: "VEC3",
          min: [0, 0, 0],
          max: [1, 1, 0],
        },
      ],
    }),
  );
  const json = Buffer.concat([
    source,
    Buffer.alloc((4 - (source.length % 4)) % 4, 32),
  ]);
  const out = Buffer.alloc(12 + 8 + json.length + 8 + bin.length);
  out.writeUInt32LE(0x46546c67, 0);
  out.writeUInt32LE(2, 4);
  out.writeUInt32LE(out.length, 8);
  out.writeUInt32LE(json.length, 12);
  out.writeUInt32LE(0x4e4f534a, 16);
  json.copy(out, 20);
  out.writeUInt32LE(bin.length, 20 + json.length);
  out.writeUInt32LE(0x004e4942, 24 + json.length);
  bin.copy(out, 28 + json.length);
  return out;
}
test("GLB import survives local save and reload, invalid imports leave scene intact", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await installViewportProbe(page);
  await page.goto("/");
  await page.getByLabel("导入已有样例").selectOption("robot_arm_1");
  await page.getByRole("button", { name: "添加到现场", exact: true }).click();
  await expect(page.getByLabel("设备名称")).toHaveValue("Fanuc 机械臂 1 01");
  await expect(page.getByText("待关联 GLB", { exact: true })).toBeVisible();
  await expectOnlyFloor(page);
  await page.getByText("文件", { exact: true }).click();
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "为选中设备关联 GLB" }).click();
  await (
    await chooser
  ).setFiles({
    name: "fixture.glb",
    mimeType: "model/gltf-binary",
    buffer: triangleGlb(),
  });
  await page.getByText("模型节点与类型结构", { exact: true }).click();
  await expect(page.locator(".node-list")).toContainText("PreviewTestNode");
  await page.getByText("文件", { exact: true }).click();
  await page.getByRole("button", { name: /保存到浏览器/ }).click();
  await expect(page.locator(".statusbar")).toContainText("本地项目");
  await page.reload();
  await page.getByText("模型节点与类型结构", { exact: true }).click();
  await expect(page.locator(".node-list")).toContainText("PreviewTestNode");
  await page.getByText("文件", { exact: true }).click();
  const bad = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "导入项目 JSON" }).click();
  await (
    await bad
  ).setFiles({
    name: "invalid.json",
    mimeType: "application/json",
    buffer: Buffer.from('{"version":999}'),
  });
  await expect(page.locator(".toast")).toBeVisible();
  await expect(page.locator(".statusbar")).toContainText("1 个实例");
  expect(errors).toEqual([]);
});
