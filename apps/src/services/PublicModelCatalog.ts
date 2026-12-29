import {
  catalogIndexSchema,
  sceneModelIndexSchema,
  type CatalogEntry,
  type SceneModelEntry,
} from "@/contracts/catalog";
import type { DeviceDefinition } from "@/contracts/device";
import { normalizeDeviceSpec } from "@/domain/normalizeDeviceSpec";
import { sha256, validateGlb } from "@/domain/validateGlb";
export async function fetchPublicCatalog() {
  const r = await fetch("/modles/index.json", { cache: "no-store" });
  if (!r.ok) throw new Error("公共模型目录加载失败，请刷新重试");
  return catalogIndexSchema.parse(await r.json()).entries;
}

const templates = new Map<string, Promise<DeviceDefinition>>();

export async function fetchSceneModelCatalog(): Promise<SceneModelEntry[]> {
  const r = await fetch("/modles/scene-models.json", { cache: "no-store" });
  if (!r.ok) throw new Error(`场景模型目录读取失败（${r.status}）`);
  const { defaultTemplates, entries } = sceneModelIndexSchema.parse(
    await r.json(),
  );
  templates.clear();
  return entries.map(({ sha256, ...model }) => ({
    ...model,
    specId: `model.${model.deviceType}.${model.id}`,
    modelSha256: sha256,
    templateUrl: defaultTemplates[model.deviceType],
  }));
}

async function loadTemplate(url: string) {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) throw new Error(`默认模板读取失败（${r.status}）：${url}`);
  return normalizeDeviceSpec(await r.json());
}

async function sceneModelDefinition(
  e: SceneModelEntry,
): Promise<DeviceDefinition> {
  let request = templates.get(e.templateUrl);
  if (!request) {
    request = loadTemplate(e.templateUrl);
    templates.set(e.templateUrl, request);
    request.catch(() => {
      if (templates.get(e.templateUrl) === request)
        templates.delete(e.templateUrl);
    });
  }
  const template = await request;
  if (
    !template.template ||
    template.deviceType !== e.deviceType ||
    template.specId !== `default.${e.deviceType}`
  )
    throw new Error(`型号与类型默认模板不匹配：${e.name}`);
  // Keep the source contract unbound. Each model owns its project identity
  // and its GLB, while physical interfaces still await model authoring.
  return {
    ...structuredClone(template),
    specId: e.specId,
    name: e.name,
    description: `外形尺寸（X × Y × Z）${e.sizeM.map((n) => Number(n.toFixed(3))).join(" × ")} m。来源场景 ${Object.keys(e.sources).join("、")}。`,
    asset: {
      sourceKey: e.id + ".glb",
      sourceUrl: e.modelUrl,
      sha256: e.modelSha256,
    },
  };
}
async function bytes(url: string, expected: string) {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) throw new Error(`资源读取失败 ${r.status}: ${url}`);
  const b = await r.arrayBuffer();
  if ((await sha256(b)) !== expected) throw new Error(`资源哈希不匹配: ${url}`);
  return b;
}
export async function fetchPublicDefinition(e: CatalogEntry) {
  if ("templateUrl" in e) return sceneModelDefinition(e);
  const d = normalizeDeviceSpec(
    JSON.parse(
      new TextDecoder().decode(await bytes(e.schemaUrl, e.schemaSha256)),
    ),
  );
  const compatibleCarrier =
    e.deviceType === "workpiece_carrier" &&
    d.deviceType === "workpiece" &&
    d.source?.device_type === "workpiece_carrier";
  if (
    d.specId !== e.specId ||
    d.revision !== e.revision ||
    (d.deviceType !== e.deviceType && !compatibleCarrier)
  )
    throw new Error("目录与设备定义不一致，请重新生成目录");
  const resolved = new URL(
    d.asset.sourceKey ?? "",
    new URL(e.schemaUrl, "https://catalog.invalid"),
  );
  if (
    resolved.pathname !== e.modelUrl ||
    resolved.origin !== "https://catalog.invalid"
  )
    throw new Error("模型路径与目录不一致");
  return {
    ...d,
    asset: { ...d.asset, sourceUrl: e.modelUrl, sha256: e.modelSha256 },
  };
}
// Concurrent drag-preview and drop requests should download a GLB only once.
const inflight = new WeakMap<CatalogEntry, Promise<Blob>>();
export function fetchPublicModel(e: CatalogEntry) {
  let model = inflight.get(e);
  if (!model) {
    model = bytes(e.modelUrl, e.modelSha256).then((b) => {
      validateGlb(b);
      return new Blob([b], { type: "model/gltf-binary" });
    });
    inflight.set(e, model);
    model.catch(() => inflight.delete(e));
  }
  return model;
}
