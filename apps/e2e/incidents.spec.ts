import { build } from "esbuild";
import { test, expect } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { importSceneFromLibrary } from "./scene-library";
import type { RunLog } from "../src/services/runtimeJournal";

type Evidence = RunLog & {
  resources: string[];
  latency: number;
  rate: number;
  delay: number;
  explanationMs: number;
  terminal: number[];
  created: number;
  wallMs: number;
  full: boolean;
};
declare global {
  interface Window {
    simulate: (
      failure: boolean,
      full: boolean,
      delay?: number,
    ) => Promise<Evidence>;
  }
}
test("T1 timeout reaches the real workspace and fullscreen before welding, recovery gets a new run", async ({
  page,
}) => {
  const live = process.env.AC_LIVE_LATENCY === "1";
  test.setTimeout(live ? 21600000 : 300000);
  const pack = await build({
    entryPoints: ["e2e/fixtures/incident-harness.tsx"],
    alias: { "next/dynamic": resolve("e2e/fixtures/lazy.ts") },
    bundle: true,
    external: ["node:*"],
    platform: "browser",
    format: "esm",
    write: false,
    jsx: "automatic",
    define: {
      "process.env": "{}",
      "process.env.NODE_ENV": JSON.stringify("production"),
    },
    outdir: ".agentic/incident",
    logLevel: "silent",
  });
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.stack || e.message));
  const files = pack.outputFiles;
  await page.route("**/incident.html", (route) =>
    route.fulfill({
      contentType: "text/html",
      body: '<!doctype html><html lang="zh-CN" data-theme="dark"><head><meta charset="utf-8"><link rel="stylesheet" href="/incident.css"></head><body><div id="rt"></div><script type="module" src="/incident.js"></script></body></html>',
    }),
  );
  for (const ext of ["js", "css"])
    await page.route("**/incident." + ext, (route) =>
      route.fulfill({
        contentType: ext === "js" ? "application/javascript" : "text/css",
        body: files.find((f) => f.path.endsWith("." + ext))!.text,
      }),
    );
  if (live) {
    await page.setViewportSize({ width: 1280, height: 720 });
    await page.route("**/diagnosis-fixture?*", async (route) => {
      const ms = Number(new URL(route.request().url()).searchParams.get("ms"));
      await new Promise((done) => setTimeout(done, ms));
      await route.fulfill({ body: "延迟分析完成" });
    });
  }
  await page.goto("/incident.html");
  await expect.poll(() => errors).toEqual([]);
  await importSceneFromLibrary(page, "S08");
  if (live) {
    await mkdir(".agentic/evidence", { recursive: true });
    const groups: {
      delay: number;
      rows: Omit<Evidence, "events">[];
      p95?: number;
      sampleCount?: number;
    }[] = [];
    const pair = process.env.AC_LIVE_PAIR === "1";
    const side = test.info().repeatEachIndex;
    if (pair) {
      expect(test.info().config.workers).toBe(2);
      expect([0, 1]).toContain(side);
    }
    const startTime = new Date().toISOString();
    const save = () =>
      writeFile(
        pair
          ? ".agentic/evidence/s08-concurrent-" + side + ".json"
          : ".agentic/evidence/s08-clock.json",
        JSON.stringify(
          {
            clock:
              "foreground 1x · Jolt · monotonic ms · mocked asynchronous explanation",
            groups,
            startTime,
            recordedThrough: new Date().toISOString(),
            concurrent: pair,
          },
          null,
          2,
        ),
      );
    for (const delay of pair ? [side === 0 ? 0 : 10000] : [0, 10000]) {
      const rows: Omit<Evidence, "events">[] = [];
      const group: (typeof groups)[number] = { delay, rows };
      groups.push(group);
      for (let pass = 0; pass < 11; pass++) {
        const full = pass === 9;
        if (full)
          await page.getByRole("button", { name: "进入全局模式" }).click();
        const reading = await page.evaluate(
          ({ failure, full, delay }) => window.simulate(failure, full, delay),
          { failure: pass < 10, full, delay },
        );
        const { events, ...rest } = reading;
        rows.push(rest);
        await save();
        console.log(
          "1x",
          delay,
          pass,
          rest.status,
          rest.tick,
          rest.latency,
          rest.terminal.length,
        );
        expect(rest.rate).toBe(1);
        expect(rest.full).toBe(full);
        expect(rest.resources).toEqual([]);
        if (pass < 10) {
          expect(rest.status).toBe("failed");
          expect(rest.fault).toMatchObject({
            actor: "T1",
            node: "index_to_robot",
            material: "M01",
          });
          expect(
            events.some((row) => row.behavior === "process_material"),
          ).toBe(false);
          expect(rest.latency).toBeLessThanOrEqual(2000);
          expect(rest.explanationMs).toBeGreaterThanOrEqual(delay - 15);
          if (full)
            await page.getByRole("button", { name: "查看详情" }).click();
          await expect(
            page.getByRole("button", { name: "定位设备", exact: true }),
          ).toBeVisible();
        } else {
          expect(rest.status).toBe("succeeded");
          expect(rest.delivered).toBe(4);
        }
      }
      const all = rows.flatMap((r) => r.terminal).sort((a, b) => a - b);
      group.p95 = all[Math.ceil(0.95 * all.length) - 1];
      group.sampleCount = all.length;
      await save();
      expect(all.length).toBeGreaterThanOrEqual(100);
      expect(group.p95).toBeLessThanOrEqual(500);
    }
    expect(errors).toEqual([]);
    return;
  }
  const results: Evidence[] = [];
  const save = async (name: string) => {
    if (!process.env.AC_EVIDENCE) return;
    await mkdir(".agentic/evidence", { recursive: true });
    await page.screenshot({ path: ".agentic/evidence/" + name + ".png" });
  };
  for (const full of [false, true]) {
    if (full) await page.getByRole("button", { name: "进入全局模式" }).click();
    const row = await page.evaluate(
      (screen) => window.simulate(true, screen),
      full,
    );
    expect(row.status).toBe("failed");
    expect(row.fault).toMatchObject({
      actor: "T1",
      node: "index_to_robot",
      material: "M01",
    });
    expect(row.events.some((e) => e.behavior === "process_material")).toBe(
      false,
    );
    expect(row.resources).toEqual([]);
    expect(row.delivered).toBe(0);
    expect(row.verified).toBe(false);
    expect(row.full).toBe(full);
    expect(row.latency).toBeLessThanOrEqual(2000);
    results.push(row);
    await save(full ? "s08-fault-full" : "s08-fault-workspace");
    if (full) await page.getByRole("button", { name: "查看详情" }).click();
    await expect(page.locator(".statusbar")).toContainText(/[1-9]\d* 条错误/);
    const alert = page.locator("[data-run] [role=alert]");
    await expect(alert).toContainText("index_to_robot");
    await alert.getByRole("button", { name: "打开源码" }).click();
    await expect(
      page
        .getByRole("dialog", { name: /查看/ })
        .locator('[aria-current="true"]'),
    ).toContainText("index_to_robot");
    await page.getByLabel("关闭脚本").click();
  }
  const verified = await page.evaluate(() => window.simulate(false, false));
  results.push(verified);
  expect(verified.verified).toBe(true);
  expect(verified.delivered).toBe(4);
  expect(verified.resources).toEqual([]);
  expect(new Set(results.map((r) => r.runId)).size).toBe(3);
  await save("s08-recovery");
  if (process.env.AC_EVIDENCE)
    await writeFile(
      ".agentic/evidence/s08-incidents.json",
      JSON.stringify(results, null, 2),
    );
  expect(errors).toEqual([]);
});
