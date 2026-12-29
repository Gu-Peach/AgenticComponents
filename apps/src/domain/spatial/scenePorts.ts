import { Quaternion, Vector3 } from "three";
import type {
  Vec3,
  DeviceInstance,
  DeviceDefinition,
} from "@/contracts/device";
import type { ScenePackageInstance } from "@/contracts/scene-package";
import { resolveParameters } from "@/validation/contracts";
import { resolveInterfaceFrame } from "@/domain/resolveInterfaceFrame";

type Device = ScenePackageInstance["bundle"]["devices"][number];
type Port = { id: string; name: string; position: Vec3 };
const record = (value: unknown) =>
  value && typeof value === "object" ? (value as Record<string, unknown>) : {};
const vector = (value: unknown): value is Vec3 =>
  Array.isArray(value) && value.length === 3 && value.every(Number.isFinite);

/** Convert calibrated world positions back to the local frame of the animated GLB root. */
export function scenePorts(device: Device) {
  const result: Port[] = [];
  if (device.node_binding.status !== "bound") return result;
  const geometry = record(device.geometry);
  const position = geometry.world_position;
  const rotation = geometry.world_rotation;
  const interfaces = device.contract.interfaces;
  if (
    !Array.isArray(interfaces) ||
    !vector(position) ||
    !Array.isArray(rotation) ||
    rotation.length !== 4 ||
    !rotation.every(Number.isFinite)
  )
    return result;
  const inverse = new Quaternion().fromArray(rotation).normalize().invert();
  for (const value of interfaces) {
    const port = record(value),
      id = port.interface_id;
    if (typeof id !== "string") continue;
    const point = Object.values(record(device.locations))
      .map(record)
      .find(
        (p) =>
          p.interface_id === id &&
          p.frame === "scene_world_m" &&
          vector(p.position),
      );
    const local = point
      ? new Vector3(...(point.position as Vec3))
          .sub(new Vector3(...position))
          .applyQuaternion(inverse)
          .toArray()
      : record(port.local_frame).position;
    if (vector(local))
      result.push({ id, name: String(port.name ?? id), position: local });
  }
  return result;
}

export function instancePorts(
  definition: DeviceDefinition,
  instance: DeviceInstance,
) {
  const params = resolveParameters(definition, instance.paramOverrides);
  return (definition.spatialInterfaces ?? []).flatMap((port) => {
    try {
      const frame = resolveInterfaceFrame(port, definition, params);
      return frame
        ? [{ id: port.interface_id, name: port.name, ...frame }]
        : [];
    } catch {
      return [];
    }
  });
}
