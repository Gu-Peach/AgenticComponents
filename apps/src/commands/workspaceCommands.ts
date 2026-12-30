import { clearScene, requireEditableScene } from "./sceneCommands";
import { parseProject } from "@/validation/contracts";
import { withModelMount } from "@/domain/spatial/modelMount";
import { runtimeController } from "@/services/RuntimeController";
import { sceneRuntimeController } from "@/services/SceneRuntimeController";
import type { CatalogEntry } from "@/contracts/catalog";
import type { Vec3 } from "@/contracts/device";
import {
  fetchPublicCatalog,
  fetchPublicDefinition,
  fetchPublicModel,
  fetchSceneModelCatalog,
} from "@/services/PublicModelCatalog";
import { sha256, validateGlb } from "@/domain/validateGlb";
import { reconcileConnections } from "@/domain/spatial/connections";
import { placeOnFloor } from "@/editor/catalogPlacement";
import { useInteraction } from "@/stores/interaction";
import { instantiate } from "@/domain/catalog";
import { useWorkspace } from "@/stores/workspace";
import { preview } from "@/runtime/services";
import {
  projectRepository,
  download,
} from "@/services/BrowserProjectRepository";
import { normalizeDeviceSpec } from "@/domain/normalizeDeviceSpec";
import {
  saveActive,
  importSceneFiles,
} from "@/services/SceneLibraryRepository";
import { ZodError } from "zod";

function requireSceneReleased() {
  if (sceneRuntimeController.activeSessionId()) {
    throw new Error("请先停止并重置场景仿真，再编辑工程");
  }
}
export async function saveProject() {
  await saveActive();
}
export async function exportProject() {
  const { project, log } = useWorkspace.getState();
  if (!project) return;
  await projectRepository.persistDraftAssets(project);
  download(`${project.name}.json`, JSON.stringify(project, null, 2));
  log("已导出项目数据 JSON；不含模型文件，跨浏览器需重新关联 GLB");
}
export async function newProject() {
  requireSceneReleased();
  if (
    useWorkspace.getState().dirty &&
    !window.confirm("当前项目有未保存修改，仍要新建吗？")
  )
    return;
  runtimeController.reset();
  await preview.reset();
  requireSceneReleased();
  useWorkspace.getState().initialize();
  useWorkspace.setState({ dirty: true });
}
export async function importProject(file: File) {
  await importSceneFiles([file]);
}
export async function importDefinition(raw: unknown) {
  const def = normalizeDeviceSpec(raw);
  const state = useWorkspace.getState();
  if (state.documentLocked) throw new Error("请先停止预览再导入设备定义");
  if (state.project?.definitions.some((d) => d.specId === def.specId))
    throw new Error(`定义 ${def.specId} 已存在，请使用新 ID 或先移除旧定义`);
  state.updateProject((p) => ({ ...p, definitions: [...p.definitions, def] }));
  useWorkspace.setState({
    inspectorTarget: "catalog",
    selectedId: null,
    selectedSceneDeviceId: null,
    selectedAsset: def.specId,
  });
  state.log(`已导入设备定义 ${def.name}，模型与执行器需另行关联`);
}
export async function associateGlb(file: File) {
  const state = useWorkspace.getState();
  const p = state.project;
  const instance = p?.instances.find((i) => i.instanceId === state.selectedId);
  if (!instance || !p)
    throw new Error("请先选择现场设备，GLB 将关联至其设备定义");
  const bytes = await file.arrayBuffer();
  validateGlb(bytes);
  const original = p.definitions.find((d) => d.specId === instance.specId)!;
  const hash = await sha256(bytes);
  const source = original.source?.asset as { sha256?: string } | undefined;
  const bound = original.source?.calibration_source && source?.sha256;
  if (bound && bound !== hash)
    throw new Error(
      "此 GLB 与型号契约的几何标定不匹配，请为新模型导入对应契约",
    );
  const measured = bound ? original : withModelMount(original, bytes);
  requireSceneReleased();
  runtimeController.reset();
  await preview.reset();
  if (useWorkspace.getState().project !== p)
    throw new Error("场景已改变，请重新关联");
  const id = "sha256-" + hash;
  await projectRepository.putAsset(
    id,
    new Blob([bytes], { type: "model/gltf-binary" }),
  );
  if (useWorkspace.getState().project !== p)
    throw new Error("存储模型时场景已改变，请重新关联");
  state.updateProject((p) => ({
    ...p,
    definitions: p.definitions.map((d) =>
      d.specId === instance.specId
        ? {
            ...measured,
            asset: {
              ...measured.asset,
              assetId: id,
              sha256: hash,
              sourceUrl: undefined,
            },
          }
        : d,
    ),
    connections: bound
      ? p.connections
      : p.connections?.filter(
          (link) =>
            ![link.a, link.b].some((end) =>
              p.instances.some(
                (i) =>
                  i.specId === instance.specId &&
                  i.instanceId === end.instanceId,
              ),
            ),
        ),
    assets: p.assets.some((a) => a.id === id)
      ? p.assets
      : [...p.assets, { id, name: file.name, kind: "glb", size: file.size }],
  }));
  state.log(
    `已为 ${instance.name} 的定义关联 ${file.name}；同定义实例共享此模型`,
  );
}
export async function removeSelected() {
  const { selectedId: id, selectedSceneDeviceId } = useWorkspace.getState();
  if (!id || selectedSceneDeviceId) return;
  requireSceneReleased();
  runtimeController.reset();
  await preview.reset();
  useWorkspace.getState().updateProject((p) => ({
    ...p,
    instances: p.instances.filter((i) => i.instanceId !== id),
    ...(p.scenePackages
      ? { scenePackages: p.scenePackages.filter((s) => s.id !== id) }
      : {}),
    ...(p.connections
      ? {
          connections: p.connections.filter(
            (c) => c.a.instanceId !== id && c.b.instanceId !== id,
          ),
        }
      : {}),
  }));
  useWorkspace.getState().select(null);
}
export const commandRegistry = {
  clear_scene: { label: "清理场景", run: clearScene },
  save: { label: "保存到浏览器", run: saveProject },
  export: { label: "导出项目数据", run: exportProject },
  new: { label: "新建项目", run: newProject },
  focus: {
    label: "定位选中设备",
    run: () => useWorkspace.setState((s) => ({ focusToken: s.focusToken + 1 })),
  },
};
export async function executeConsole(command: string) {
  const [name, ...args] = command.trim().split(/\s+/);
  const state = useWorkspace.getState();
  if (!name) return;
  state.log(`› ${command}`);
  if (name === "help")
    state.log(
      "help · clear · clear_scene · inspect <instanceId> · save · export · focus",
    );
  else if (name === "clear") useWorkspace.setState({ logs: [] });
  else if (name === "inspect") {
    const instance = state.project?.instances.find(
      (i) => i.instanceId === args[0],
    );
    if (!instance) throw new Error("未找到此实例");
    state.select(instance.instanceId);
    state.log(JSON.stringify(instance, null, 2));
  } else if (Object.hasOwn(commandRegistry, name) && name !== "new")
    await commandRegistry[name as keyof typeof commandRegistry].run();
  else
    throw new Error("未知应用命令，输入 help 查看。此控制台不执行系统命令。");
}
export function reportError(error: unknown) {
  const message =
    error instanceof ZodError
      ? `文件结构校验失败：${error.issues
          .slice(0, 4)
          .map((i) => `${i.path.join(".") || "root"} — ${i.message}`)
          .join("；")}`
      : error instanceof Error
        ? error.message
        : String(error);
  useWorkspace.getState().log(message, "error");
}

