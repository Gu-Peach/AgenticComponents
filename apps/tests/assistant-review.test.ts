import { randomUUID } from "node:crypto";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  promptSchema,
  type Frame,
  type JobCard,
  type NewFrame,
} from "@/contracts/assistant";
import type { Turn } from "@/server/assistant/history";
import { runTurn } from "@/server/assistant/loop";
import { missingAction, reviewAction } from "@/server/assistant/jobReview";
import { completion } from "@/server/assistant/model";
import { invoke } from "@/server/assistant/tools";

vi.mock("@/server/assistant/model", () => ({
  completion: vi.fn(),
  capabilities: () => ({ tools: true, structured: false, stream: true }),
}));
vi.mock("@/server/assistant/history", () => ({
  finish: (t: Turn, text?: string) => t.emit({ type: "turn.ended", text }),
}));
vi.mock("@/server/assistant/tools", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/server/assistant/tools")>()),
  invoke: vi.fn(),
}));

const order = "拆卸1盘物料，按层分别交付。";
const text = "首个动作时限为60秒，按新条件交付。";
const ticket = (status: JobCard["status"] = "planned"): JobCard => ({
  jobId: status === "ready" ? "compiled" : "replanned",
  order,
  status,
  points: 7,
  segments: 2,
});
function conversation() {
  const p = promptSchema.parse({
    text,
    threadId: randomUUID(),
    turnId: randomUUID(),
    scene: {
      id: "site",
      key: "site:1",
      loaded: true,
      locked: false,
      revision: 1,
      jobId: randomUUID(),
    },
    attach: true,
  });
  const history: Partial<Frame>[] = [
    {
      type: "user",
      turnId: "previous",
      key: p.scene.key,
      text: order + "暂不制作程序。",
    },
  ];
  const session = {
    id: p.threadId,
    events: history,
    work: { key: p.scene.key, order, planId: p.scene.jobId },
  };
  const emit = (frame: NewFrame) =>
    history.push({ ...frame, turnId: p.turnId, key: p.scene.key } as Frame);
  return { p, session, emit, abort: new AbortController() } as unknown as Turn;
}
const output = (x: object | string) => ({
  content: typeof x === "string" ? x : JSON.stringify(x),
  reasoning: "",
  fragments: 1,
  calls: [],
  attemptId: randomUUID(),
});
const llm = vi.mocked(completion);
const action = vi.mocked(invoke);
const amend = output({
  intent: "amend",
  decision: "replan",
  target: "deliver",
  summary: "时限改变，需重新规划",
});
beforeEach(() => {
  llm.mockReset();
  action.mockReset();
  action.mockImplementation(async (t, name) => {
    if (name === "request_confirmation") return { wait: "confirmation" };
    const f = ticket(name === "program_build" ? "ready" : "planned");
    t.session.work = {
      key: t.p.scene.key,
      order,
      planId: "replanned",
      jobId: f.status === "ready" ? f.jobId : undefined,
    };
    t.emit({ type: "job.result", job: f });
    return {
      status: f.status,
      kind: "steps",
      title: "当前作业",
      columns: [],
      rows: [],
      count: 0,
      objective: "deliver",
      phase: "已核对",
    } as Awaited<ReturnType<typeof invoke>>;
  });
});
describe("receipt-based review after a text-only reply", () => {
  it("reviews the corrected job with the old stop receipt, never as another active fault", async () => {
    const t = conversation(),
      runId = randomUUID(),
      oldJob = randomUUID();
    t.p.failureRun = runId;
    t.p.text = "运行故障回执 " + runId;
    t.p.scene.locked = true;
    t.diagnosed = runId;
    t.target = "deliver";
    t.session.work = {
      key: t.p.scene.key,
      order,
      jobId: "compiled",
      planId: "replanned",
      revision: {
        runId,
        jobId: oldJob,
        node: "pick",
        before: "1 ms",
        after: "原设备执行时限",
      },
    };
    const job = { ...ticket("ready"), hash: "fixed" };
    const gap = () => missingAction(t, job, ["request_confirmation"]);
    expect(gap()).toBeUndefined();
    t.emit({
      type: "runtime.updated",
      report: {
        runId,
        jobId: oldJob,
        programHash: "old",
        tick: 5,
        status: "failed",
        delivered: 0,
        total: 25,
        unit: "件",
        resourcesReleased: true,
        verified: false,
      },
    });
    expect(gap()).toBeUndefined();
    t.emit({
      type: "order.decision",
      decision: {
        kind: "repair",
        node: "pick",
        prior: oldJob,
        reason: "已核对修订内容",
      },
    });
    expect(gap()?.repair?.currentProgram).toMatchObject({
      status: "ready",
      programHash: "fixed",
      started: false,
    });
    llm.mockResolvedValueOnce(
      output({
        action: "request_confirmation",
        reason: "修订版已编译，等待授权",
      }),
    );
    const choice = await reviewAction(t, gap()!, {
      billing: {
        turnId: t.p.turnId,
        threadId: t.p.threadId,
        stage: "job-review",
      },
    });
    expect(choice.action).toBe("request_confirmation");
    const payload = JSON.parse(llm.mock.calls[0][0].messages.at(-1)!.content!);
    expect(payload).not.toHaveProperty("latestMessage");
    expect(payload.verifiedRevision.previousRun).toMatchObject({
      runId,
      resourcesReleased: true,
      delivered: 0,
    });
    expect(payload.verifiedRevision.revision.node).toBe("pick");
    expect(payload.verifiedRevision.currentProgram.jobId).toBe("compiled");
    expect(action).not.toHaveBeenCalled();
    const receipt = t.session.events.find((e) => e.report)!.report!;
    receipt.delivered = 1;
    expect(gap()).toBeUndefined();
    receipt.delivered = 0;
    receipt.resourcesReleased = false;
    expect(gap()).toBeUndefined();
    receipt.resourcesReleased = true;
    receipt.programHash = "fixed";
    expect(gap()).toBeUndefined();
  });
  it("requires the model to select the missing action, then obtains a separate approval", async () => {
    const t = conversation();
    llm
      .mockResolvedValueOnce(amend)
      .mockResolvedValueOnce(output("计划已冻结，等待启动确认。"))
      .mockResolvedValueOnce(
        output({ action: "program_build", reason: "还没有编译版本" }),
      )
      .mockResolvedValueOnce(output("已就绪。"))
      .mockResolvedValueOnce(
        output({ action: "request_confirmation", reason: "申请本版许可" }),
      );
    await runTurn(t);
    expect(action.mock.calls.map((x) => x[1])).toEqual([
      "order_amend",
      "program_build",
      "request_confirmation",
    ]);
    expect(llm.mock.calls.map((x) => x[0].billing.stage)).toEqual([
      "intake",
      "answer",
      "job-review",
      "program_build",
      "job-review",
    ]);
    expect(
      llm.mock.calls[1][0].messages.some((x) =>
        x.content?.includes("暂不制作程序"),
      ),
    ).toBe(false);
    const reviews = t.session.events.filter((f) => f.origin === "job-review");
    expect(reviews.map((f) => f.tool)).toEqual([
      "program_build",
      "request_confirmation",
    ]);
    expect(t.session.events.some((f) => f.type === "runtime.updated")).toBe(
      false,
    );
  });
  it("honors a hold and never treats a statement of intent as execution", async () => {
    const t = conversation();
    llm
      .mockResolvedValueOnce(amend)
      .mockResolvedValueOnce(output("现在就启动。"))
      .mockResolvedValueOnce(
        output({ action: "hold", reason: "约束存在冲突" }),
      );
    await runTurn(t);
    expect(action.mock.calls.map((x) => x[1])).toEqual(["order_amend"]);
    expect(t.session.events.at(-1)?.text).toContain("约束存在冲突");
  });
  it("refuses confirmation if only a plan exists", async () => {
    const t = conversation();
    llm
      .mockResolvedValueOnce(amend)
      .mockResolvedValueOnce(output("请确认启动"))
      .mockResolvedValueOnce(
        output({ action: "request_confirmation", reason: "不应跳过编译" }),
      );
    await runTurn(t);
    expect(action.mock.calls.map((x) => x[1])).toEqual(["order_amend"]);
    expect(t.session.events.find((x) => x.type === "problem")?.text).toContain(
      "阶段",
    );
  });
  it("checks the active plan again after waiting for the model", async () => {
    const t = conversation();
    llm
      .mockResolvedValueOnce(amend)
      .mockResolvedValueOnce(output("计划就绪"))
      .mockImplementationOnce(async () => {
        t.session.work!.planId = "new";
        return output({ action: "program_build", reason: "缺程序" });
      });
    await runTurn(t);
    expect(action).toHaveBeenCalledTimes(1);
    expect(t.session.events.find((x) => x.type === "problem")?.text).toContain(
      "已更改",
    );
  });
  it("keeps explicit plan-only and build-only modes and claimed grants outside the review", () => {
    const t = conversation();
    t.session.work!.planId = "replanned";
    t.target = "plan";
    expect(missingAction(t, ticket(), ["program_build"])).toBeUndefined();
    t.target = "build";
    expect(missingAction(t, ticket(), ["program_build"])?.action).toBe(
      "program_build",
    );
    t.session.work!.jobId = "compiled";
    expect(
      missingAction(t, ticket("ready"), ["request_confirmation"]),
    ).toBeUndefined();
    t.target = "deliver";
    expect(missingAction(t, ticket("ready"), [])).toBeUndefined();
    expect(
      missingAction(t, ticket("ready"), ["request_confirmation"])?.action,
    ).toBe("request_confirmation");
    t.session.events.push({
      approval: { jobId: "compiled", state: "claimed" },
    } as Frame);
    expect(
      missingAction(t, ticket("ready"), ["request_confirmation"]),
    ).toBeUndefined();
  });
});
