import { z } from "zod";
import { deviceTypes } from "./device";
export const catalogDragType = "application/x-agentic-components-asset";
const hash = z.string().regex(/^[a-f0-9]{64}$/);
const url = z
  .string()
  .startsWith("/modles/")
  .refine(
    (v) =>
      !/[?#\\]/.test(v) &&
      !decodeURIComponent(v)
        .split("/")
        .some((s) => s === ".." || s === "."),
    "Invalid public model URL",
  );
export const catalogIndexSchema = z
  .object({
    version: z.literal(1),
    entries: z.array(
      z.object({
        packageKey: z.string().min(1),
        specId: z.string().min(1),
        revision: z.string().min(1),
        name: z.string(),
        deviceType: z.enum(deviceTypes),
        schemaUrl: url,
        modelUrl: url,
        schemaSha256: hash,
        modelSha256: hash,
      }),
    ),
  })
  .superRefine((v, c) => {
    if (new Set(v.entries.map((e) => e.specId)).size !== v.entries.length)
      c.addIssue({ code: "custom", message: "Duplicate public device ID" });
  });
export type PackageCatalogEntry = z.infer<
  typeof catalogIndexSchema
>["entries"][number];

const sceneModel = z.object({
  id: z.string().regex(/^[a-z0-9]+(?:-[a-z0-9]+)*$/),
  specId: z.string().min(1),
  revision: z.string().min(1),
  schemaUrl: url,
  schemaSha256: hash,
  deviceType: z.enum(deviceTypes).exclude(["workpiece_carrier"]),
  name: z.string().min(1),
  modelUrl: url,
  sha256: hash,
  sizeM: z.tuple([
    z.number().nonnegative(),
    z.number().nonnegative(),
    z.number().nonnegative(),
  ]),
  reference: z.string().min(1),
  sources: z.record(z.string(), z.array(z.string())),
});

export const sceneModelIndexSchema = z
  .object({
    version: z.literal(1),
    entries: z.array(sceneModel),
  })
  .superRefine(({ entries }, ctx) => {
    const seen = new Set<string>();
    for (const { id, deviceType, modelUrl, schemaUrl, specId } of entries) {
      if (modelUrl !== `/modles/${deviceType}/${id}.glb` || seen.has(modelUrl))
        ctx.addIssue({
          code: "custom",
          message: `型号路径错误或重复：${modelUrl}`,
        });
      if (
        specId !== `model.${deviceType}.${id}` ||
        schemaUrl !== `/modles/${deviceType}/contracts/${id}.json`
      )
        ctx.addIssue({
          code: "custom",
          message: `型号契约路径或身份不匹配：${id}`,
        });
      seen.add(modelUrl);
    }
  });

export type SceneModelEntry = Omit<z.infer<typeof sceneModel>, "sha256"> & {
  modelSha256: string;
};

export type CatalogEntry = PackageCatalogEntry | SceneModelEntry;