let catalogGeneration = 0;
export async function refreshPublicCatalog() {
  const generation = ++catalogGeneration;
  useWorkspace.setState({ catalogStatus: "loading", catalogError: "" });
  const [models, packages] = await Promise.allSettled([
    fetchSceneModelCatalog(),
    fetchPublicCatalog(),
  ]);
  if (generation !== catalogGeneration) return;
  const errors = [models, packages].flatMap((result) =>
    result.status === "rejected"
      ? [String(result.reason?.message ?? result.reason)]
      : [],
  );
  useWorkspace.setState(({ publicEntries }) => ({
    publicEntries: [
      ...(models.status === "fulfilled"
        ? models.value
        : publicEntries.filter((e) => "reference" in e)),
      ...(packages.status === "fulfilled"
        ? packages.value
        : publicEntries.filter((e) => !("reference" in e))),
    ],
    catalogStatus: errors.length ? "error" : "ready",
    catalogError: errors.join(" · "),
  }));
}
let selectionGeneration = 0;
export async function selectPublicAsset(e: CatalogEntry) {
  const generation = ++selectionGeneration;
  useWorkspace.getState().selectAsset(e.specId);
  const def = await fetchPublicDefinition(e).catch((error: unknown) => {
    if (
      generation === selectionGeneration &&
      useWorkspace.getState().selectedAsset === e.specId
    ) {
      useWorkspace.setState({
        definitionError: error instanceof Error ? error.message : String(error),
      });
    }
    throw error;
  });
  if (generation === selectionGeneration)
    useWorkspace.setState((s) => ({
      catalogDefinitions: { ...s.catalogDefinitions, [def.specId]: def },
    }));
}
/** Upgrade only an old catalog placeholder, preserving every instance and its saved pose. */
export async function upgradeModelContract(specId: string) {
  const { project, publicEntries, updateProject, log } =
    useWorkspace.getState();
  const old = project?.definitions.find((d) => d.specId === specId);
  const entry = publicEntries.find((e) => e.specId === specId);
  if (
    !project ||
    !old?.template ||
    !entry ||
    !("reference" in entry) ||
    old.source?.device_spec_id !== "default." + entry.deviceType ||
    old.asset.sha256 !== entry.modelSha256 ||
    !old.asset.assetId ||
    old.spatialInterfaces?.length
  )
    throw new Error("旧定义与当前型号不匹配，已保留原设备");
  requireEditableScene(project);
  const def = await fetchPublicDefinition(entry);
  requireEditableScene(project);
  const instances = project.instances.map((i) => {
    if (i.specId !== specId) return i;
    for (const key of Object.keys(i.bindings))
      if (i.bindings[key] && !def.interfaces.some((p) => p.id === key))
        throw new Error(`${i.name} 的信号绑定 ${key} 与新契约不兼容`);
    return { ...i, specRevision: def.revision };
  });
  const next = {
    ...project,
    instances,
    definitions: project.definitions.map((d) =>
      d === old
        ? { ...def, asset: { ...def.asset, assetId: old.asset.assetId } }
        : d,
    ),
  };
  // Check all overrides before changing even one member of the project.
  parseProject(next);
  updateProject(() => next);
  log(
    `已为现场所有「${def.name}」实例加载型号契约 ${def.revision}，保存后生效于新版本`,
  );
}

