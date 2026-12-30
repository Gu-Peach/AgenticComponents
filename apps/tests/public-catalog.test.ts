import { describe, it, expect, vi, afterEach } from "vitest";
import { readFileSync } from "node:fs";
import {
  catalogIndexSchema,
  sceneModelIndexSchema,
} from "../src/contracts/catalog";
import {
  fetchPublicDefinition,
  fetchSceneModelCatalog,
} from "../src/services/PublicModelCatalog";
import { parseProject } from "../src/validation/contracts";
import { useWorkspace } from "../src/stores/workspace";
import {
  addPublicAsset,
  refreshPublicCatalog,
  upgradeModelContract,
} from "../src/commands/workspaceCommands";
import { projectRepository } from "../src/services/BrowserProjectRepository";
import { createEmptyProject, instantiate } from "@/domain/catalog";
import { normalizeDeviceSpec } from "@/domain/normalizeDeviceSpec";
const index = JSON.parse(readFileSync("public/modles/index.json", "utf8"));
const entry = index.entries[0];
function serve() {
  vi.stubGlobal(
    "fetch",
    vi.fn(
      async (url: string) =>
        new Response(readFileSync(`public${decodeURIComponent(url)}`)),
    ),
  );
}
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
describe("public model packages", () => {
  it("loads the real schema including import transform and spatial interfaces", async () => {
    serve();
    const d = await fetchPublicDefinition(entry);
    expect(d.specId).toBe("Conveyor_aankws");
    expect(d.asset.importTransform?.scale).toEqual([1, 1, 1]);
    expect(d.spatialInterfaces?.map((p) => p.interface_id)).toEqual([
      "end_negative_x",
      "end_positive_x",
      "mount_base",
    ]);
    expect(
      d.spatialInterfaces?.find((p) => p.interface_id === "mount_base")
        ?.local_frame,
    ).toBeDefined();
  });
  it("rejects traversal and duplicate IDs", () => {
    expect(() =>
      catalogIndexSchema.parse({
        ...index,
        entries: [{ ...entry, modelUrl: "/modles/../secret.glb" }],
      }),
    ).toThrow();
    expect(() =>
      catalogIndexSchema.parse({ ...index, entries: [entry, entry] }),
    ).toThrow();
  });
  it("rejects a mismatched hash", async () => {
    serve();
    await expect(
      fetchPublicDefinition({ ...entry, schemaSha256: "0".repeat(64) }),
    ).rejects.toThrow("哈希");
  });
  it("inserts atomically and reuses stored model bytes for a second instance", async () => {
    serve();
    useWorkspace.getState().initialize();
    const blobs = new Map<string, Blob>();
    vi.spyOn(projectRepository, "getAsset").mockImplementation(async (id) =>
      blobs.get(id),
    );
    vi.spyOn(projectRepository, "putAsset").mockImplementation(
      async (id, b) => {
        blobs.set(id, b);
      },
    );
    await addPublicAsset(entry);
    await addPublicAsset(entry);
    const p = useWorkspace.getState().project!;
    expect(p.definitions.filter((d) => d.specId === entry.specId)).toHaveLength(
      1,
    );
    expect(p.instances.filter((i) => i.specId === entry.specId)).toHaveLength(
      2,
    );
    expect(blobs.size).toBe(1);
    expect(p.assets[0].size).toBeGreaterThan(0);
  });
  it("does not commit an insertion if its project changed while awaiting the model", async () => {
    serve();
    useWorkspace.getState().initialize();
    vi.spyOn(projectRepository, "getAsset").mockImplementation(async () => {
      useWorkspace.getState().initialize();
      return undefined;
    });
    vi.spyOn(projectRepository, "putAsset").mockResolvedValue();
    await expect(addPublicAsset(entry)).rejects.toThrow("场景已改变");
    expect(
      useWorkspace
        .getState()
        .project!.definitions.some((d) => d.specId === entry.specId),
    ).toBe(false);
  });
  it("does not steal a later asset selection when an earlier insertion completes", async () => {
    serve();
    useWorkspace.getState().initialize();
    vi.spyOn(projectRepository, "getAsset").mockImplementation(async () => {
      useWorkspace.getState().selectAsset("keep-this-selection");
      return undefined;
    });
    vi.spyOn(projectRepository, "putAsset").mockResolvedValue();
    await addPublicAsset(entry);
    expect(useWorkspace.getState().selectedAsset).toBe("keep-this-selection");
    expect(useWorkspace.getState().addingAsset).toBeNull();
  });
});

