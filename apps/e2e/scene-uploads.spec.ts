import { expect, test } from "@playwright/test";
import { createHash, randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";

test("a private conveyor must supply its own checked GLB, never inherits executable skills from its type", async ({
  request,
}) => {
  test.setTimeout(70000);
  const path = "/api/scene-snapshots";
  const catalog = JSON.parse(
    await readFile("public/modles/index.json", "utf8"),
  );
  const asset = catalog.entries.find(
    (e: { deviceType: string }) => e.deviceType === "conveyor",
  );
  const original = await readFile("public" + asset.modelUrl);
  const previous = 20 + original.readUInt32LE(12);
  const gltf = JSON.parse(original.subarray(20, previous).toString());
  gltf.asset.generator = "local-workcell-" + randomUUID();
  const text = JSON.stringify(gltf),
    buf = Buffer.from(text);
  const model = Buffer.concat([
    original.subarray(0, 20),
    buf,
    Buffer.alloc((4 - (buf.length % 4)) % 4, 32),
    original.subarray(previous),
  ]);
  model.writeUInt32LE(model.length, 8);
  model.writeUInt32LE(model.length - original.length + previous - 20, 12);
  const sha256 = createHash("sha256").update(model).digest("hex");
  const data = {
    sceneId: "private",
    revision: 1,
    definitions: [
      {
        specId: "line",
        revision: "1",
        deviceType: "conveyor",
        asset: { sha256, assetId: "sha256-" + sha256 },
        spatialInterfaces: [],
      },
    ],
    instances: [
      {
        instanceId: "custom",
        specId: "line",
        specRevision: "1",
        transform: {
          position: [0, 0, 0],
          rotation: [0, 0, 0],
          scale: [1, 1, 1],
        },
      },
    ],
  };
  const snapshot = await (await request.post(path, { data })).json();
  expect(snapshot.missing).toEqual([sha256]);
  const job = {
    sceneId: data.sceneId,
    revision: data.revision,
    snapshotHash: snapshot.snapshotHash,
    clientRequestId: randomUUID(),
    order: "把工件输送到出口",
    mode: "plan",
  };
  const pre = await request.post("/api/jobs", { data: job });
  expect(pre.status()).toBe(400);
  const headers = {
    "x-ac-snapshot": snapshot.snapshotHash,
    "x-ac-model": sha256,
  };
  const corrupt = await request.put(path, { headers, data: original });
  expect(corrupt.status()).toBe(400);
  expect((await request.put(path, { headers, data: model })).status()).toBe(
    200,
  );
  expect((await (await request.post(path, { data })).json()).missing).toEqual(
    [],
  );
  const response = await (
    await request.post("/api/jobs", { data: job })
  ).json();
  expect(response.jobId).toBeTruthy();
  const root = "/api/jobs/" + response.jobId;
  const log = await (await request.get(root + "/events")).text();
  expect(log).toContain('"code":"CAPABILITY"');
  expect(log).not.toContain('"stage":"generate"');
  const result = await (await request.get(root + "/artifacts/result")).json();
  expect(result.views.map((v: { view: string }) => v.view)).toEqual([
    "top",
    "oblique",
  ]);
  expect(result.error.device).toBe("custom");
  expect(result.modelCalls).toEqual([]);
});