const inserting = new Set<string>();
export async function addPublicAsset(e: CatalogEntry, position?: Vec3) {
  if (useWorkspace.getState().addingAsset) return;
  const selection = useWorkspace.getState();
  useWorkspace.setState({ addingAsset: e.specId });
  if (inserting.has(e.specId)) return;
  inserting.add(e.specId);
  const initial = useWorkspace.getState().project;
  try {
    if (!initial || useWorkspace.getState().documentLocked)
      throw new Error("请先停止预览再添加设备");
    const def = await fetchPublicDefinition(e);
    const previous = initial.definitions.find((d) => d.specId === def.specId);
    const obsolete =
      previous?.template &&
      previous.source?.device_spec_id === "default." + e.deviceType &&
      previous.asset.sha256 === e.modelSha256 &&
      !initial.instances.some((i) => i.specId === def.specId);
    const existing = obsolete ? undefined : previous;
    if (existing?.template && "reference" in e)
      throw new Error(
        "现场已有该型号的旧模板，请选中设备并点击「加载本型号契约」",
      );
    if (
      existing &&
      (existing.revision !== def.revision ||
        existing.asset.sha256 !== e.modelSha256 ||
        JSON.stringify(existing.source) !== JSON.stringify(def.source))
    )
      throw new Error("项目已有不同版本或内容的同名设备定义");
    const id = `sha256-${e.modelSha256}`;
    const blob =
      (await projectRepository.getAsset(id)) ?? (await fetchPublicModel(e));
    await projectRepository.putAsset(id, blob);
    const state = useWorkspace.getState();
    if (state.project !== initial || state.documentLocked)
      throw new Error("场景已改变，请重新添加设备");
    const definition = existing ?? {
      ...def,
      asset: { ...def.asset, assetId: id },
    };
    const created = instantiate(definition, initial.instances.length);
    const { instance, candidate } = position
      ? placeOnFloor(
          initial,
          definition,
          created,
          position,
          useInteraction.getState().snapEnabled,
        )
      : { instance: created, candidate: null };
    const p = initial;
    const inserted = {
      ...p,
      definitions: existing
        ? p.definitions
        : [...p.definitions.filter((d) => d !== previous), definition],
      assets: p.assets.some((a) => a.id === id)
        ? p.assets
        : [
            ...p.assets,
            {
              id,
              name: e.modelUrl.split("/").pop()!,
              kind: "glb" as const,
              size: blob.size,
            },
          ],
      instances: [...p.instances, instance],
    };
    const change = reconcileConnections(inserted, instance, candidate);
    state.updateProject(() => change.project);
    const current = useWorkspace.getState();
    if (
      current.selectedAsset === selection.selectedAsset &&
      current.selectedId === selection.selectedId &&
      current.inspectorTarget === selection.inspectorTarget
    ) {
      state.select(instance.instanceId);
      useWorkspace.setState((s) => ({
        selectedAsset: def.specId,
        focusToken: s.focusToken + 1,
      }));
    }
    state.log(`已添加公共模型 ${def.name}`);
  } finally {
    inserting.delete(e.specId);
    useWorkspace.setState({ addingAsset: null });
  }
}
