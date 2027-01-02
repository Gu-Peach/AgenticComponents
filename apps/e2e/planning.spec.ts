import { openLegacyOrder } from "./legacy-order";
import { expect, test } from "@playwright/test";
import { importSceneFromLibrary, openProjectFolder } from "./scene-library";
import { readFile } from "node:fs/promises";

test("jobs are idempotent, stream both stages, allow resuming after an event and reject path-like keys", async ({
  request,
}) => {
  test.setTimeout(70000);
  const entry = JSON.parse(await readFile("public/scene/index.json", "utf8"))
    .entries[0];
  const data = {
    sceneId: entry.id,
    revision: 3,
    package: { id: entry.id, bundleHash: entry.bundleSha256 },
  };
  const snapshot = await (
    await request.post("/api/scene-snapshots", { data })
  ).json();
  expect(snapshot.missing).toEqual([]);
  const input = {
    snapshotHash: snapshot.snapshotHash,
    sceneId: data.sceneId,
    revision: data.revision,
    mode: "plan",
    clientRequestId: crypto.randomUUID(),
    order: "连续处理3盘，A类送到C4.exit，B类送到C3.exit，空盘从C2.exit退出",
  };
  const [first, second] = await Promise.all(
    [0, 1].map(() =>
      request.post("/api/jobs", { data: input }).then((r) => r.json()),
    ),
  );
  expect(first.jobId, JSON.stringify(first)).toBeTruthy();
  expect(first.jobId).toBe(second.jobId);
  const path = "/api/jobs/" + first.jobId;
  const events = await (await request.get(path + "/events")).text();
  expect(events).toContain('"stage":"routes"');
  expect(events).toContain('"code":"planned"');
  const later = await (await request.get(path + "/events?after=2")).text();
  expect(later).toMatch(/^id: 3/);
  const result = await (await request.get(path + "/artifacts/result")).json();
  expect(result.points.geometry_feasible).toBe(true);
  expect(result.snapshotHash).toBe(snapshot.snapshotHash);
  const observed = await (await request.get(path + "/artifacts/scene")).json();
  expect(result.canonicalSnapshotHash).toBe(observed.snapshot_sha256);
  expect(
    (
      await request.post("/api/jobs", {
        data: { ...input, order: "同标识提交不同订单" },
      })
    ).status(),
  ).toBe(400);
  expect((await request.get(path + "/events?after=80000")).status()).toBe(400);
  expect((await request.get(path + "/artifacts/unknown")).status()).toBe(404);
  expect(
    (await request.post(path + "/runtime-events", { data: [] })).status(),
  ).toBe(400);
  const candidate = await (
    await request.post(path + "/actions", { data: { action: "generate" } })
  ).json();
  const execution = "/api/jobs/" + candidate.jobId;
  await request.get(execution + "/events");
  const ready = await (
    await request.get(execution + "/artifacts/result")
  ).json();
  expect(ready.status, ready.error?.message).toBe("ready");
  expect(ready.points.candidate_sha256).toEqual(result.points.candidate_sha256);
  const rows = [
    {
      eventId: "event-1",
      runId: "run-1",
      tick: 2,
      programHash: ready.compiled.hash,
      jobId: candidate.jobId,
    },
  ];
  expect(
    (
      await request.post(execution + "/runtime-events", {
        data: [{ ...rows[0], programHash: "0".repeat(64) }],
      })
    ).status(),
  ).toBe(400);
  for (const count of [1, 0]) {
    const answer = await (
      await request.post(execution + "/runtime-events", { data: rows })
    ).json();
    expect(answer.accepted).toBe(count);
  }
});

