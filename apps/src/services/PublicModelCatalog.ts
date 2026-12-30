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

export async function fetchSceneModelCatalog(): Promise<SceneModelEntry[]> {
  const r = await fetch("/modles/scene-models.json", { cache: "no-store" });
  if (!r.ok) throw new Error(`场景模型目录读取失败（${r.status}）`);
  const { entries } = sceneModelIndexSchema.parse(await r.json());
  return entries.map(({ sha256, ...model }) => ({
    ...model,
    modelSha256: sha256,
  }));
}

async function bytes(url: string, expected: string) {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) throw new Error(`资源读取失败 ${r.status}: ${url}`);
  const b = await r.arrayBuffer();
  if ((await sha256(b)) !== expected) throw new Error(`资源哈希不匹配: ${url}`);
  return b;
}
async function loadDefinition(e: CatalogEntry): Promise<DeviceDefinition> {
  const raw = JSON.parse(
    new TextDecoder().decode(await bytes(e.schemaUrl, e.schemaSha256)),
  );
  const d = normalizeDeviceSpec(raw);
  const compatibleCarrier =
    e.deviceType === "workpiece_carrier" &&
    d.deviceType === "workpiece" &&
    d.source?.device_type === "workpiece_carrier";
  if (
    d.template ||
    d.specId !== e.specId ||
    d.revision !== e.revision ||
    d.name !== e.name ||
    (raw.asset.sha256 && raw.asset.sha256 !== e.modelSha256) ||
    (d.deviceType !== e.deviceType && !compatibleCarrier)
  )
    throw new Error("目录与设备定义不一致，请重新生成目录");
  if (
    "reference" in e &&
    (raw.asset.sha256 !== e.modelSha256 ||
      d.asset.rootNode !== e.id ||
      d.asset.sourceKey !== `../${e.id}.glb` ||
      JSON.stringify(raw.type_specific_contract.model_geometry?.size_m) !==
        JSON.stringify(e.sizeM) ||
      !d.spatialInterfaces?.some(
        (p) => p.interface_id === "mount_base" && p.local_frame,
      ))
  )
    throw new Error(`型号缺少匹配的几何绑定或安装面：${e.name}`);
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
    asset: {
      ...d.asset,
      sourceUrl: e.modelUrl,
      sha256: e.modelSha256,
      schemaSha256: e.schemaSha256,
    },
  };
}
// Selection, drag preview and drop share a verified download, never mutable project data.
const definitions = new WeakMap<CatalogEntry, Promise<DeviceDefinition>>();
export async function fetchPublicDefinition(e: CatalogEntry) {
  let request = definitions.get(e);
  if (!request) {
    request = loadDefinition(e);
    definitions.set(e, request);
    request.catch(() => definitions.delete(e));
  }
  return structuredClone(await request);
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
