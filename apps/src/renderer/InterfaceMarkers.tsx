import { usePalette } from "@/styles/appearance";
import { useRef, useMemo, type RefObject } from "react";
import { useFrame } from "@react-three/fiber";
import { scenePorts, instancePorts } from "@/domain/spatial/scenePorts";
import type { ScenePackageInstance } from "@/contracts/scene-package";
import { useJobs } from "@/stores/jobs";
import { jumpSection, useDisplay } from "@/stores/display";
import { Html } from "@react-three/drei";
import { Quaternion, Vector3, type Object3D } from "three";
import type { DeviceDefinition, DeviceInstance } from "@/contracts/device";
import { useWorkspace } from "@/stores/workspace";
export function InterfaceMarkers({
  definition,
  instance,
  occluder,
}: {
  definition: DeviceDefinition;
  instance: DeviceInstance;
  occluder: RefObject<Object3D>;
}) {
  const colors = usePalette();
  const active = useWorkspace((s) => s.selectedInterface);
  return (
    <group name="interface-overlays">
      {instancePorts(definition, instance).map((frame) => {
        const port = { interface_id: frame.id, name: frame.name };
        const q = new Quaternion().setFromUnitVectors(
          new Vector3(0, 1, 0),
          new Vector3(...frame.forward),
        );
        return (
          <group key={port.interface_id} position={frame.position}>
            <Html center occlude={[occluder]} zIndexRange={[20, 0]}>
              <button
                type="button"
                className={`interface-dot ${active === port.interface_id ? "active" : ""}`}
                aria-label={`接口 ${port.name}`}
                data-interface-id={port.interface_id}
                data-local-position={frame.position.join(",")}
                title={`${port.name} · ${port.interface_id}`}
                onClick={(e) => {
                  e.stopPropagation();
                  jumpSection("interface-" + port.interface_id);
                  useWorkspace.setState({
                    selectedInterface: port.interface_id,
                  });
                }}
              >
                <span className="interface-tooltip">{port.name}</span>
              </button>
            </Html>
            {active === port.interface_id && (
              <group quaternion={q}>
                <mesh position={[0, 0.07, 0]}>
                  <cylinderGeometry args={[0.004, 0.004, 0.14, 6]} />
                  <meshBasicMaterial color={colors.port} />
                </mesh>
                <mesh position={[0, 0.16, 0]}>
                  <coneGeometry args={[0.018, 0.05, 8]} />
                  <meshBasicMaterial color={colors.port} />
                </mesh>
              </group>
            )}
          </group>
        );
      })}
    </group>
  );
}

/** Follow the animated node without injecting helpers into the GLB hierarchy. */
export function PackageMarkers({
  scene,
  model,
  deviceId,
}: {
  scene: ScenePackageInstance;
  model: Object3D;
  deviceId: string;
}) {
  const group = useRef<import("three").Group>(null!);
  const active = useWorkspace((s) => s.selectedInterface);
  const enabled = useJobs((s) => s.layers.interfaces);
  const full = useDisplay((s) => s.full);
  const device = scene.bundle.devices.find(
    (row) => row.instance_id === deviceId,
  );
  const ports = useMemo(() => (device ? scenePorts(device) : []), [device]);
  const owner = useMemo(() => {
    if (!device) return;
    const index =
      (device.node_binding.root as { index?: number } | undefined)?.index ??
      device.node_binding.node_indices[0];
    if (index === undefined) return;
    let node: Object3D | undefined;
    model.traverse((item) => {
      if (item.userData.sceneNodeIndex === index) node = item;
    });
    return node;
  }, [device, model]);
  useFrame(() => {
    if (!owner || !group.current) return;
    owner.getWorldPosition(group.current.position);
    owner.getWorldQuaternion(group.current.quaternion);
  });
  if (
    !enabled ||
    !ports.length ||
    !owner ||
    scene.hiddenDeviceIds?.includes(deviceId)
  )
    return null;
  return (
    <group ref={group} name="published-interface-overlays">
      {ports.map((p) => (
        <Html key={p.id} position={p.position} center zIndexRange={[9, 8]}>
          <button
            type="button"
            className={"interface-dot" + (active === p.id ? " active" : "")}
            aria-label={"接口 " + deviceId + " · " + p.name}
            tabIndex={full ? -1 : 0}
            data-interface-id={p.id}
            data-device-id={deviceId}
            data-local-position={p.position.join(",")}
            aria-pressed={active === p.id}
            title={deviceId + " · " + p.name + " · " + p.id}
            onClick={(e) => {
              e.stopPropagation();
              useWorkspace.setState({ selectedInterface: p.id });
              if (!full) jumpSection("inspector-spatial-" + p.id);
            }}
          >
            <span className="interface-tooltip">{p.name}</span>
          </button>
        </Html>
      ))}
    </group>
  );
}
