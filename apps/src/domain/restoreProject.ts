import type { DeviceInstance } from "@/contracts/device";
import legacy from "@/data/legacy-workcell-signatures.json";
import { parseProject } from "@/validation/contracts";
import { untitledProjectName } from "./catalog";
import { sha256 } from "./validateGlb";

const legacyDefinitions = new Map(Object.entries(legacy.definitions));
const legacyInstances = new Map(Object.entries(legacy.instances));

// The original arm and belt had different type profiles before their model
// calibrations changed. Match the shipped records independently of JSON key order.
async function matchesOriginal(
  value: unknown,
  expected: string | string[] | undefined,
) {
  if (!expected) return false;
  const json = JSON.stringify(value, (_, item) =>
    item && typeof item === "object" && !Array.isArray(item)
      ? Object.fromEntries(
          Object.keys(item)
            .sort()
            .map((key) => [key, item[key]]),
        )
      : item,
  );
  const digest = await sha256(new TextEncoder().encode(json).buffer);
  return typeof expected === "string"
    ? digest === expected
    : expected.includes(digest);
}

export async function restoreProject(value: unknown) {
  const project = parseProject(value);
  if (project.id !== legacy.id || !globalThis.crypto?.subtle) return project;

  const originalDefinitions = new Set<string>();
  for (const def of project.definitions) {
    if (await matchesOriginal(def, legacyDefinitions.get(def.specId)))
      originalDefinitions.add(def.specId);
  }

  const plc = (await matchesOriginal(project.plc, legacy.plc))
    ? ""
    : project.plc;
  const connected = new Set(
    (project.connections ?? []).flatMap((c) => [
      c.a.instanceId,
      c.b.instanceId,
    ]),
  );
  const instances: DeviceInstance[] = [];
  for (const item of project.instances) {
    if (
      originalDefinitions.has(item.specId) &&
      !connected.has(item.instanceId) &&
      !plc.includes(item.instanceId) &&
      !plc.includes(item.name) &&
      (await matchesOriginal(item, legacyInstances.get(item.instanceId)))
    )
      continue;
    instances.push(item);
  }
  const used = new Set(instances.map((item) => item.specId));
  const definitions = project.definitions.filter(
    (def) => !originalDefinitions.has(def.specId) || used.has(def.specId),
  );
  if (
    instances.length === project.instances.length &&
    definitions.length === project.definitions.length &&
    plc === project.plc
  )
    return project;
  return {
    ...project,
    name: project.name === legacy.name ? untitledProjectName : project.name,
    plc,
    instances,
    definitions,
    revision: project.revision + 1,
  };
}
