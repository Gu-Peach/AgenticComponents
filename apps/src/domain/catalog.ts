import type {
  DeviceDefinition,
  DeviceInstance,
  ProjectDocument,
} from "@/contracts/device";

export const untitledProjectName = "未命名项目";

// Version 1 files require a name even when the user has not named the draft.
export function projectDisplayName(name?: string) {
  return name === untitledProjectName ? "" : (name ?? "");
}

export function createEmptyProject(): ProjectDocument {
  return {
    format: "agentic-workbench",
    version: 1,
    id: crypto.randomUUID(),
    name: untitledProjectName,
    revision: 0,
    definitions: [],
    instances: [],
    assets: [],
    plc: "",
  };
}

export function instantiate(
  def: DeviceDefinition,
  index: number,
): DeviceInstance {
  return {
    instanceId: `${def.deviceType}-${crypto.randomUUID().slice(0, 8)}`,
    specId: def.specId,
    specRevision: def.revision,
    name: `${def.name} ${String(index + 1).padStart(2, "0")}`,
    visible: true,
    transform: {
      position: [(index % 4) * 2 - 3, 0, Math.floor(index / 4) * 2 - 2],
      rotation: [0, 0, 0],
      scale: [1, 1, 1],
    },
    paramOverrides: {},
    bindings: {},
  };
}
