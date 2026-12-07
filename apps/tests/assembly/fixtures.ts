import { readFileSync } from "node:fs";
import { join } from "node:path";
import { sceneBundleSchema } from "../../src/contracts/scene-package";
export function sceneFixture(
  scene: "S01" | "S02" | "S03" | "S04" | "S05" | "S07" | "S08" | "S09" | "S10" | "S11" | "S12" | "S13" | "S14" | "S15" | "S16" | "S17" | "S18" = "S01",
  root = "public/scene",
) {
  const folder = join(root, scene);
  const bundle = sceneBundleSchema.parse(
    JSON.parse(readFileSync(`${folder}/.generated/scene.bundle.json`, "utf8")),
  );
  const model = readFileSync(join(root, decodeURIComponent(bundle.model_url).slice("/scene/".length)));
  const bytes = model.buffer.slice(
    model.byteOffset,
    model.byteOffset + model.byteLength,
  ) as ArrayBuffer;
  const goal = JSON.parse(readFileSync(`${folder}/task-spec.json`, "utf8"));
  return { bundle, bytes, goal };
}
