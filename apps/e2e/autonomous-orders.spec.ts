import { test, expect } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { readFile, writeFile, mkdir } from "node:fs/promises";
import type { Frame } from "../src/contracts/assistant";
import type { JobResult } from "../src/contracts/jobs";
import matrix from "../docs/development-plans/fixtures/019/cases.json";
import { loadScene } from "./assistant-scenes";

const suiteId = process.env.AC_ASSISTANT_SUITE;
const secondary = process.env.AC_VALIDATION_SLOT === "secondary";
const outputDir = secondary ? ".next-acceptance-secondary" : ".next-acceptance";
const keys = new Set(process.env.AC_CASES?.split(",").filter(Boolean));
const scenarios = matrix.cases.filter((c) => !keys.size || keys.has(c.caseId));
test.skip(
  !suiteId?.startsWith("autonomy-019-"),
  "显式启用 019 的外部模型测试批次",
);
test.use({
  trace: "off",
  baseURL: secondary ? "http://127.0.0.1:3040" : "http://127.0.0.1:3019",
});
const tools = (events: Frame[]) =>
  events.filter((f) => f.type === "tool.completed").map((f) => f.tool!);
const jobs = (events: Frame[]) => events.flatMap((f) => (f.job ? [f.job] : []));
const result = async (id: string) =>
  JSON.parse(
    await readFile(".agentic/jobs/" + id + "/result.json", "utf8"),
  ) as JobResult;
const log = async (id: string) =>
  (await readFile(".agentic/jobs/" + id + "/runtime.jsonl", "utf8"))
    .trim()
    .split("\n")
    .map((line) => JSON.parse(line));
