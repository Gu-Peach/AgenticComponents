import { expect, test } from "@playwright/test";
import { mkdir, writeFile, readFile } from "node:fs/promises";
import { randomUUID } from "node:crypto";
import { loadScene } from "./assistant-scenes";
import manifest from "../docs/development-plans/fixtures/018/cases.json";
import type { Frame } from "../src/contracts/assistant";
import type { JobResult } from "../src/contracts/jobs";

const suiteId = process.env.AC_ASSISTANT_SUITE;
const filter = process.env.AC_CASES?.split(",");
const rows = manifest.cases.filter((x) => !filter || filter.includes(x.caseId));
test.skip(!suiteId, "需要明确配置真实 LLM 验收批次");
test.use({ trace: "off" });
for (const item of rows)
  test("018 · " + item.caseId + " · 真实助手从订单到验收", async ({ page }) => {
    test.setTimeout(5400000);
    if (!suiteId || !/^[\w-]+$/.test(suiteId)) throw Error("缺少验收批次");
    const { caseId, sceneId, order, expected } = item;
    const trialId = randomUUID(),
      folder =
        ".agentic/assistant/runs/" + suiteId + "/" + caseId + "/" + trialId;
    await mkdir(folder, { recursive: true });
    const errors: string[] = [],
      start = Date.now();
    const rec: Record<string, unknown> = {
      suiteId,
      caseId,
      sceneId,
      trialId,
      start,
      expected,
      errors,
      passed: false,
    };
    rec.buildId = (
      await readFile(
        process.env.AC_VALIDATION_BUILD === "1"
          ? ".next-acceptance/BUILD_ID"
          : ".next/BUILD_ID",
        "utf8",
      )
    ).trim();
    rec.specialists = process.env.AC_COMPARE_SPECIALISTS === "1";
    await writeFile(folder + "/web.json", JSON.stringify(rec));
    page.on("pageerror", (e) => errors.push(e.message.slice(0, 240)));
    let threadId = "",
      owner = "",
      tab = "";
    await page.route("**/api/assistant/turns", async (route) => {
      const req = route.request(),
        input = req.postDataJSON();
      expect(input.deep).toBe(false);
      expect(input.web).toBe(false);
      threadId = input.threadId;
      owner = req.headers()["x-ac-user"];
      tab = req.headers()["x-ac-page"];
      rec.threadId = threadId;
      rec.turnId = input.turnId;
      await route.continue({
        postData: JSON.stringify({ ...input, caseId, trialId }),
      });
    });
    const snapshot = async (name: string) => {
      await page.screenshot({
        path: folder + "/" + name + ".png",
        animations: "disabled",
        timeout: 20000,
      });
    };
    const frames = async () => {
      const r = await page.request.get("/api/assistant/threads/" + threadId, {
        headers: { "x-ac-user": owner, "x-ac-page": tab },
      });
      expect(r.ok()).toBe(true);
      return (await r.json()).events as Frame[];
    };
    const panel = page.getByRole("region", { name: "订单与 Agent" });
    try {
      await page.goto(
        process.env.AC_BATCH_CLOCK === "1" ? "/?clock=batch" : "/",
        { timeout: 80000 },
      );
      rec.clock =
        process.env.AC_BATCH_CLOCK === "1"
          ? "browser-fixed-step-batch"
          : "browser-playback";
      const caps = await (
        await page.request.get("/api/assistant/capabilities")
      ).json();
      expect(caps.suiteId).toBe(suiteId);
      expect(caps.model).toBe("qwen4-35b-a3b");
      expect(caps.tools).toBe(true);
      await loadScene(page, sceneId);
      await expect(panel).toBeVisible({ timeout: 15000 });
      if (rec.specialists)
        await panel
          .getByRole("button", { name: "专业协作", exact: true })
          .click();
      const input = panel.getByLabel("给工作台助手发消息");
      await input.fill(typeof order === "string" ? order : order.instruction);
      await snapshot("assembly");
      await panel
        .getByRole("button", { name: "规划并运行", exact: true })
        .click();
      await expect(panel.locator("[data-turn]").first()).toBeVisible({
        timeout: 30000,
      });
      await expect(panel.getByLabel("停止回复")).toHaveCount(0, {
        timeout: 500000,
      });
      const ev = await frames();
      const jobs = ev.flatMap((f) => (f.job ? [f.job] : []));
      const calls = ev
        .filter((f) => f.type === "tool.completed")
        .map((f) => f.tool);
      rec.jobs = jobs.map(({ jobId, status }) => ({ jobId, status }));
      rec.tools = calls;
      rec.modelCalls = ev.filter((f) => f.usage).length;
      console.log(
        caseId,
        "calls",
        rec.modelCalls,
        "tools",
        calls.join(","),
        "jobs",
        jobs.map((j) => j.status).join(","),
      );
      await snapshot("plan");
      expect(Number(rec.modelCalls)).toBeGreaterThan(0);
      expect(calls).toContain("plan_create");
      if (rec.specialists) expect(calls).toContain("delegate_plan");
      const job = jobs.at(-1)!;
      rec.jobId = job.jobId;
      const result = JSON.parse(
        await readFile(".agentic/jobs/" + job.jobId + "/result.json", "utf8"),
      ) as JobResult;
      expect(result.modelCalls?.length).toBe(0);
      if (expected.outcome === "blocked") {
        expect(calls).not.toContain("program_build");
        expect(jobs).toHaveLength(1);
        expect(result.status).toBe("blocked");
        expect(result.error).toMatchObject({
          stage: "points",
          code: "TARGET_UNREACHABLE",
          device: "L1",
          material: "M04",
          reference: "STORE.slot4",
        });
        expect(result.program).toBeUndefined();
        expect(ev.some((e) => e.approval)).toBe(false);
        await expect(panel).toContainText("M04");
        await expect(page.locator("[data-run]")).toHaveCount(0);
        rec.blocked = result.error;
      } else {
        expect(calls).toEqual(
          expect.arrayContaining(["program_build", "request_confirmation"]),
        );
        if (rec.specialists) expect(calls).toContain("delegate_program");
        expect(jobs.map((j) => j.status)).toEqual(["planned", "ready"]);
        const root = ".agentic/jobs/" + job.jobId;
        const plan = JSON.parse(
          await readFile(
            ".agentic/jobs/" + jobs[0].jobId + "/result.json",
            "utf8",
          ),
        );
        expect(result.snapshotHash).toBe(plan.snapshotHash);
        expect(result.points?.candidate_sha256).toBe(
          plan.points.candidate_sha256,
        );
        expect(result.program?.hash).toBe(result.compiled?.hash);
        expect(result.compiled?.pointsHash).toBe(
          result.points?.candidate_sha256,
        );
        rec.sourceHash = result.program?.hash;
        rec.goalHash = result.compiled?.goalHash;
        rec.pointsHash = result.compiled?.pointsHash;
        const approval = panel.getByRole("button", {
          name: "确认运行",
          exact: true,
        });
        const bar = page.getByRole("status", { name: "任务交付进度" });
        await expect(bar).toHaveCount(0);
        await expect(approval).toBeEnabled({ timeout: 15000 });
        await approval.click();
        await expect(bar).toBeVisible({ timeout: 90000 });
        if (process.env.AC_BATCH_CLOCK !== "1") {
          if (sceneId === "W01" || sceneId === "casting-demo")
            await page.getByLabel("组合播放速度").selectOption("4");
          else {
            const speed = page.getByLabel("场景播放速度");
            await speed.fill("4");
            await speed.press("Enter");
          }
        }
        rec.runId = await bar.getAttribute("data-run");
        await writeFile(folder + "/web.json", JSON.stringify(rec));
        await snapshot("running");
        await expect(bar).toHaveAttribute(
          "data-state",
          /succeeded|failed|attention_required|cancelled/,
          { timeout: 4700000 },
        );
        await expect(bar).toHaveAttribute("data-state", "succeeded");
        await expect(bar).toContainText("任务通过");
        await expect(bar).toContainText(
          "已交付 " +
            expected.total +
            "/" +
            expected.total +
            " " +
            expected.unit,
        );
        await expect(panel).toContainText("验收通过，已核对物理回执", {
          timeout: 30000,
        });
        await snapshot("accepted");
        await expect
          .poll(
            async () => {
              const text = await readFile(
                root + "/runtime.jsonl",
                "utf8",
              ).catch(() => "");
              return text.includes('"type":"accept"');
            },
            { timeout: 45000 },
          )
          .toBe(true);
        const journal = (await readFile(root + "/runtime.jsonl", "utf8"))
          .trim()
          .split("\n")
          .map((l) => JSON.parse(l));
        expect(
          journal.every(
            (e) => e.runId === rec.runId && e.programHash === rec.sourceHash,
          ),
        ).toBe(true);
        expect(journal.at(-1)).toMatchObject({ type: "accept", level: "info" });
        const deliveries = journal.filter((e) => e.type === "delivery");
        expect(deliveries).toHaveLength(expected.total!);
        expect(new Set(deliveries.map((r) => r.material)).size).toBe(
          expected.total,
        );
        rec.events = journal.length;
        rec.deliveries = deliveries.length;
        rec.tick = journal.at(-1).tick;
        const reports = (await frames()).flatMap((e) =>
          e.report ? [e.report] : [],
        );
        expect(reports.at(-1)).toMatchObject({
          verified: true,
          runId: rec.runId,
          delivered: expected.total,
          total: expected.total,
          unit: expected.unit,
        });
      }
      expect(errors).toEqual([]);
      rec.passed = true;
    } finally {
      if (!rec.passed) await snapshot("failed").catch(() => {});
      if (threadId)
        await frames()
          .then(async (fs) => {
            rec.modelCalls = fs.filter((f) => f.usage).length;
            await writeFile(
              folder + "/events.json",
              JSON.stringify(fs, null, 2),
            );
          })
          .catch(() => {});
      rec.end = Date.now();
      await writeFile(folder + "/web.json", JSON.stringify(rec, null, 2));
    }
  });
