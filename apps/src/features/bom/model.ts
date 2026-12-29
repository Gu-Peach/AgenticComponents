import {
  sceneBundleAssets,
  sceneMeshOwners,
  type ScenePackageInstance,
} from "@/contracts/scene-package";
import { projectMountParents } from "@/domain/spatial/mounts";
import { icons } from "@/components/ui/DeviceIcon";
import type { DeviceType, ProjectDocument } from "@/contracts/device";
import { useWorkspace } from "@/stores/workspace";

export function records(raw: unknown): Record<string, unknown>[] {
  return Array.isArray(raw)
    ? raw.filter((v) => v && typeof v === "object")
    : [];
}
export interface BomMember {
  id: string;
  name: string;
  type?: DeviceType;
  version: string;
  scene?: ScenePackageInstance;
  parent?: string;
  hidden: boolean;
  bound: boolean;
  behaviors: string[];
  ports: string[];
  signals: string[];
}
export function members(project: ProjectDocument): BomMember[] {
  const parents = projectMountParents(project);
  const devices: BomMember[] = project.instances.map((instance) => {
    const definition = project.definitions.find(
      (def) => def.specId === instance.specId,
    )!;
    return {
      id: instance.instanceId,
      name: instance.name,
      type: definition.deviceType,
      version: definition.revision,
      parent: parents.get(instance.instanceId)?.instanceId,
      hidden: !instance.visible,
      bound: !!definition.asset.assetId,
      behaviors: definition.behaviors.map((b) => b.id),
      ports: definition.spatialInterfaces?.map((p) => p.interface_id) ?? [],
      signals: definition.interfaces.map((p) => p.id),
    };
  });
  for (const scene of project.scenePackages ?? []) {
    const bound = new Set(sceneMeshOwners(scene.bundle).values());
    for (const asset of sceneBundleAssets(scene.bundle)) {
      const device = scene.bundle.devices.find(
        (d) => d.instance_id === asset.id,
      )!;
      const c = device.contract;
      const mount = scene.bundle.connections?.find((edge) =>
        [edge.a, edge.b].some(
          (e) => e.instanceId === asset.id && e.interfaceId === "mount_base",
        ),
      );
      devices.push({
        id: asset.id,
        name: asset.name.split(/[：:]/)[0] || asset.id,
        type: Object.hasOwn(icons, asset.type)
          ? (asset.type as DeviceType)
          : undefined,
        version: String(c.version ?? c.contract_version ?? "未发布"),
        scene,
        hidden: scene.hiddenDeviceIds?.includes(asset.id) ?? false,
        bound: bound.has(asset.id),
        parent:
          mount &&
          (mount.a.instanceId === asset.id
            ? mount.b.instanceId
            : mount.a.instanceId),
        behaviors: records(c.transport_behaviors).map((b) =>
          String(b.behavior_id),
        ),
        ports: records(c.interfaces).map((b) => String(b.interface_id)),
        signals: records(c.signal_ports).map(
          (b) =>
            String(b.direction === "input" ? "IN" : "OUT") + " · " + b.port_id,
        ),
      });
    }
  }
  return devices;
}
export function toggleVisibility(member: BomMember) {
  const state = useWorkspace.getState();
  if (state.documentLocked) return;
  if (!member.scene) {
    state.updateInstance(member.id, { visible: member.hidden });
    return;
  }
  state.updateProject((p) => ({
    ...p,
    scenePackages: p.scenePackages?.map((scene) => {
      if (scene.id !== member.scene?.id) return scene;
      const ids = scene.hiddenDeviceIds ?? [];
      return {
        ...scene,
        hiddenDeviceIds: member.hidden
          ? ids.filter((id) => id !== member.id)
          : [...ids, member.id],
      };
    }),
  }));
}