for (const item of scenarios)
  test("019 " + item.caseId + " · 普通发送", async ({ page }) => {
    test.setTimeout(4500000);
    if (!suiteId || !/^[\w-]+$/.test(suiteId)) throw Error("无效批次");
    const { caseId, mode, sceneId, messages, expected } = item;
    const trialId = randomUUID(),
      folder =
        ".agentic/assistant/runs/" + suiteId + "/" + caseId + "/" + trialId;
    await mkdir(folder, { recursive: true });
    const buildId = (await readFile(outputDir + "/BUILD_ID", "utf8")).trim();
    const errors: string[] = [],
      sent: Record<string, unknown>[] = [],
      buttons: string[] = [];
    const rec: Record<string, unknown> = {
      suiteId,
      trialId,
      caseId,
      mode,
      sceneId,
      buildId,
      start: Date.now(),
      passed: false,
      errors,
      sent,
      buttons,
    };
    const save = () =>
      writeFile(folder + "/web.json", JSON.stringify(rec, null, 2));
    await save();
    page.on("pageerror", (e) => errors.push(e.message.slice(0, 240)));
    let threadId = "",
      owner = "",
      tab = "";
    await page.route("**/api/assistant/turns", async (route) => {
      const req = route.request(),
        p = req.postDataJSON();
      if (threadId && threadId !== p.threadId) errors.push("会话串用");
      threadId = p.threadId;
      owner = req.headers()["x-ac-user"];
      tab = req.headers()["x-ac-page"];
      sent.push({
        turnId: p.turnId,
        text: p.text,
        scope: p.scope,
        reuse: p.reuse,
        failureRun: p.failureRun,
        web: p.web,
        deep: p.deep,
        specialists: p.specialists,
      });
      const headers = { ...req.headers() };
      // Only perturb the candidate, never pass the case type or expected values to the model.
      if (mode === "E" && sent.length === 1) headers["x-ac-trial-bound"] = "1";
      await route.continue({
        headers,
        postData: JSON.stringify({ ...p, caseId, trialId }),
      });
    });
    const frames = async () => {
      const r = await page.request.get("/api/assistant/threads/" + threadId, {
        headers: { "x-ac-user": owner, "x-ac-page": tab },
      });
      if (!r.ok()) throw Error("会话读取失败");
      return (await r.json()).events as Frame[];
    };
    const panel = page.locator("[data-assistant=v2]"),
      input = panel.getByLabel("给工作台助手发消息"),
      approve = panel.getByRole("button", { name: "确认运行", exact: true }),
      bar = page.getByRole("status", { name: "任务交付进度" });
    const capture = async (name: string) =>
      page.screenshot({
        path: folder + "/" + name + ".png",
        animations: "disabled",
        // Allow an in-flight WebGL frame to finish under concurrent replay.
        timeout: 180000,
      });
    const checkpoint = async () => {
      const e = await frames();
      rec.threadId = threadId;
      rec.tools = tools(e);
      rec.modelCalls = e.filter((x) => x.usage).length;
      rec.jobs = jobs(e).map((x) => ({ jobId: x.jobId, status: x.status }));
      rec.jobId = jobs(e).at(-1)?.jobId;
      await writeFile(folder + "/events.json", JSON.stringify(e, null, 2));
      await save();
      return e;
    };
    const clickRun = async () => {
      await expect(approve).toBeEnabled({ timeout: 25000 });
      buttons.push("确认运行");
      await approve.click();
    };
    let step = "load";
    try {
      const caps = await (
        await page.request.get("/api/assistant/capabilities")
      ).json();
      expect(caps.model).toBe("qwen4-35b-a3b");
      expect(caps.tools).toBe(true);
      expect(caps.suiteId).toBe(suiteId);
      await page.goto("/?clock=batch", { timeout: 80000 });
      await loadScene(page, sceneId);
      await expect(input).toBeVisible({ timeout: 18000 });
      const relevant =
        mode === "E" ||
        mode === "D" ||
        ["S01", "S06", "S08", "W01", "W05", "casting-demo"].includes(sceneId);
      for (const [i, text] of messages.entries()) {
        step = "send-" + (i + 1);
        await input.fill(text);
        buttons.push("发送");
        await panel.getByRole("button", { name: "发送", exact: true }).click();
        await expect(panel.locator("article")).toHaveCount(i + 1, {
          timeout: 35000,
        });
        await expect(panel.getByLabel("停止回复")).toHaveCount(0, {
          timeout: 410000,
        });
        const e = await checkpoint(),
          turn = e.filter((x) => x.turnId === sent[i]?.turnId),
          calls = tools(turn);
        expect(turn[0]).toMatchObject({ type: "user", text });
        expect(turn.at(-1)?.type).toBe("turn.ended");
        expect(turn.some((f) => f.usage)).toBe(true);
        expect(sent[i]).toMatchObject({
          text,
          scope: "auto",
          reuse: false,
          web: false,
          deep: false,
          specialists: false,
        });
        expect(turn.filter((x) => x.type === "problem")).toHaveLength(0);
        if (i === 0 && mode === "B") {
          const observed = turn.find((f) => f.block?.kind === "devices"),
            selection = turn.find((x) => x.decision?.kind === "assignment");
          expect(calls).toContain("scene_inspect");
          expect(observed).toBeDefined();
          expect(selection?.decision?.actor).toBeTruthy();
          expect(observed!.seq).toBeLessThan(selection!.seq);
          expect(
            observed!.block!.rows.some(
              (r) => r.actor === selection!.decision!.actor,
            ),
          ).toBe(true);
          rec.actor = selection!.decision!.actor;
        }
        if (mode === "C" && i === 0) {
          expect(calls).toContain("clarify");
          expect(jobs(e)).toHaveLength(0);
          expect(
            turn.find((f) => f.type === "clarification.required")?.text,
          ).toMatch(/量|多少|几|件数|盘数|套数|张数/);
          await capture("question");
        }
        if (mode === "D") {
          if (i === 0) {
            expect(jobs(e).map((x) => x.status)).toEqual(["planned"]);
            expect(calls).toContain("plan_create");
          } else {
            const decision = turn.find(
              (x) => x.decision?.kind === (i === 1 ? "reuse" : "replan"),
            )?.decision;
            expect(calls).toContain("order_amend");
            expect(decision?.prior).toBe(jobs(e)[0].jobId);
            if (i === 1) {
              expect(jobs(turn)).toHaveLength(0);
              await capture("reuse");
            } else {
              expect(jobs(turn)[0]?.status).toBe("planned");
              expect(jobs(turn)[0]?.jobId).not.toBe(jobs(e)[0].jobId);
            }
          }
        }
        if (i < messages.length - 1)
          expect(e.some((x) => x.approval)).toBe(false);
      }
      let e = await checkpoint();
      step = "intent";
      expect(tools(e)).toContain("plan_create");
      expect(e.some((x) => x.report)).toBe(false);
      if (mode === "N") {
        const r = await result(jobs(e)[0].jobId);
        expect(r.error).toMatchObject({
          code: "TARGET_UNREACHABLE",
          material: "M04",
          device: "L1",
          reference: "STORE.slot4",
        });
        expect(e.some((x) => x.approval)).toBe(false);
        expect(tools(e)).not.toContain("program_build");
        expect(jobs(e).map((x) => x.status)).toEqual(["blocked"]);
        await expect(panel).toContainText("STORE.slot4");
        await capture("blocked");
        rec.blocked = r.error;
      } else {
        step = "prepare";
        expect(jobs(e).map((x) => x.status)).toEqual(
          mode === "D" ? ["planned", "planned", "ready"] : ["planned", "ready"],
        );
        expect(tools(e)).toEqual(
          expect.arrayContaining(["program_build", "request_confirmation"]),
        );
        const initial = await result(jobs(e).at(-1)!.jobId);
        if (relevant) await capture("confirmation");
        await clickRun();
        if (mode === "E") {
          step = "recover";
          await expect(panel.locator("article")).toHaveCount(2, {
            timeout: 100000,
          });
          await expect(panel.getByLabel("停止回复")).toHaveCount(0, {
            timeout: 380000,
          });
          e = await checkpoint();
          const failure = e.find((x) => x.report?.status === "failed")!.report!;
          expect(failure).toMatchObject({
            resourcesReleased: true,
            delivered: 0,
            verified: false,
          });
          expect(failure.fault).toContain("Deadline exceeded");
          expect(e.filter((x) => x.type === "user")).toHaveLength(1);
          expect(e.filter((x) => x.type === "runtime.failure")).toHaveLength(1);
          expect(sent[1]).toMatchObject({
            scope: "auto",
            failureRun: failure.runId,
          });
          const auto = e.filter((x) => x.turnId === sent[1].turnId);
          expect(tools(auto)).toEqual(
            expect.arrayContaining([
              "runtime_diagnose",
              "program_revise",
              "request_confirmation",
            ]),
          );
          expect(
            auto.find((f) => f.decision?.kind === "repair")?.decision?.prior,
          ).toBe(initial.jobId);
          await expect
            .poll(
              async () =>
                (await log(initial.jobId).catch(() => [])).at(-1)?.type,
              { timeout: 30000 },
            )
            .toBe("stop");
          rec.failure = failure;
          await capture("revision");
          await clickRun();
        }
        step = "simulate";
        const finalJob = jobs(e).at(-1)!,
          r = await result(finalJob.jobId);
        expect(r.status).toBe("ready");
        expect(r.program?.hash).toBe(r.compiled?.hash);
        if (mode === "E") {
          expect(r.program!.hash).not.toBe(initial.program!.hash);
          expect(r.compiled?.goalHash).toBe(initial.compiled?.goalHash);
        }
        if (mode === "B")
          expect(
            r.steps?.flatMap((x) => x.transitions.map((y) => y.actor)),
          ).toContain(rec.actor);
        await expect(bar).toBeVisible({ timeout: 95000 });
        if (mode === "E")
          await expect(bar).not.toHaveAttribute(
            "data-run",
            (rec.failure as { runId: string }).runId,
            { timeout: 80000 },
          );
        rec.runId = await bar.getAttribute("data-run");
        rec.sourceHash = r.program?.hash;
        rec.pointsHash = r.compiled?.pointsHash;
        rec.goalHash = r.compiled?.goalHash;
        await save();
        console.log(
          caseId,
          "calls",
          rec.modelCalls,
          "tools",
          tools(e).join(","),
          "program",
          r.program?.hash.slice(0, 9),
        );
        if (relevant) await capture("running");
        await expect(bar).toHaveAttribute(
          "data-state",
          /succeeded|failed|attention_required|cancelled/,
          { timeout: 3800000 },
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
          timeout: 45000,
        });
        await expect
          .poll(async () => (await log(r.jobId).catch(() => [])).at(-1)?.type, {
            timeout: 50000,
          })
          .toBe("accept");
        const journal = await log(r.jobId);
        expect(
          journal.every(
            (x) => x.runId === rec.runId && x.programHash === rec.sourceHash,
          ),
        ).toBe(true);
        const deliveries = journal.filter((x) => x.type === "delivery");
        expect(deliveries).toHaveLength(expected.total!);
        expect(new Set(deliveries.map((x) => x.material)).size).toBe(
          expected.total,
        );
        rec.tick = journal.at(-1).tick;
        rec.delivered = deliveries.length;
        rec.events = journal.length;
        e = await checkpoint();
        expect(e.filter((x) => x.approval?.state === "claimed")).toHaveLength(
          mode === "E" ? 2 : 1,
        );
        expect(e.findLast((x) => x.report)?.report).toMatchObject({
          verified: true,
          runId: rec.runId,
          delivered: expected.total,
          total: expected.total,
          unit: expected.unit,
        });
        await capture("accepted");
      }
      expect(errors).toEqual([]);
      rec.passed = true;
      step = "complete";
    } finally {
      rec.stage = step;
      rec.end = Date.now();
      if (!rec.passed) await capture("failed").catch(() => {});
      if (threadId) await checkpoint().catch(() => {});
      await save();
    }
  });
