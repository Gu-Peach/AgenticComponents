import { z } from "zod";
import type { ProjectDocument } from "./device";
import { restoreProject } from "@/domain/restoreProject";

export const coordinates = {
  frame: "scene_world_m",
  length_unit: "m",
  up_axis: "Y",
} as const;
const data = z.record(z.string(), z.unknown());
const metadata = z.object({
  sceneId: z.string().min(1).max(160),
  revision: z.number().int().nonnegative(),
  source: z.enum(["local", "imported", "generated", "builtin"]),
  sampleOrder: z
    .object({ instruction: z.string(), requirements: data.optional() })
    .optional(),
  published: z.boolean().optional(),
  initial: data,
  environment: z.array(data),
  drive_groups: data,
  locations: data,
  slots: z.array(data),
  artifacts: z.array(data),
});
const sceneFile = metadata.extend({
  format: z.literal("agentic-scene/1"),
  name: z.string().trim().min(1),
  coordinate_system: z.object({
    frame: z.literal(coordinates.frame),
    length_unit: z.literal("m"),
    up_axis: z.literal("Y"),
  }),
  project: z.unknown(),
});
export type SceneMeta = z.infer<typeof metadata>;
export type SceneDocument = Omit<z.infer<typeof sceneFile>, "project"> & {
  project: ProjectDocument;
};
export type LibraryRow = Pick<
  SceneDocument,
  "name" | "sceneId" | "revision" | "source"
>;

export function sceneMeta(
  project: ProjectDocument,
  source: SceneMeta["source"] = "local",
): SceneMeta {
  const pkg = project.scenePackages?.[0]?.bundle;
  return {
    sceneId: source === "builtin" && pkg ? pkg.id : project.id,
    revision: 0,
    source,
    initial: pkg?.initial ?? {},
    environment: pkg?.environment ?? [],
    drive_groups: pkg?.drive_groups ?? {},
    locations: {},
    slots: [],
    artifacts: [],
  };
}

export function makeSceneDocument(
  project: ProjectDocument,
  meta: SceneMeta,
): SceneDocument {
  return {
    format: "agentic-scene/1",
    ...meta,
    name: project.name,
    coordinate_system: coordinates,
    project,
  };
}

/** JSON contains references, never downloaded model bytes, selection or runtime snapshots. */
export async function readSceneDocument(raw: unknown): Promise<SceneDocument> {
  if (
    raw &&
    typeof raw === "object" &&
    "format" in raw &&
    raw.format === "agentic-scene/1"
  ) {
    const doc = sceneFile.parse(raw);
    const project = await restoreProject(doc.project);
    if (project.name !== doc.name) throw new Error("场景名称与项目名称不一致");
    return { ...doc, project };
  }
  const project = await restoreProject(raw);
  return makeSceneDocument(project, sceneMeta(project, "imported"));
}

export function metadataOf(doc: SceneDocument): SceneMeta {
  return metadata.parse(doc);
}
