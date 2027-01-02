import { describe, it, expect, vi, afterEach } from "vitest";
import { randomUUID } from "node:crypto";
import { promptSchema, type Report } from "@/contracts/assistant";
import type { JobResult } from "@/contracts/jobs";
import type { Turn, Work } from "@/server/assistant/history";
import { available, definitions, invoke } from "@/server/assistant/tools";
import { understand, recordInterpretation } from "@/server/assistant/intake";
import { completion } from "@/server/assistant/model";
import {
  amendment,
  bindSelection,
  checkRepair,
  faultEvidence,
  mergeDraft,
  outcome,
  quantityEvidence,
} from "@/server/assistant/orders";
import cases from "../docs/development-plans/fixtures/019/cases.json";

vi.mock("@/server/assistant/model", () => ({ completion: vi.fn() }));
vi.mock("@/server/jobs", () => ({ domainJob: vi.fn(), domainResult: vi.fn() }));

function turn(text: string, work?: Work) {
  const p = promptSchema.parse({
    threadId: randomUUID(),
    turnId: randomUUID(),
    text,
    scene: {
      key: "abc",
      id: "floor",
      loaded: true,
      revision: 1,
      locked: false,
    },
    attach: true,
  });
  return {
    p,
    abort: new AbortController(),
    emit: vi.fn(),
    session: { id: p.threadId, events: [], work },
  } as unknown as Turn;
}
function reply(x: object) {
  return {
    content: JSON.stringify(x),
    calls: [],
    reasoning: "",
    fragments: 1,
    attemptId: randomUUID(),
  };
}
const order = {
  intent: "order",
  target: "deliver",
  summary: "交付用户指定批量",
};
const pending: Work = {
  key: "abc",
  order: "将3盘按类别分开交付。先给我工艺方案，暂不制作程序。",
  planId: "prior",
};
const source =
  "  invoke('p1', R1, 'pick', execution_limit_ms=1)\n  invoke('p2', R2, 'place')\n";
const job = {
  jobId: "j1",
  parentJobId: "prior",
  status: "ready",
  snapshotHash: "scene",
  orderHash: "o",
  program: { hash: "v1", source },
  compiled: { hash: "v1", pointsHash: "pts", goalHash: "goal" },
} as unknown as JobResult;
const fixed = {
  ...job,
  jobId: "j2",
  compiled: { ...job.compiled!, hash: "v2" },
  program: {
    ...job.program!,
    hash: "v2",
    source: source.replace(", execution_limit_ms=1", ""),
  },
};
const report: Report = {
  status: "failed",
  jobId: "j1",
  runId: "r1",
  programHash: "v1",
  delivered: 0,
  total: 3,
  unit: "件",
  tick: 2,
  fault: "Deadline exceeded: p1 (running)",
  resourcesReleased: true,
};
const failed: Work = { ...pending, jobId: "j1", trialLimitMs: 1 };
const model = vi.mocked(completion);
const classify = (t: Turn) =>
  understand(t, {
    billing: { threadId: t.p.threadId, turnId: t.p.turnId, stage: "intake" },
  });
afterEach(() => vi.clearAllMocks());

