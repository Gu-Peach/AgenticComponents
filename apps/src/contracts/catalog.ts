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
    defaultTemplates: z.record(z.string(), url),
    entries: z.array(sceneModel),
  })
  .superRefine(({ defaultTemplates, entries }, ctx) => {
    const seen = new Set<string>();
    for (const { id, deviceType, modelUrl } of entries) {
      if (modelUrl !== `/modles/${deviceType}/${id}.glb` || seen.has(modelUrl))
        ctx.addIssue({
          code: "custom",
          message: `型号路径错误或重复：${modelUrl}`,
        });
      if (!Object.hasOwn(defaultTemplates, deviceType))
        ctx.addIssue({
          code: "custom",
          message: `缺少类型默认模板：${deviceType}`,
        });
      seen.add(modelUrl);
    }
  });

export type SceneModelEntry = Omit<z.infer<typeof sceneModel>, "sha256"> & {
  specId: string;
  modelSha256: string;
  templateUrl: string;
};

export type CatalogEntry = PackageCatalogEntry | SceneModelEntry;
