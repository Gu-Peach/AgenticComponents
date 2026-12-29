import type { ProjectDocument } from "@/contracts/device";
import {
  makeSceneDocument,
  metadataOf,
  readSceneDocument,
  type LibraryRow,
  type SceneDocument,
} from "@/contracts/scene-document";
import { requireEditableScene } from "@/commands/sceneCommands";
import { projectRepository, download } from "./BrowserProjectRepository";
import {
  fetchSceneCatalog,
  fetchSceneBundle,
  verified,
} from "./PublicSceneCatalog";
import { fetchPublicModel } from "./PublicModelCatalog";
import { sha256, validateGlb } from "@/domain/validateGlb";
import { useWorkspace } from "@/stores/workspace";
import { useInteraction } from "@/stores/interaction";
import { preview } from "@/runtime/services";
import { runtimeController } from "./RuntimeController";
import { sceneRuntimeController } from "./SceneRuntimeController";

export function currentDocument() {
  const { project, sceneMeta } = useWorkspace.getState();
  if (!project || !sceneMeta) throw new Error("当前没有场景");
  return makeSceneDocument(project, sceneMeta);
}

export function exportScene() {
  const doc = currentDocument();
  download(doc.name + ".scene.json", JSON.stringify(doc, null, 2));
}

export async function saveActive(copy?: "local" | "generated") {
  const snapshot = currentDocument();
  if (useWorkspace.getState().saving) throw new Error("正在保存场景");
  let doc = snapshot;
  if (copy || snapshot.source === "builtin" || snapshot.published) {
    const name = copy
      ? window
          .prompt(
            copy === "generated" ? "生成场景名称" : "另存场景名称",
            snapshot.name + " 副本",
          )
          ?.trim()
      : (snapshot.project.scenePackages?.[0]?.bundle.name ?? snapshot.name);
    if (!name) return false;
    doc = {
      ...snapshot,
      published: false,
      sceneId: crypto.randomUUID(),
      name,
      source: copy ?? "local",
      revision: 0,
      project: { ...snapshot.project, name },
    };
  }
  useWorkspace.setState({ saving: true });
  try {
    const version = { ...doc, revision: doc.revision + 1 };
    await projectRepository.commit(version);
    useWorkspace.setState((s) => ({
      libraryChange: s.libraryChange + 1,
      ...(s.sceneMeta?.sceneId === snapshot.sceneId &&
      s.project?.id === snapshot.project.id
        ? {
            project:
              s.project === snapshot.project ? version.project : s.project,
            sceneMeta: metadataOf(version),
            dirty: s.project !== snapshot.project,
          }
        : {}),
    }));
    useWorkspace
      .getState()
      .log(
        "项目已保存到此浏览器（含已导入模型） · " +
          version.name +
          " v" +
          version.revision,
      );
    return true;
  } finally {
    useWorkspace.setState({ saving: false });
  }
}

export async function confirmSwitch() {
  const state = useWorkspace.getState();
  if (!state.project || state.saving || state.pendingSwitch) return false;
  requireEditableScene(state.project);
  if (!state.dirty) return true;
  const choice = await new Promise<"save" | "discard" | "cancel">((resolve) => {
    useWorkspace.setState({
      pendingSwitch: (choice) => {
        useWorkspace.setState({ pendingSwitch: null });
        resolve(choice);
      },
    });
  });
  return choice === "save" ? saveActive() : choice === "discard";
}

