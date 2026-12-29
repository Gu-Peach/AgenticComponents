import { useDisplay, type Source } from "@/stores/display";
import { useWorkspace } from "@/stores/workspace";
import { sha256 } from "@/domain/validateGlb";
import { verified } from "./PublicSceneCatalog";
import type { ScenePackageInstance } from "@/contracts/scene-package";
import { canonicalDeviceType } from "@/devices/registry";

export const currentOwner = () => {
  const { sceneMeta, project } = useWorkspace.getState();
  return (
    (sceneMeta?.sceneId ?? "") +
    "#" +
    (project?.scenePackages?.map((s) => s.id).join(",") ?? project?.id ?? "")
  );
};
let generation = 0;
export async function showSource(load: () => Promise<Omit<Source, "owner">>) {
  const token = ++generation;
  const owner = currentOwner();
  useDisplay.setState({ script: null });
  try {
    const result = await load();
    if (
      (await sha256(new TextEncoder().encode(result.text).buffer)) !==
      result.hash
    )
      throw new Error("脚本摘要校验失败，已拒绝显示");
    if (token === generation && owner === currentOwner())
      useDisplay.setState({ script: { owner, ...result } });
  } catch (e) {
    if (token === generation && owner === currentOwner())
      useWorkspace
        .getState()
        .log(e instanceof Error ? e.message : String(e), "error");
  }
}
export function showDeviceSource(type: string, version: string) {
  return showSource(async () => {
    const key = canonicalDeviceType(type);
    const response = await fetch("/api/sources/" + encodeURIComponent(key), {
      cache: "no-store",
    });
    if (!response.ok) throw new Error("此型号没有可查看的驱动源码");
    const { hash, text } = await response.json();
    return {
      hash,
      text,
      name: key + "/behavior.ts",
      language: "typescript",
      version: "类型驱动 · " + version,
    };
  });
}
export function showProcess(scene: ScenePackageInstance, line?: number) {
  return showSource(async () => {
    const hash = scene.bundle.source_hashes["process.py"];
    if (!hash) throw new Error("该场景没有已发布的工艺源码");
    const bytes = await verified(
      "/scene/" + scene.bundle.id + "/process.py",
      hash,
    );
    return {
      name: scene.bundle.id + "/process.py",
      text: new TextDecoder().decode(bytes),
      version: "已有工艺 · " + scene.bundle.process.language,
      language: "python",
      hash,
      line,
    };
  });
}
