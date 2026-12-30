import { z } from "zod";
import { sha256 } from "@/domain/validateGlb";
import { createEmptyProject } from "@/domain/catalog";
import { parseProject } from "@/validation/contracts";
import { sceneMeta } from "@/contracts/scene-document";
import { sha } from "@/contracts/jobs";
import type { SceneEntry } from "@/contracts/scene-package";
import { importScenePackage } from "./PublicSceneCatalog";
import {
  fetchPublicCatalog,
  fetchPublicDefinition,
  fetchPublicModel,
  fetchSceneModelCatalog,
} from "./PublicModelCatalog";
import { useWorkspace } from "@/stores/workspace";
import { useDisplay } from "@/stores/display";
import { requireEditableScene } from "@/commands/sceneCommands";
import { projectRepository } from "./BrowserProjectRepository";
import { preview } from "@/runtime/services";
import { runtimeController } from "./RuntimeController";
import { sceneRuntimeController } from "./SceneRuntimeController";

const entry = z.object({
  id: z.string().regex(/^W\d\d$/),
  name: z.string(),
  kind: z.enum(["kit", "assembly"]),
  revision: z.number().int(),
  sha256: sha,
  bundleHash: sha.nullable(),
});
export type Workcell = z.infer<typeof entry>;
export async function fetchLayouts() {
  const res = await fetch("/workcells/index.json", { cache: "no-store" });
  if (!res.ok) throw Error("工作单元目录未发布，请运行 catalog:workcells");
  return z.object({ entries: z.array(entry) }).parse(await res.json()).entries;
}
export function packageEntry(data: Workcell): SceneEntry {
  if (!data.bundleHash) throw Error("无整场装配版本");
  return {
    id: data.id,
    name: data.name,
    bundleSha256: data.bundleHash,
    bundleUrl: "/workcells/" + data.id + "/.generated/scene.bundle.json",
    blockerCount: 1,
    nodeCount: 0,
    deviceCount: 0,
  };
}
export async function openWorkcell(data: Workcell, current: () => boolean) {
  const state = useWorkspace.getState();
  const old = state.project;
  if (!old) return;
  requireEditableScene(old);
  const bytes = await (
    await fetch("/workcells/" + data.id + ".json", { cache: "no-store" })
  ).arrayBuffer();
  if ((await sha256(bytes)) !== data.sha256)
    throw Error("工作单元的版本与目录不一致");
  const { snapshot, order } = JSON.parse(new TextDecoder().decode(bytes));
  if (snapshot.sceneId !== data.id || snapshot.revision !== data.revision)
    throw Error("工作单元身份不一致");
  if (!current()) return;
  requireEditableScene(old);
  if (data.kind === "kit") {
    const loaded = await importScenePackage(packageEntry(data), current);
    if (!loaded || !current()) return;
    const { project, sceneMeta: meta } = useWorkspace.getState();
    if (!project || !meta) return;
    useWorkspace.setState({
      project: { ...project, name: data.name, revision: data.revision },
      sceneMeta: {
        ...meta,
        revision: data.revision,
        source: "generated",
        sampleOrder: order,
        published: true,
      },
    });
  } else {
    const project = createEmptyProject();
    project.name = data.name;
    project.id = data.id;
    project.revision = data.revision;
    const ids: string[] = snapshot.definitions.map(
      (d: { specId: string }) => d.specId,
    );
    const catalog = [
      ...(ids.some((id) => !id.startsWith("model."))
        ? await fetchPublicCatalog()
        : []),
      ...(ids.some((id) => id.startsWith("model."))
        ? await fetchSceneModelCatalog()
        : []),
    ];
    for (const d of snapshot.definitions) {
      const e = catalog.find(
        (a) =>
          a.specId === d.specId &&
          a.revision === d.revision &&
          a.modelSha256 === d.asset.sha256,
      );
      if (!e) throw Error("找不到工作单元的设备型号 " + d.specId);
      const def = await fetchPublicDefinition(e);
      const id = "sha256-" + e.modelSha256;
      const asset =
        (await projectRepository.getAsset(id)) ?? (await fetchPublicModel(e));
      if ((await sha256(await asset.arrayBuffer())) !== e.modelSha256)
        throw Error("设备模型版本不一致");
      await projectRepository.putAsset(id, asset);
      project.assets.push({
        id,
        kind: "glb",
        name: e.modelUrl.split("/").pop()!,
        size: asset.size,
      });
      project.definitions.push({
        ...def,
        asset: { ...def.asset, assetId: id },
      });
    }
    const parsed = parseProject({
      ...project,
      instances: snapshot.instances,
      connections: snapshot.connections,
    });
    if (!current()) return;
    requireEditableScene(old);
    await preview.reset();
    if (!current()) return;
    requireEditableScene(old);
    runtimeController.reset();
    sceneRuntimeController.forgetInactiveScenes(
      old.scenePackages?.map((s) => s.id) ?? [],
    );
    state.initialize(parsed, {
      ...sceneMeta(parsed, "generated"),
      published: true,
      revision: data.revision,
      sampleOrder: order,
    });
    useWorkspace.setState((s) => ({
      selectedId: null,
      focusToken: s.focusToken + 1,
      notice: "",
    }));
  }
  useDisplay.setState({ left: "bom", right: "agent", view: "scene" });
  state.log("已装配 " + data.name + "，请核对订单后规划");
}