test("S01 displays an exact point inventory and S06 is stopped before generation", async ({
  page,
}) => {
  test.setTimeout(150000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await importSceneFromLibrary(page, "S01");
  await page.getByRole("button", { name: "订单", exact: true }).click();
  const agent = page.getByRole("region", { name: "订单与 Agent" });
  await openLegacyOrder(agent);
  const input = agent.getByLabel("生产需求");
  await expect(input).toHaveValue(/三盘/);
  const planned = page.waitForResponse(
    (r) => r.url().endsWith("/artifacts/result") && r.status() === 200,
  );
  await agent.getByRole("button", { name: "仅规划", exact: true }).click();
  await expect(agent).toContainText("规划完成", { timeout: 30000 });
  await expect(page.locator("[data-point-ids]").first()).toBeAttached({
    timeout: 10000,
  });
  await expect
    .poll(
      () =>
        page
          .locator("[data-point-ids]")
          .evaluateAll(
            (ns) =>
              new Set(
                ns.flatMap((n) => n.getAttribute("data-point-ids")!.split(",")),
              ).size,
          ),
      { timeout: 15000 },
    )
    .toBe(23);
  const result = (await (
    await planned
  ).json()) as import("../src/contracts/jobs").JobResult;
  const actual = await page.locator("[data-point-ids]").evaluateAll((nodes) =>
    nodes.flatMap((el) =>
      el
        .getAttribute("data-point-ids")!
        .split(",")
        .map((id) => ({
          id,
          xyz: el.getAttribute("data-world")!.split(",").map(Number),
        })),
    ),
  );
  const reference = result.points!.points;
  expect(actual.map((p) => p.id).sort()).toEqual(
    reference.map((p) => p.id).sort(),
  );
  const errorsM = reference.map((p) => {
    const pos = actual.find((q) => q.id === p.id)!.xyz;
    return Math.hypot(...p.position_m.map((value, i) => value - pos[i]));
  });
  expect(Math.max(...errorsM)).toBeLessThanOrEqual(0.001);
  const layers = page.getByLabel("工艺图例");
  for (const [kind, label] of [
    ["loaded", "带载"],
    ["empty", "空载"],
    ["logical", "示意"],
  ]) {
    await expect(
      layers.locator("label").filter({ hasText: label }).locator("small"),
    ).toHaveText(
      String(result.points!.segments.filter((s) => s.kind === kind).length),
    );
  }
  if (process.env.AC_EVIDENCE) {
    const { writeFile, mkdir } = await import("node:fs/promises");
    await mkdir(".agentic/evidence", { recursive: true });
    await writeFile(
      ".agentic/evidence/s01-overlay.json",
      JSON.stringify({
        jobId: result.jobId,
        hash: result.points!.candidate_sha256,
        logicalPoints: reference.length,
        segments: result.points!.segments.length,
        actual,
        maxErrorM: Math.max(...errorsM),
      }),
    );
  }
  await page.getByRole("button", { name: "透视", exact: true }).click();
  await page.getByLabel("定位工艺点").selectOption({ index: 3 });
  await expect(page.getByLabel("工艺图例")).toContainText("scene.sorting");
  const chosen = await page.getByLabel("定位工艺点").inputValue();
  await page.getByRole("button", { name: "进入全局模式" }).click();
  await expect(layers).toBeHidden();
  await expect(page.locator("[data-point-ids]")).toHaveCount(
    new Set(actual.map((p) => p.xyz.join(","))).size,
  );
  if (process.env.AC_EVIDENCE)
    await page.screenshot({ path: ".agentic/evidence/s01-global.png" });
  if (await page.evaluate(() => !!document.fullscreenElement))
    await page.evaluate(() => document.exitFullscreen());
  else await page.keyboard.press("Escape");
  await expect(page.getByLabel("定位工艺点")).toHaveValue(chosen);
  if (process.env.AC_EVIDENCE) {
    await page.getByLabel("关闭工艺点").click();
    const bom = await openProjectFolder(page);
    await bom.getByRole("button", { name: "选择 C1", exact: true }).click();
    const ports = page.locator('[data-device-id="C1"][data-interface-id]');
    await expect(ports).toHaveCount(3);
    const toggle = page
      .getByLabel("工艺图例")
      .getByRole("checkbox", { name: /接口/ });
    await toggle.uncheck();
    await expect(ports).toHaveCount(0);
    await toggle.check();
    await expect(ports).toHaveCount(3);
    for (const [width, height] of [
      [1440, 900],
      [1280, 720],
    ]) {
      await page.setViewportSize({ width, height });
      for (const mode of ["dark", "light"]) {
        if ((await page.locator("html").getAttribute("data-theme")) !== mode)
          await page
            .getByLabel(mode === "dark" ? "切换到深色" : "切换到浅色")
            .click();
        for (const preset of ["oblique", "top", "side", "oblique"]) {
          await page.getByLabel("标准视角").selectOption(preset);
          await page.evaluate(
            () =>
              new Promise<void>((resolve) =>
                requestAnimationFrame(() =>
                  requestAnimationFrame(() => resolve()),
                ),
              ),
          );
          await page.screenshot({
            path:
              ".agentic/evidence/s01-plan-" +
              mode +
              "-" +
              width +
              (preset === "oblique" ? "" : "-" + preset) +
              ".png",
          });
        }
      }
    }
  }
  if (!(await agent.isVisible()))
    await page.getByRole("button", { name: "订单", exact: true }).click();
  await input.fill("分拣来料");
  await expect(page.locator("[data-point-ids]")).toHaveCount(0);
  await page.getByRole("button", { name: "仅规划", exact: true }).click();
  await expect(agent).toContainText("请补充本次需要处理的总盘数", {
    timeout: 30000,
  });
  await importSceneFromLibrary(page, "S06");
  await expect(input).toHaveValue(/4件/);
  await agent.getByRole("button", { name: "规划并运行" }).click();
  await expect(agent).toContainText("TARGET_UNREACHABLE", { timeout: 30000 });
  await expect(agent).toContainText("STORE.slot4");
  await expect(agent).not.toContainText("生成工艺 · process.py");
  expect(errors).toEqual([]);
});

test("editing an order while a result is in flight cannot replace the new input or points", async ({
  page,
}) => {
  test.setTimeout(110000);
  await page.goto("/");
  await importSceneFromLibrary(page, "S08");
  await page.getByRole("button", { name: "订单", exact: true }).click();
  const agent = page.getByRole("region", { name: "订单与 Agent" });
  await openLegacyOrder(agent);
  let arrive!: () => void, release!: () => void;
  const intercepted = new Promise<void>((resolve) => (arrive = resolve));
  const hold = new Promise<void>((resolve) => (release = resolve));
  await page.route(
    /\/artifacts\/result$/,
    async (route) => {
      const r = await route.fetch();
      arrive();
      await hold;
      await route.fulfill({ response: r });
    },
    { times: 1 },
  );
  await agent.getByRole("button", { name: "仅规划" }).click();
  await intercepted;
  const input = agent.getByLabel("生产需求");
  try {
    await input.fill("焊接2件工件");
  } finally {
    release();
  }
  await expect(agent.getByText("规划完成", { exact: true })).toHaveCount(0);
  await expect(page.locator("[data-point-ids]")).toHaveCount(0);
  await agent.getByRole("button", { name: "仅规划" }).click();
  await expect(agent).toContainText("2 件 · 10 个落点", { timeout: 30000 });
  await expect(input).toHaveValue("焊接2件工件");
});
