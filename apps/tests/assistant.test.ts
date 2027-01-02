import { describe, it, expect, vi, afterEach, beforeEach } from "vitest";
import { randomUUID } from "node:crypto";
import { mkdtempSync, rmSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { dataFrames } from "@/lib/eventStream";
import {
  actionSchema,
  promptSchema,
  type Approval,
} from "@/contracts/assistant";
import {
  safeQuery,
  publicLink,
  checkFree,
  search,
} from "@/server/assistant/search";
import {
  available,
  definitions,
  validate,
  scopeOf,
} from "@/server/assistant/tools";
import { completion } from "@/server/assistant/model";
import { act } from "@/server/assistant/service";
import {
  begin,
  askBrowser,
  emit,
  finish,
  live,
  session,
  history,
  remove,
} from "@/server/assistant/history";
import { attempts, reserve, root, publishFile } from "@/server/assistant/usage";

import type { JobResult } from "@/contracts/jobs";

vi.mock("@/server/assistant/usage", async (importOriginal) => {
  const mod = await importOriginal<typeof import("@/server/assistant/usage")>();
  return { ...mod, root: mkdtempSync(join(tmpdir(), "ac-chat-test-")) };
});
const domain = vi.hoisted(() => ({
  domainResult: vi.fn(),
  domainJob: vi.fn(),
  action: vi.fn(),
}));
it("delivers browser failures without a value instead of losing the client acknowledgement", async () => {
  const t = getTurn();
  let callId = "";
  t.session.listeners.add((e) => {
    if (e.type === "client.request") callId = e.callId!;
  });
  const answer = askBrowser(t, "runtime.status");
  const wire = JSON.stringify({
    type: "respond",
    callId,
    error: "尚未运行",
    value: undefined,
  });
  const a = actionSchema.parse(JSON.parse(wire));
  const check = expect(answer).rejects.toThrow("尚未运行");
  await act(t.session, t.page, t.p.turnId, a);
  await check;
  expect(t.pending.size).toBe(0);
  finish(t);
});
it("does not query a live run before the new program has been confirmed", () => {
  const t = getTurn("生成并运行", { scope: "run" }),
    jobId = randomUUID();
  t.session.work = { key, jobId, planId: randomUUID(), order: t.p.text };
  t.emit({
    type: "job.result",
    job: { jobId, status: "ready", order: t.p.text, points: 1, segments: 0 },
  });
  const names = available(t);
  expect(names).toContain("request_confirmation");
  expect(names).not.toContain("runtime_status");
  expect(names).not.toContain("runtime_diagnose");
  finish(t);
});
describe("018 · 文件发布", () => {
  it("retries the same temporary file after a sharing violation", () => {
    const move = vi
      .fn()
      .mockImplementationOnce(() => {
        throw Object.assign(Error("locked"), { code: "EPERM" });
      })
      .mockImplementationOnce(() => {
        throw Object.assign(Error("busy"), { code: "EBUSY" });
      })
      .mockReturnValue(undefined);
    publishFile("file.tmp", "file.json", move);
    expect(move.mock.calls).toEqual(
      Array.from({ length: 3 }, () => ["file.tmp", "file.json"]),
    );
  });
  it("surfaces permanent failures without retrying the producer", () => {
    const move = vi.fn(() => {
      throw Object.assign(Error("full"), { code: "ENOSPC" });
    });
    expect(() => publishFile("file.tmp", "file.json", move)).toThrow("full");
    expect(move).toHaveBeenCalledTimes(1);
  });
});
vi.mock("@/server/jobs", () => domain);
const key = "work:1",
  owner = randomUUID(),
  page = randomUUID();
const getTurn = (text = "你好", extra: Record<string, unknown> = {}) => {
  const threadId = randomUUID();
  return begin(
    session(owner, threadId, true),
    page,
    promptSchema.parse({
      threadId,
      turnId: randomUUID(),
      text,
      scene: { key, id: "S01", loaded: true, revision: 1, locked: false },
      attach: true,
      ...extra,
    }),
  );
};
const fake = (...items: unknown[]) =>
  new Response(
    items
      .map(
        (i) =>
          "data: " +
          (typeof i === "string" ? i : JSON.stringify(i)) +
          "\r\n\r\n",
      )
      .join(""),
  );
const delta = (v: object, finish: string | null = null) => ({
  choices: [{ index: 0, delta: v, finish_reason: finish }],
});
const signal = () => new AbortController().signal;
const folders = new Set<string>();
const bill = () => {
  const threadId = randomUUID();
  folders.add("chat-" + threadId);
  return { threadId, turnId: randomUUID(), stage: "text" };
};
beforeEach(() => {
  // Unit protocol fixtures. No live requests, credentials or production quota.
  vi.stubEnv("LLM_BASE_URL", "https://test.invalid");
  vi.stubEnv("LLM_API_KEY", "fixture");
  vi.stubEnv("LLM_MODEL", "qwen4-35b-a3b");
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("no network")));
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});
import { afterAll } from "vitest";
afterAll(() => {
  if (root.startsWith(join(tmpdir(), "ac-chat-test-")))
    rmSync(root, { recursive: true, force: true });
  for (const f of folders)
    rmSync(join(process.cwd(), ".agentic", "assistant", "usage", f), {
      recursive: true,
      force: true,
    });
});