async function verifyResources(project: ProjectDocument, supplied: File[]) {
  const sources = new Map<string, Blob>();
  for (const file of supplied) {
    const buffer = await file.arrayBuffer();
    validateGlb(buffer, 256);
    sources.set(await sha256(buffer), file);
  }
  const records = new Map(project.assets.map((asset) => [asset.id, asset]));
  const needed = new Map<string, string | undefined>();
  const reference = (id: string, digest?: string) => {
    if (!records.has(id)) throw new Error("模型资源未登记 · " + id);
    if (digest && needed.get(id) && needed.get(id) !== digest)
      throw new Error("同一资源存在多个摘要");
    needed.set(id, digest ?? needed.get(id));
  };
  for (const def of project.definitions) {
    if (def.asset.assetId) reference(def.asset.assetId, def.asset.sha256);
  }
  for (const pkg of project.scenePackages ?? [])
    reference(pkg.assetId, pkg.bundle.model_sha256);
  const missing: string[] = [];
  const pending = [];
  for (const [id, expected] of needed) {
    const record = records.get(id)!;
    const digest = id.match(/^(?:scene-model|sha256)-([a-f0-9]{64})$/)?.[1];
    if (expected && digest && expected !== digest)
      throw new Error("模型引用与摘要冲突 · " + record.name);
    const hash = expected ?? digest;
    let blob = await projectRepository.getAsset(id, project);
    const stored = !!blob;
    if (!blob && hash) {
      blob = sources.get(hash);
      const entry = useWorkspace
        .getState()
        .publicEntries.find((e) => e.modelSha256 === hash);
      const pkg = project.scenePackages?.find((p) => p.assetId === id);
      if (!blob && entry) blob = await fetchPublicModel(entry);
      if (!blob && pkg)
        blob = new Blob([await verified(pkg.bundle.model_url, hash)], {
          type: "model/gltf-binary",
        });
    }
    if (!blob) {
      missing.push(record.name + " · " + (hash ?? id));
      continue;
    }
    const buf = await blob.arrayBuffer();
    validateGlb(buf, 256);
    if (blob.size !== record.size || (hash && (await sha256(buf)) !== hash))
      throw new Error("模型大小或摘要不一致 · " + record.name);
    if (!stored) pending.push({ record, blob });
  }
  if (missing.length)
    throw new Error(
      "缺少 GLB。请同时选择场景 JSON 与以下模型重新导入：" + missing.join("，"),
    );
  projectRepository.stageAssets(pending);
}

async function install(
  doc: SceneDocument,
  importing: boolean,
  current: () => boolean,
  files: File[] = [],
) {
  const old = useWorkspace.getState().project;
  if (!old) throw new Error("工作台未就绪");
  requireEditableScene(old);
  const p = doc.project;
  if (p.scenePackages?.length) {
    const catalog = await fetchSceneCatalog();
    if (p.scenePackages.some((pkg) => pkg.bundle.id.startsWith("W"))) {
      const { fetchLayouts, packageEntry } = await import("./WorkcellCatalog");
      catalog.push(
        ...(await fetchLayouts())
          .filter((l) => l.kind === "kit")
          .map(packageEntry),
      );
    }
    for (const pkg of p.scenePackages) {
      const match = catalog.find(
        (e) => e.id === pkg.bundle.id && e.bundleSha256 === pkg.bundleHash,
      );
      if (!match) throw new Error("整场包版本不匹配 · " + pkg.bundle.id);
      const trusted = await fetchSceneBundle(match);
      if (JSON.stringify(trusted) !== JSON.stringify(pkg.bundle))
        throw new Error("整场包内容与发布版本不一致");
    }
  }
  await verifyResources(p, files);
  if (!current()) return;
  await preview.reset();
  requireEditableScene(old);
  if (!current()) return;
  const { sceneId, revision, source, name } = doc;
  if (importing) await projectRepository.commit(doc);
  else await projectRepository.open({ sceneId, revision, source, name });
  if (!current()) return;
  requireEditableScene(old);
  runtimeController.reset();
  sceneRuntimeController.forgetInactiveScenes(
    old.scenePackages?.map((s) => s.id) ?? [],
  );
  useInteraction.setState({
    drag: null,
    candidate: null,
    suppressClickUntil: 0,
  });
  useWorkspace.getState().initialize(p, metadataOf(doc));
  useWorkspace.setState((s) => ({
    focusToken: s.focusToken + 1,
    libraryChange: s.libraryChange + 1,
    notice: "",
  }));
  useWorkspace.getState().log("已载入场景 · " + name + " v" + revision);
}

export async function loadVersion(row: LibraryRow, current: () => boolean) {
  const doc = await projectRepository.version(row);
  if (current()) await install(doc, false, current);
}

export async function importSceneFiles(files: File[]) {
  const json = files.filter((file) => /\.json$/i.test(file.name));
  if (json.length !== 1)
    throw new Error("请选择一份项目或场景 JSON，可同时选择配套 GLB");
  const scene = await readSceneDocument(JSON.parse(await json[0].text()));
  if (!(await confirmSwitch())) return;
  const taken =
    (await projectRepository.list()).some((s) => s.sceneId === scene.sceneId) ||
    /^[SW]\d\d$/.test(scene.sceneId);
  await install(
    {
      ...scene,
      published: false,
      source: "imported",
      revision: 1,
      sceneId:
        taken || scene.published || scene.source === "builtin"
          ? crypto.randomUUID()
          : scene.sceneId,
    },
    true,
    () => true,
    files.filter((f) => f !== json[0]),
  );
}
