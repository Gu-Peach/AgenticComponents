import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
test("cancellation, retry and clarification preserve the original attempts and isolate new versions", async ({
  request,
}) => {
  test.setTimeout(90000);
  const budget = await (await request.get("/api/jobs")).json();
  expect(Object.keys(budget).sort()).toEqual(["dashscope", "limit", "llm"]);
  expect(budget.limit).toBe(40);
  expect(budget.llm).toBeLessThanOrEqual(40);
  expect(budget.dashscope).toBeLessThanOrEqual(40);
  const entry = JSON.parse(
    await readFile("public/scene/index.json", "utf8"),
  ).entries.find((e: { id: string }) => e.id === "S08");
  const data = {
    sceneId: "S08",
    revision: 1,
    package: { id: "S08", bundleHash: entry.bundleSha256 },
  };
  const { snapshotHash } = await (
    await request.post("/api/scene-snapshots", { data })
  ).json();
  const input = {
    snapshotHash,
    sceneId: data.sceneId,
    revision: data.revision,
    mode: "plan",
    clientRequestId: crypto.randomUUID(),
    order: "分度焊接",
  };
  const { jobId } = await (
    await request.post("/api/jobs", { data: input })
  ).json();
  const url = (id: string) => "/api/jobs/" + id;
  const act = async (id: string, action: string, order?: string) =>
    (
      await request.post(url(id) + "/actions", { data: { action, order } })
    ).json();
  const read = async (id: string) =>
    (await request.get(url(id) + "/artifacts/result")).json();
  const end = async (id: string) => {
    const frames = await (await request.get(url(id) + "/events")).text();
    expect(frames.match(/"type":"end"/g)).toHaveLength(1);
    return read(id);
  };
  expect((await act(jobId, "cancel")).status).toBe("cancelled");
  expect((await end(jobId)).error.code).toBe("CANCELLED");
  const retried = await act(jobId, "retry");
  expect(retried.jobId).not.toBe(jobId);
  expect((await end(retried.jobId)).status).toBe("clarify");
  const fixed = await act(
    retried.jobId,
    "clarify",
    "将1件工件装夹在转台上并焊接，然后回到起点",
  );
  const result = await end(fixed.jobId);
  expect(result.status, result.error?.message).toBe("ready");
  expect(result.order.quantity).toBe(1);
  expect(result.parentJobId).toBe(retried.jobId);
  expect((await read(retried.jobId)).program).toBeUndefined();
  expect((await read(jobId)).status).toBe("cancelled");
  expect((await act(fixed.jobId, "cancel")).status).toBe("ready");
});

test("production route traces do not collect workspace jobs or model credentials", async () => {
  const { readdir } = await import("node:fs/promises");
  const root =
    process.env.AC_VALIDATION_BUILD === "1"
      ? ".next-acceptance/server/app/api"
      : ".next/server/app/api";
  const traces = (await readdir(root, { recursive: true })).filter((file) =>
    file.endsWith(".nft.json"),
  );
  expect(traces.length).toBeGreaterThan(0);
  for (const file of traces) {
    const trace = JSON.parse(await readFile(root + "/" + file, "utf8"));
    const sensitive = trace.files.filter((filename: string) =>
      /(?:^|[/\\])(?:\.agentic[/\\]|\.env(?:$|\.))/.test(filename),
    );
    expect(sensitive.length, file).toBe(0);
  }
});