describe("018 · 边界与角色", () => {
  it("keeps greetings and read-only questions out of the pipeline", () => {
    for (const text of [
      "你好",
      "为什么刚才没运行",
      "列出有哪些设备",
      "解释这个报错",
    ]) {
      const t = getTurn(text);
      expect(scopeOf(t.p)).toBe("read");
      expect(available(t)).not.toContain("plan_create");
      finish(t);
    }
  });
  it("requires explicit scene access and excludes writes while locked", () => {
    const t = getTurn("规划订单", { attach: false });
    expect(available(t)).toEqual([]);
    t.p.attach = true;
    t.p.scene.locked = true;
    expect(available(t)).toContain("runtime_status");
    expect(available(t)).not.toContain("program_build");
  });
  it("never accepts parameters or tool names outside the declaration", () => {
    const names = available(getTurn("请规划三盘订单"));
    expect(definitions(names).map((x) => x.function.name)).toContain(
      "plan_create",
    );
    expect(() => validate("program_build", {}, names)).toThrow();
    expect(() =>
      validate("plan_create", { snapshotHash: "override" }, names),
    ).toThrow();
    expect(() => validate("scene_inspect", { filter: 7 }, names)).toThrow();
    expect(() => validate("arbitrary", {}, names)).toThrow();
  });
  it("keeps planned, ready and approved separate", () => {
    const t = getTurn("只规划三盘");
    t.session.work = { key, planId: randomUUID(), order: "三盘" };
    expect(available(t)).not.toContain("program_build");
    t.p.scope = "build";
    expect(available(t)).not.toContain("program_build");
    t.p.reuse = true;
    expect(available(t)).toContain("program_build");
    t.session.work.jobId = randomUUID();
    expect(available(t)).not.toContain("request_confirmation");
    t.p.scope = "run";
    t.p.reuse = true;
    expect(available(t)).toContain("request_confirmation");
    t.p.scene.key = "another";
    expect(available(t)).not.toContain("request_confirmation");
  });
  it("allows only one confirmation and rejects different tabs and revisions", async () => {
    const t = getTurn("开始运行");
    const a: Approval = {
      state: "pending",
      expires: Date.now() + 10000,
      id: randomUUID(),
      jobId: randomUUID(),
      sceneId: "S01",
      revision: 1,
      programHash: "a".repeat(64),
      snapshotHash: "b".repeat(64),
      goalHash: "c".repeat(64),
      order: "三盘",
    };
    const s = t.session,
      tid = t.p.turnId;
    s.approval = { ...a, page, turnId: tid };
    s.work = { key, jobId: a.jobId, order: a.order };
    const request = {
      type: "confirm" as const,
      id: a.id,
      key,
      jobId: a.jobId,
      programHash: a.programHash,
      snapshotHash: a.snapshotHash,
    };
    domain.domainResult.mockResolvedValue({
      jobId: a.jobId,
      sceneId: "S01",
      revision: 1,
      status: "ready",
      snapshotHash: a.snapshotHash,
      program: { hash: a.programHash },
      compiled: { hash: a.programHash, goalHash: a.goalHash },
    } as unknown as JobResult);
    await expect(act(s, randomUUID(), tid, request)).rejects.toThrow();
    await expect(
      act(s, page, tid, { ...request, key: "stale" }),
    ).rejects.toThrow();
    expect(
      (
        await Promise.allSettled([
          act(s, page, tid, request),
          act(s, page, tid, request),
        ])
      ).filter((r) => r.status === "fulfilled"),
    ).toHaveLength(1);
    expect(s.approval.state).toBe("claimed");
  });
  it("separates stopping a response from cancelling a specific job", async () => {
    const t = getTurn();
    t.jobId = randomUUID();
    await expect(
      act(t.session, page, t.p.turnId, { type: "cancel", jobId: randomUUID() }),
    ).rejects.toThrow();
    await act(t.session, page, t.p.turnId, { type: "stop" });
    expect(t.abort.signal.aborted).toBe(true);
    expect(domain.action).not.toHaveBeenCalled();
  });
});
describe("018 · SSE 与会话", () => {
  it("handles split Chinese UTF-8, comments, CRLF and combined lines", async () => {
    const source = new TextEncoder().encode(
      ": ping\r\nid: 8\r\ndata: 中文\r\ndata: 第二行\r\n\r\ndata: [DONE]\n\n",
    );
    const data = new ReadableStream({
      start(c) {
        for (const b of source) c.enqueue(Uint8Array.of(b));
        c.close();
      },
    });
    const seen = [];
    for await (const d of dataFrames(data)) seen.push(d);
    expect(seen).toEqual(["中文\n第二行", "[DONE]"]);
  });
  it("pairs interleaved arguments and a trailing usage frame, billing once", async () => {
    const billing = bill(),
      tokens: string[] = [];
    vi.mocked(fetch).mockResolvedValueOnce(
      fake(
        delta({ content: "读取" }),
        delta({
          tool_calls: [
            {
              index: 0,
              id: "a",
              function: { name: "device_describe", arguments: '{"device":"' },
            },
            {
              index: 1,
              id: "b",
              function: { name: "device_describe", arguments: '{"device":"R2' },
            },
          ],
        }),
        delta(
          {
            tool_calls: [
              { index: 1, function: { arguments: '"}' } },
              { index: 0, function: { arguments: 'R1"}' } },
            ],
          },
          "tool_calls",
        ),
        { choices: [], usage: { total_tokens: 18 } },
        "[DONE]",
      ),
    );
    const result = await completion({
      messages: [],
      billing,
      signal: signal(),
      delta: (x) => tokens.push(x),
    });
    expect(
      result.calls.map((c) => JSON.parse(c.function.arguments).device),
    ).toEqual(["R1", "R2"]);
    expect(tokens.join("")).toBe("读取");
    expect(attempts("chat-" + billing.threadId)).toHaveLength(1);
  });
  it("rejects incomplete streams and invalid JSON before any tool is usable", async () => {
    for (const frame of [
      delta({ content: "片段" }),
      delta(
        {
          tool_calls: [
            {
              id: "a",
              index: 0,
              function: { name: "scene_inspect", arguments: "{" },
            },
          ],
        },
        "tool_calls",
      ),
    ]) {
      const billing = bill();
      vi.mocked(fetch).mockResolvedValueOnce(fake(frame));
      await expect(
        completion({ messages: [], billing, signal: signal() }),
      ).rejects.toThrow();
      expect(attempts("chat-" + billing.threadId)[0].outcome).toBe("failed");
    }
  });
  it("cancellation before dispatch never reserves a slot", async () => {
    const billing = bill();
    await expect(
      completion({ messages: [], billing, signal: AbortSignal.abort() }),
    ).rejects.toThrow();
    expect(attempts("chat-" + billing.threadId)).toEqual([]);
  });
  it("does not persist temporary fields and restores from ordered cursors", async () => {
    const t = getTurn(),
      s = t.session,
      threadId = s.id;
    t.emit({ type: "thinking.delta", text: "temporary_placeholder" });
    t.emit({ type: "message.delta", text: "已读取" });
    finish(t);
    expect(history(owner).some((h) => h.id === s.id)).toBe(true);
    expect(() => session(randomUUID(), threadId)).toThrow();
    const r = await live(s, page, 1, signal()).text();
    expect(r).toContain("已读取");
    expect(r).not.toContain("temporary_placeholder");
    expect(s.events.map((e) => e.seq)).toEqual([1, 2, 3]);
    expect(
      readFileSync(join(root, "threads", owner, s.id + ".json"), "utf8"),
    ).not.toContain("temporary_placeholder");
    expect(() => live(s, page, 8, signal())).toThrow();
    remove(s);
  });
  it("simulates a stale active response without reissuing a paid call", async () => {
    const t = getTurn();
    expect(() => begin(t.session, page, t.p)).toThrow();
    emit(t.session, t.p.turnId, key, { type: "message.delta", text: "done" });
    finish(t);
    expect(fetch).not.toHaveBeenCalled();
  });
});
describe("018 · 计量与免费联网", () => {
  it("accepts a nullable Researcher cap only with usable free credits and zero PAYGO usage", () => {
    const key = { usage: 0, limit: null };
    const account = {
      current_plan: "Researcher",
      plan_usage: 0,
      plan_limit: 1000,
      paygo_limit: null,
      paygo_usage: 0,
    };
    expect(checkFree({ key, account })).toBe(1000);
    expect(checkFree({ key: { usage: 1, limit: 2 }, account })).toBe(1);
    for (const change of [
      { current_plan: "Bootstrap" },
      { plan_usage: 1000 },
      { plan_usage: -1 },
      { paygo_usage: 1 },
      { paygo_limit: 1 },
      { paygo_limit: undefined },
    ])
      expect(() =>
        checkFree({ key, account: { ...account, ...change } }),
      ).toThrow();
    expect(() => checkFree({ key: { usage: 2, limit: 2 }, account })).toThrow();
  });
  it("separates 45 independent turns from the previous global 40-call ceiling", () => {
    const base = bill();
    for (let i = 0; i < 45; i++) {
      const a = reserve({ ...base, turnId: randomUUID() }, "qwen4-35b-a3b");
      a.item.outcome = "ok";
      a.finish();
    }
    expect(attempts("chat-" + base.threadId)).toHaveLength(45);
  });
  it("blocks at the configured limit for one turn without resetting prior calls", () => {
    vi.stubEnv("AC_ASSISTANT_TURN_LIMIT", "2");
    const b = bill();
    reserve(b, "qwen4-35b-a3b");
    reserve(b, "qwen4-35b-a3b");
    expect(() => reserve(b, "qwen4-35b-a3b")).toThrow("上限");
  });
  it("blocks sensitive terms, untrusted URLs, paygo and exhausted plans", () => {
    for (const q of ["S01 工单", "private/key", "内部标识 R1", "订单信息"])
      expect(() => safeQuery(q)).toThrow();
    for (const url of [
      "http://example.com",
      "javascript:alert(1)",
      "https://localhost",
      "https://127.0.0.1",
      "https://user:pass@example.com",
    ])
      expect(publicLink(url)).toBeUndefined();
    expect(() => checkFree({})).toThrow();
    const cfg = {
      key: { usage: 0, limit: 1 },
      account: {
        current_plan: "Researcher",
        plan_usage: 1,
        plan_limit: 2,
        paygo_usage: 0,
        paygo_limit: 0,
      },
    };
    expect(checkFree(cfg)).toBe(1);
    expect(() =>
      checkFree({ ...cfg, account: { ...cfg.account, paygo_limit: 1 } }),
    ).toThrow();
    expect(() => checkFree({ ...cfg, key: { usage: 1, limit: 1 } })).toThrow();
  });
  it("keeps free usage checks, fixed basic query and unique verified links separate", async () => {
    vi.stubEnv("TAVILY_API_KEY", "fixture");
    const a = {
      key: { usage: 0, limit: 1 },
      account: {
        current_plan: "Researcher",
        plan_usage: 0,
        plan_limit: 1,
        paygo_limit: 0,
        paygo_usage: 0,
      },
    };
    const hit = {
      title: "公开材料",
      url: "https://example.org/article",
      content: "<b>说明</b>",
    };
    vi.mocked(fetch)
      .mockResolvedValueOnce(Response.json(a))
      .mockResolvedValueOnce(
        Response.json({
          results: [hit, hit, { ...hit, url: "file:///private" }],
          usage: { credits: 1 },
        }),
      );
    const r = search("通用输送带", signal());
    await expect(search("并发", signal())).rejects.toThrow("正在进行");
    const result = await r;
    expect(result.rows).toHaveLength(1);
    expect(result.rows[0].detail).not.toContain("<b>");
    expect(
      JSON.parse(String(vi.mocked(fetch).mock.calls[1][1]?.body)),
    ).toMatchObject({ auto_parameters: false, search_depth: "basic" });
  });
  it("makes no request if free search is not configured", async () => {
    vi.stubEnv("TAVILY_API_KEY", "");
    await expect(search("通用输送带", signal())).rejects.toThrow("未配置");
    expect(fetch).not.toHaveBeenCalled();
  });
});