describe("scene-building model catalog", () => {
  it("upgrades an old catalog placeholder as a unit and never drops incompatible overrides", async () => {
    serve();
    const entries = await fetchSceneModelCatalog();
    const e = entries.find((m) => m.id === "flat-belt-1500x626")!;
    const old = normalizeDeviceSpec(
      JSON.parse(
        readFileSync("public/modles/conveyor/default-template.json", "utf8"),
      ),
    );
    old.specId = e.specId;
    old.asset = {
      sha256: e.modelSha256,
      assetId: "sha256-" + e.modelSha256,
      sourceUrl: e.modelUrl,
    };
    const p = createEmptyProject();
    p.definitions = [old];
    p.instances = [instantiate(old, 0), instantiate(old, 1)];
    p.instances[0].paramOverrides = { speed_mps: 0.37 };
    p.instances[1].paramOverrides = { length_m: 4 };
    useWorkspace.getState().initialize(p);
    useWorkspace.setState({ publicEntries: entries });
    await expect(upgradeModelContract(old.specId)).rejects.toThrow("length_m");
    expect(useWorkspace.getState().project).toBe(p);
    useWorkspace
      .getState()
      .updateInstance(p.instances[1].instanceId, { paramOverrides: {} });
    await upgradeModelContract(old.specId);
    const next = useWorkspace.getState().project!;
    expect(next.definitions[0].template).toBe(false);
    expect(next.definitions[0].spatialInterfaces).toHaveLength(3);
    expect(next.instances.map((i) => i.specRevision)).toEqual([
      e.revision,
      e.revision,
    ]);
    expect(next.instances.map((i) => i.transform)).toEqual(
      p.instances.map((i) => i.transform),
    );
    expect(next.instances[0].paramOverrides.speed_mps).toBe(0.37);
  });
  it("loads a separate contract per model, without downloading GLBs on selection", async () => {
    serve();
    const models = await fetchSceneModelCatalog();
    const index = JSON.parse(
      readFileSync("public/modles/scene-models.json", "utf8"),
    );
    expect(models).toHaveLength(index.entries.length);
    const belts = models.filter((e) => e.deviceType === "conveyor").slice(0, 2);
    const [first, second] = await Promise.all(belts.map(fetchPublicDefinition));
    expect(first.specId).not.toBe(second.specId);
    expect(first.template).toBe(false);
    expect(first.source?.device_spec_id).toBe(first.specId);
    expect(first.spatialInterfaces?.map((p) => p.interface_id)).toEqual(
      expect.arrayContaining([
        "mount_base",
        "end_negative_x",
        "end_positive_x",
      ]),
    );
    expect(first.asset.sourceUrl).toBe(belts[0].modelUrl);
    expect(first.paramsSchema.width_m.default).not.toBe(
      second.paramsSchema.width_m.default,
    );
    first.spatialInterfaces!.length = 0;
    expect(
      (await fetchPublicDefinition(belts[0])).spatialInterfaces,
    ).toHaveLength(3);
    expect(vi.mocked(fetch).mock.calls.map(([url]) => url)).toEqual([
      "/modles/scene-models.json",
      ...belts.map((b) => b.schemaUrl),
    ]);
  });

  it("rejects cross-wired contracts and retries failed reads without falling back to a type template", async () => {
    serve();
    const raw = JSON.parse(
      readFileSync("public/modles/scene-models.json", "utf8"),
    );
    const [a, b] = raw.entries;
    expect(() =>
      sceneModelIndexSchema.parse({
        ...raw,
        entries: [{ ...a, schemaUrl: b.schemaUrl }],
      }),
    ).toThrow();
    const [first, second] = await fetchSceneModelCatalog();
    await expect(
      fetchPublicDefinition({
        ...first,
        schemaUrl: second.schemaUrl,
        schemaSha256: second.schemaSha256,
      }),
    ).rejects.toThrow("目录");
    await expect(
      fetchPublicDefinition({ ...first, modelSha256: second.modelSha256 }),
    ).rejects.toThrow("目录");
    vi.mocked(fetch).mockResolvedValueOnce(new Response("bad contract"));
    await expect(fetchPublicDefinition(first)).rejects.toThrow("哈希");
    expect((await fetchPublicDefinition(first)).specId).toBe(first.specId);
  });

  it("reuses the GLB for repeated drops and preserves different models and placement across serialization", async () => {
    serve();
    useWorkspace.getState().initialize();
    const [first, second] = (await fetchSceneModelCatalog()).filter(
      (e) => e.deviceType === "agv",
    );
    const blobs = new Map<string, Blob>();
    vi.spyOn(projectRepository, "getAsset").mockImplementation(async (id) =>
      blobs.get(id),
    );
    vi.spyOn(projectRepository, "putAsset").mockImplementation(
      async (id, blob) => {
        blobs.set(id, blob);
      },
    );
    await addPublicAsset(first);
    await addPublicAsset(second);
    await addPublicAsset(first, [4, 0, -6]);
    const project = parseProject(
      JSON.parse(JSON.stringify(useWorkspace.getState().project)),
    );
    expect(project.instances.slice(-3).map((i) => i.specId)).toEqual([
      first.specId,
      second.specId,
      first.specId,
    ]);
    expect(project.instances.at(-1)?.transform.position).toEqual([4, 0, -6]);
    expect(
      project.definitions.find((d) => d.specId === first.specId)?.asset.assetId,
    ).toBe(`sha256-${first.modelSha256}`);
    expect(project.assets).toHaveLength(2);
    expect(
      vi.mocked(fetch).mock.calls.filter(([url]) => url === first.modelUrl),
    ).toHaveLength(1);
  });

  it("can browse scene-building models while the separate package index is unavailable", async () => {
    serve();
    const diskFetch = fetch;
    vi.stubGlobal("fetch", (url: string) =>
      url === "/modles/index.json"
        ? Promise.resolve(new Response(null, { status: 404 }))
        : diskFetch(url),
    );
    useWorkspace.setState({ publicEntries: [] });
    await refreshPublicCatalog();
    const state = useWorkspace.getState();
    expect(state.publicEntries.some((e) => e.deviceType === "agv")).toBe(true);
    expect(state.catalogError).toBeTruthy();
  });
});
