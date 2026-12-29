import type {
  DeviceDefinition,
  DeviceInstance,
  ProjectDocument,
  Vec3,
} from "@/contracts/device";
import { findSnap } from "@/domain/spatial/snap";

export function placeOnFloor(
  project: ProjectDocument,
  definition: DeviceDefinition,
  instance: DeviceInstance,
  position: Vec3,
  snap: boolean,
) {
  const defs = project.definitions.some((d) => d.specId === definition.specId)
    ? project.definitions
    : [...project.definitions, definition];
  const moving = {
    ...instance,
    transform: { ...instance.transform, position },
  };
  const candidate = snap
    ? findSnap({ ...project, definitions: defs }, moving)
    : null;
  return {
    instance: {
      ...moving,
      transform: candidate?.transform ?? moving.transform,
    },
    candidate,
  };
}