describe("ordinary composer and user constraints", () => {
  it("does not ask about changing a nonexistent order", async () => {
    const t = turn("1件缸体需要转移至另一条带的中心，保持稳定支承。");
    model
      .mockResolvedValueOnce(
        reply({
          intent: "clarify",
          target: "none",
          summary: "询问意图",
          question: "请问这是新建任务还是修改已有订单？",
        }),
      )
      .mockResolvedValueOnce(reply(order));
    expect((await classify(t)).intent).toBe("order");
    expect(model.mock.calls[1][0].messages[0].content).toContain("没有旧计划");
  });
  it("keeps physical units separate from identifiers, rack positions and separator sheets", () => {
    expect(quantityEvidence("到 C4.exit，第一列第2层，两张垫板")).toEqual([]);
    expect(
      quantityEvidence("5张板料、8盘成品、一张空托盘和这件毛坯"),
    ).toHaveLength(4);
    expect(mergeDraft("先装每盘十二件。总量待确认。", "6盘。")).toBe(
      "6盘。 先装每盘十二件。",
    );
  });
  it("retains explicit user restrictions", () => {
    expect(outcome(turn("请仅规划").p, "deliver")).toBe("plan");
    expect(outcome(turn("请生成程序，暂不运行").p, "deliver")).toBe("build");
    expect(outcome(turn("按单交付").p, "deliver")).toBe("deliver");
  });
  it("retries a truncated model packet before emitting or applying anything", async () => {
    const t = turn("请交付4件工件");
    model
      .mockRejectedValueOnce(Error("响应截断 · INCOMPLETE"))
      .mockResolvedValueOnce(reply(order));
    expect(await classify(t)).toMatchObject(order);
    expect(model).toHaveBeenCalledTimes(2);
    expect(t.emit).not.toHaveBeenCalled();
  });
  it("does not retry a cancellation", async () => {
    const t = turn("请交付4件");
    t.abort.abort();
    model.mockRejectedValueOnce(Error("响应截断 · INCOMPLETE"));
    await expect(classify(t)).rejects.toThrow();
    expect(model).toHaveBeenCalledTimes(1);
  });
  it("never treats a validation hint as a new order or question", async () => {
    const t = turn("拆分一盘来料，空盘送出。");
    model
      .mockResolvedValueOnce(
        reply({
          intent: "clarify",
          target: "none",
          summary: "需补量",
          question: "有多少件？",
        }),
      )
      .mockResolvedValueOnce(reply(order));
    expect(await classify(t)).toMatchObject(order);
    const second = model.mock.calls[1][0].messages;
    expect(second.at(-1)).toEqual({ role: "user", content: t.p.text });
    expect(second.filter((x) => x.role === "user")).toHaveLength(1);
    expect(second[0].content).toContain("订单已给出盘数");
    expect(second.some((x) => x.role === "assistant")).toBe(false);
  });
  it("retains the exact follow-up across a pre-execution HTTP 500", async () => {
    const t = turn("4瓶。", {
      key: "abc",
      order: "",
      draft: "倒置瓶子并送出。",
    });
    model
      .mockRejectedValueOnce(Error("模型服务返回 HTTP 500"))
      .mockResolvedValueOnce(reply(order));
    expect(await classify(t)).toMatchObject(order);
    for (const [options] of model.mock.calls) {
      expect(options.messages[0].content).toContain(t.session.work!.draft);
      expect(options.messages.at(-1)).toEqual({
        role: "user",
        content: "4瓶。",
      });
    }
  });
  it("accepts a corrected pallet order if the provider also echoes its target in the unused amendment field", async () => {
    const t = turn("1盘叠放的物料要分层清空，各层和盖板分别交付。");
    model
      .mockResolvedValueOnce(
        reply({
          intent: "clarify",
          target: "none",
          decision: "none",
          summary: "询问数量",
          question: "请问这1盘叠放物料总共有多少件？",
        }),
      )
      .mockResolvedValueOnce(
        reply({ ...order, decision: "deliver", question: "" }),
      );
    expect(await classify(t)).toMatchObject({ ...order, decision: "none" });
    expect(model).toHaveBeenCalledTimes(2);
  });
  it("still rejects an unknown decision when the model is actually changing the order", async () => {
    const t = turn("总量改成2盘，按新条件交付。", pending);
    const edit = { intent: "amend", target: "deliver", summary: "更改数量" };
    model
      .mockResolvedValueOnce(reply({ ...edit, decision: "deliver" }))
      .mockResolvedValueOnce(reply({ ...edit, decision: "replan" }));
    expect(await classify(t)).toMatchObject({ ...edit, decision: "replan" });
    expect(model).toHaveBeenCalledTimes(2);
  });
  it("asks for missing production quantity without inventing a plan", async () => {
    const t = turn("需要空盘装满后送出");
    model.mockResolvedValueOnce(reply(order)).mockResolvedValueOnce(
      reply({
        intent: "clarify",
        target: "none",
        summary: "缺少盘数",
        question: "需要几盘？",
      }),
    );
    expect(recordInterpretation(t, await classify(t))).toBe(true);
    expect(t.session.work?.draft).toBe(t.p.text);
    expect(t.session.work?.planId).toBeUndefined();
    expect(t.emit).toHaveBeenCalledWith({
      type: "clarification.required",
      text: "需要几盘？",
    });
  });
  it("never applies a business edit based on a read-only answer", () => {
    const t = turn("请解释这项工艺", pending);
    recordInterpretation(t, {
      intent: "read",
      target: "none",
      summary: "查询",
    });
    expect(available(t)).toContain("plan_inspect");
    expect(available(t)).not.toContain("order_amend");
    expect(available(t)).not.toContain("plan_create");
  });
  it("restricts outlet choices to a delegated split and rejects unobserved assignments", () => {
    const t = turn("向一条线交付4瓶");
    t.seenActors = new Set(["R1", "C3", "C4"]);
    t.outlets = ["C3"];
    t.candidates = ["R1"];
    t.interpretation = { intent: "order", target: "deliver", summary: "交付" };
    const schema = () => JSON.stringify(definitions(["plan_create"], t));
    expect(schema()).not.toContain("outletA");
    t.p.text = "分别选择不同出料口";
    t.outlets = ["C3", "C4"];
    expect(schema()).toContain("outletA");
    expect(() => bindSelection(t.p.text, { actor: "R2" }, t)).toThrow(/现场/);
    expect(() =>
      bindSelection(t.p.text, { actor: "R1", outletA: "C3", outletB: "C3" }, t),
    ).toThrow(/不同/);
    t.pairing = { a: "C4", b: "C3", nearM: 1, crossM: 3 };
    expect(() =>
      bindSelection(t.p.text, { actor: "R1", outletA: "C3", outletB: "C4" }, t),
    ).toThrow(/跨带/);
    const sel = { actor: "R1", outletA: "C4", outletB: "C3" };
    expect(JSON.parse(bindSelection(t.p.text, sel, t)).requirements).toEqual({
      required_actor: "R1",
      delivery_targets: { A: "C4.exit", B: "C3.exit" },
    });
    expect(() =>
      bindSelection("A类送到C3.exit，B类送到C4.exit", sel, t),
    ).toThrow(/未授权/);
    expect(
      JSON.parse(bindSelection("A类送到C4.exit，B类送到C3.exit", sel, t))
        .requirements,
    ).toEqual({ required_actor: "R1" });
  });
  it("requires an observed eligible actor before creating a new order", async () => {
    const t = turn("交付两盘");
    t.interpretation = { intent: "order", target: "deliver", summary: "交付" };
    await expect(invoke(t, "plan_create", { actor: "R1" })).rejects.toThrow(
      /现场查询/,
    );
    t.candidates = ["R2"];
    await expect(invoke(t, "plan_create", { actor: "R1" })).rejects.toThrow(
      /候选/,
    );
  });
});

