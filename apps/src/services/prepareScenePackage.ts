import type { JobResult } from "@/contracts/jobs";
import { artifactBytes } from "./jobArtifacts";
import type { ScenePackageInstance } from "@/contracts/scene-package";
import {
  isSceneUrl,
  isWorkcellUrl,
  packageBase,
  sceneBundleSchema,
} from "@/contracts/scene-package";
import { sha256 } from "@/domain/validateGlb";
import { compileSceneRuntime } from "@/domain/runtime/compileSceneRuntime";
import { assembleSceneRuntime } from "@/runtime/assembly/SceneRuntimeAssembler";
import { projectRepository } from "./BrowserProjectRepository";

/** Revalidate the imported package's exact sources; never silently adopt newer files. */
export async function prepareScenePackage(
  scene: ScenePackageInstance,
  mode: "run" | "validation",
  signal: AbortSignal,
  generated?: JobResult,
) {
  if (scene.bundle.runtime_profile === "model-preview")
    throw new Error("此场景已登记三维模型，工艺及设备绑定待配置。");
  if (!generated && !scene.bundle.source_hashes["process.py"])
    throw Error("请先按订单规划并生成工艺。");
  const response = await fetch(
    `${packageBase(scene.bundle.id)}/.generated/scene.bundle.json`,
    { signal, cache: "no-store" },
  );
  if (!response.ok) throw new Error("场景编译包不可用");
  const raw = await response.arrayBuffer();
  if ((await sha256(raw)) !== scene.bundleHash)
    throw new Error("场景编译包已变化，请重新导入");
  if (
    JSON.stringify(
      sceneBundleSchema.parse(JSON.parse(new TextDecoder().decode(raw))),
    ) !== JSON.stringify(sceneBundleSchema.parse(scene.bundle))
  )
    throw new Error("导入场景与编译包不一致");
  let active = scene.bundle;
  if (generated) {
    const { program, compiled, jobId } = generated;
    if (
      !compiled?.bundleHash ||
      !program ||
      compiled.hash !== program.hash ||
      !generated.points?.geometry_feasible ||
      compiled.pointsHash !== generated.points.candidate_sha256
    )
      throw Error("候选版本缺少生成源码、冻结点表或编译包");
    const [bytes, source] = await Promise.all([
      artifactBytes(jobId, "bundle", compiled.bundleHash),
      artifactBytes(jobId, "program", program.hash),
    ]);
    active = sceneBundleSchema.parse(
      JSON.parse(new TextDecoder().decode(bytes)),
    );
    {
      if (
        active.id !== scene.bundle.id ||
        active.model_sha256 !== scene.bundle.model_sha256 ||
        active.source_hashes["process.py"] !== program.hash ||
        active.source_hashes["task-spec.json"] !== compiled.goalHash ||
        new TextDecoder().decode(source) !== program.source ||
        stable(active.process.body) !== stable(program.body)
      )
        throw Error("生成工艺与编译版本、控制树或原始模型不一致");
    }
    for (const [path, hash] of Object.entries(scene.bundle.source_hashes))
      if (
        !["process.py", "task-spec.json"].includes(path) &&
        active.source_hashes[path] !== hash
      )
        throw Error("生成版设备或标定来源失配 · " + path);
  }
  const blob = await projectRepository.getAsset(scene.assetId);
  if (!blob) throw new Error("场景模型缺失，请重新导入");
  const bytes = await blob.arrayBuffer();
  if ((await sha256(bytes)) !== scene.bundle.model_sha256)
    throw new Error("模型哈希变化，请重新导入");
  const sources = await Promise.all(
    Object.entries(active.source_hashes).map(async ([path, hash]) => {
      if (generated && ["process.py", "task-spec.json"].includes(path))
        return [
          path,
          await artifactBytes(
            generated.jobId,
            path === "process.py" ? "program" : "goal",
            hash,
          ),
        ] as const;
      const url = `${packageBase(scene.bundle.id)}/${path.split("/").map(encodeURIComponent).join("/")}`;
      if (!isSceneUrl(url) && !isWorkcellUrl(url))
        throw new Error("无效源文件路径");
      const response = await fetch(url, { signal, cache: "no-store" });
      if (!response.ok) throw new Error("无法读取 " + path);
      const data = await response.arrayBuffer();
      if ((await sha256(data)) !== hash)
        throw new Error("源文件已变化，请重新编译并导入：" + path);
      return [path, data] as const;
    }),
  );
  signal.throwIfAborted();
  const goal = new Map(sources).get("task-spec.json");
  if (!goal) throw new Error("独立验收目标未纳入输入哈希");
  const compiled = compileSceneRuntime(
    active,
    bytes,
    JSON.parse(new TextDecoder().decode(goal)),
    mode,
  );
  signal.throwIfAborted();
  return assembleSceneRuntime(scene.id, crypto.randomUUID(), compiled);
}

function stable(value: unknown) {
  return JSON.stringify(value, (_, v) =>
    v && typeof v === "object" && !Array.isArray(v)
      ? Object.fromEntries(
          Object.keys(v)
            .sort()
            .map((k) => [k, v[k]]),
        )
      : v,
  );
}
