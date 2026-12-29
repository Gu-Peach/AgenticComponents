import { build } from "esbuild";
import { test, expect } from "@playwright/test";
import { readFile, writeFile, mkdir } from "node:fs/promises";

test("the actual journal components keep short completions, latency and a complete downloadable stream", async ({
  page,
}) => {
  test.setTimeout(105000);
  const pack = await build({
    entryPoints: ["e2e/fixtures/journal-harness.tsx"],
    bundle: true,
    external: ["node:*"],
    platform: "browser",
    format: "iife",
    write: false,
    jsx: "automatic",
    define: { "process.env.NODE_ENV": JSON.stringify("production") },
    outdir: ".agentic/measurement",
    logLevel: "silent",
  });
  await page.goto("/favicon.ico").catch(() => {});
  await page.setContent(
    '<html lang="zh-CN"><body><div id="rt"></div></body></html>',
  );
  await page.addStyleTag({
    content:
      (await readFile("src/styles/tokens.css", "utf8")) +
      (await readFile("src/app/globals.css", "utf8")).replace(
        /^@import[^;]+;/,
        "",
      ) +
      (pack.outputFiles.find((f) => f.path.endsWith(".css"))?.text ?? ""),
  });
  await page.addScriptTag({
    content: pack.outputFiles.find((f) => f.path.endsWith(".js"))!.text,
  });
  await expect(page.getByRole("log")).toBeVisible();
  const rows = [];
  for (const delay of [0, 10000]) {
    const r = await page.evaluate(
      async (ms) =>
        (
          window as unknown as {
            measure: (
              ms: number,
            ) => Promise<{ samples: number; p95: number; faults: number[] }>;
          }
        ).measure(ms),
      delay,
    );
    rows.push(r);
    expect(r.samples).toBeGreaterThanOrEqual(100);
    expect(r.p95).toBeLessThanOrEqual(500);
    expect(r.faults).toHaveLength(10);
    expect(Math.max(...r.faults)).toBeLessThanOrEqual(2000);
  }
  const logs = page.getByRole("log");
  await logs.hover();
  await page.mouse.wheel(0, -900);
  await expect(page.getByRole("button", { name: "恢复跟随" })).toBeVisible();
  await page.getByRole("button", { name: "恢复跟随" }).click();
  const f = page.waitForEvent("download");
  await page.getByLabel("导出日志").click();
  const events = (await readFile(await (await f).path(), "utf8"))
    .trim()
    .split("\n")
    .map((s) => JSON.parse(s));
  expect(events.length).toBeGreaterThan(1320);
  expect(new Set(events.map((e) => e.eventId)).size).toBe(events.length);
  const serial = new Map<string, number>();
  for (const event of events) {
    expect(event.seq).toBe((serial.get(event.runId) ?? -1) + 1);
    serial.set(event.runId, event.seq);
  }
  if (process.env.AC_EVIDENCE) {
    await mkdir(".agentic/evidence", { recursive: true });
    await writeFile(
      ".agentic/evidence/terminal-latency.json",
      JSON.stringify(
        { test: "isolated UI · synthetic events", events: events.length, rows },
        null,
        2,
      ),
    );
  }
});