describe("versioned amendment", () => {
  it("does not change delivery units or totals for a deadline-only order amendment", () => {
    for (const change of cases.cases.filter(
      (c) => c.mode === "D" && c.expected.change === "deadline",
    )) {
      const initial = cases.cases.find(
        (c) => c.sceneId === change.sceneId && c.mode === "A",
      )!;
      expect(change.expected, change.caseId).toMatchObject({
        total: initial.expected.total,
        unit: initial.expected.unit,
      });
    }
  });
  it("reuses only a metadata change and keeps the original plan", () => {
    expect(amendment(pending, "把标签换成一车间", "reuse").order).toBe(
      pending.order,
    );
    for (const change of [
      "备注改为急件，改到东区",
      "备注改为甲，数量改成4盘",
      "改成4盘",
    ]) {
      expect(() => amendment(pending, change, "reuse")).toThrow();
    }
  });
  it("keeps original selection and unit when changing volume", () => {
    const w = {
      ...pending,
      submitted: JSON.stringify({
        instruction: pending.order,
        requirements: { required_actor: "R4", pallet_count: 3 },
      }),
    };
    const out = amendment(w, "变更为4盘", "replan");
    expect(out.order).toBe("将4盘按类别分开交付。");
    expect(JSON.parse(out.submitted).requirements).toEqual({
      count: 4,
      required_actor: "R4",
      pallet_count: 4,
    });
    expect(() => amendment(w, "改成5件", "replan")).toThrow(/单位/);
  });
  it("rejects ambiguous or invalid constraints", () => {
    for (const change of [
      "改成0盘",
      "改成-5盘",
      "改成1.5盘",
      "改成2盘，首个设备动作时限为1秒",
      "运输时限改为5秒",
      "首个动作时限为86401秒",
    ]) {
      expect(() => amendment(pending, change, "replan"), change).toThrow();
    }
  });
  it("repairs invalid model decisions through a second model request", async () => {
    const t = turn("总量改为4盘，其他要求不变", pending);
    const base = { intent: "amend", target: "deliver", summary: "更新数量" };
    model
      .mockResolvedValueOnce(reply({ ...base, decision: "reuse" }))
      .mockResolvedValueOnce(reply({ ...base, decision: "replan" }));
    expect((await classify(t)).decision).toBe("replan");
    expect(model).toHaveBeenCalledTimes(2);
  });
  it("covers each independent scene and preserves the per-scene change contract", () => {
    expect(new Set(cases.cases.map((c) => c.caseId)).size).toBe(121);
    for (const mode of ["A", "B", "C", "D", "E"])
      expect(
        new Set(
          cases.cases.filter((c) => c.mode === mode).map((c) => c.sceneId),
        ).size,
      ).toBe(24);
    for (const c of cases.cases.filter((x) => x.mode === "D")) {
      const w = { ...pending, order: c.messages[0] };
      expect(amendment(w, c.messages[1], "reuse").order).toBe(w.order);
      const out = amendment(w, c.messages[2], "replan");
      const req = JSON.parse(out.submitted).requirements;
      expect(
        c.expected.change === "quantity" ? req.count : req.first_action_ms,
      ).toBe(c.expected.value);
      expect(out.order).not.toContain("暂不制作程序");
    }
  });
});

