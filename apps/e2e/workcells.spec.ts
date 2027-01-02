import { openLegacyOrder } from "./legacy-order";
import { test, expect } from "@playwright/test";
import { mkdir, writeFile, readFile } from "node:fs/promises";
import { installViewportProbe, expectVisiblePackage } from "./viewport-probe";

for (const [id, count] of [
  ["W01", 1],
  ["W02", 3],
  ["W03", 3],
  ["W04", 4],
  ["W05", 24],
] as const) {
  test(
    id + " · build, plan, generate, verify sources and physically deliver",
    async ({ page }) => {
      test.setTimeout(2400000);
      const errors: string[] = [];
      page.on("pageerror", (error) => errors.push(error.message));
      await installViewportProbe(page);
      await page.setViewportSize({ width: 1440, height: 900 });
      await page.goto("/");
      const button = page.locator('.library-row[data-scene-id="' + id + '"]');
      await button.click();
      await expect(button).toHaveAttribute("aria-current", "true", {
        timeout: 30000,
      });
      await expect(page.getByRole("tab", { name: "场景 BOM" })).toHaveAttribute(
        "aria-selected",
        "true",
      );
      const panel = page.getByRole("region", { name: "订单与 Agent" });
      await openLegacyOrder(panel);
      await expect(panel).toBeVisible();
      if (id !== "W01") await expectVisiblePackage(page);
      else {
        const bom = page.getByRole("region", { name: "当前项目" });
        await expect(bom.locator("[data-member]")).toHaveCount(4);
        await expect(page.locator("[data-scene-ready=true]")).toBeVisible();
        await page.getByLabel("复位视角").click();
      }
      const capture = async (stage: string) => {
        if (process.env.AC_EVIDENCE)
          await page.screenshot({
            path: ".agentic/evidence/" + id + "-" + stage + ".png",
            animations: "disabled",
          });
      };
      await capture("assembly");
      await panel.getByRole("button", { name: "仅规划", exact: true }).click();
      await expect(panel).toContainText("规划完成", { timeout: 45000 });
      await expect(page.locator("[data-point-ids]").first()).toBeAttached({
        timeout: 25000,
      });
      await page.getByRole("button", { name: "透视", exact: true }).click();
      await capture("plan");
      const output = page.waitForResponse(
        (r) => r.url().endsWith("/artifacts/result") && r.status() === 200,
        { timeout: 45000 },
      );
      await panel.getByRole("button", { name: "生成并运行" }).click();
      const result = await (await output).json();
      expect(result.status, JSON.stringify(result.error)).toBe("ready");
      expect(result.program.hash).toEqual(result.compiled.hash);
      const state = page.getByTestId("active-simulation");
      await expect(state).toContainText("running", { timeout: 50000 });
      if (id === "W01") await page.getByLabel("组合播放速度").selectOption("4");
      else {
        const speed = page
          .getByRole("group", { name: "场景播放控制" })
          .getByLabel("场景播放速度");
        await speed.fill("4");
        await speed.press("Enter");
      }
      await page.getByRole("tab", { name: /终端/ }).click();
      await capture("running");
      await expect(state).toContainText(/succeeded|attention_required|failed/, {
        timeout: 2130000,
      });
      await expect(state).toContainText("succeeded");
      const progress = page.getByRole("status", { name: "任务交付进度" });
      await expect(progress).toContainText("任务通过");
      await expect(progress).toContainText("已交付 " + count + "/" + count);
      await capture("accepted");
      const exportLog = page.waitForEvent("download");
      await page.getByLabel("导出日志").click();
      const records = (await readFile(await (await exportLog).path(), "utf8"))
        .split("\n")
        .filter((t) => t.startsWith("{"))
        .map((t) => JSON.parse(t));
      const session = records.filter(
        (e) => e.programHash === result.program.hash,
      );
      expect(session.filter((e) => e.type === "delivery")).toHaveLength(count);
      expect(
        session.some((e) => e.type === "accept" && e.level === "info"),
      ).toBeTruthy();
      if (process.env.AC_EVIDENCE) {
        await mkdir(".agentic/evidence", { recursive: true });
        await writeFile(
          ".agentic/evidence/" + id + "-web.json",
          JSON.stringify(
            {
              jobId: result.jobId,
              source: result.program.hash,
              plan: result.points.candidate_sha256,
              deliveries: count,
              events: session.length,
              last: session.at(-1),
              errors,
            },
            null,
            2,
          ),
        );
      }
      expect(errors).toEqual([]);
    },
  );
}