describe("bounded recovery", () => {
  it("requires the matching stopped program, no partial delivery and an unconsumed temporary override", () => {
    expect(faultEvidence(failed, report, source)?.node).toBe("p1");
    for (const other of [
      { resourcesReleased: false },
      { delivered: 1 },
      { status: "cancelled" },
      { jobId: "old" },
      { fault: "grasp failed" },
      { fault: "Deadline exceeded: p1 (waiting_acceptance)" },
      { fault: "Deadline exceeded: p2 (running)" },
    ]) {
      expect(
        faultEvidence(failed, { ...report, ...other }, source),
      ).toBeUndefined();
    }
    expect(
      faultEvidence({ ...failed, trialLimitMs: undefined }, report, source),
    ).toBeUndefined();
    expect(
      faultEvidence(
        {
          ...failed,
          revision: {
            jobId: "old",
            runId: "old",
            node: "p1",
            before: "1",
            after: "def",
          },
        },
        report,
        source,
      ),
    ).toBeUndefined();
    expect(faultEvidence(failed, report, source + source)).toBeUndefined();
  });
  it("protects late or unsupported repair requests", async () => {
    const t = turn("仿真已结束", failed);
    t.p.failureRun = "r1";
    expect(available(t)).not.toContain("program_revise");
    await expect(
      invoke(t, "program_revise", {
        strategy: "restore_contract",
        node: "p1",
        reason: "限时",
      }),
    ).rejects.toThrow(/同版/);
    t.diagnosed = "r1";
    expect(available(t)).toEqual(expect.arrayContaining(["program_revise"]));
    expect(available(t)).not.toContain("request_confirmation");
    expect(
      await invoke(t, "program_revise", {
        strategy: "hold",
        reason: "需要人工核对",
      }),
    ).toMatchObject({ wait: "blocked" });
  });
  it("allows exactly the one-line correction and requires a new version under the same plan", () => {
    expect(() => checkRepair(job, fixed, "p1", 1)).not.toThrow();
    for (const other of [
      {
        program: {
          ...fixed.program,
          source: fixed.program.source.replace("place", "skip"),
        },
      },
      { parentJobId: "q" },
      { snapshotHash: "x" },
      { compiled: { ...fixed.compiled, goalHash: "x" } },
      { compiled: { ...fixed.compiled, pointsHash: "x" } },
      { compiled: { ...fixed.compiled, hash: "other" } },
      { jobId: job.jobId },
    ]) {
      expect(() =>
        checkRepair(job, { ...fixed, ...other } as JobResult, "p1", 1),
      ).toThrow();
    }
  });
});
