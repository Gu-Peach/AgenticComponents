"use client";
import { ImportedModel } from "./ImportedModel";
import { ScenePackageObject } from "./ScenePackageObject";
import { RobotDebugOverlay } from "./RobotDebugOverlay";
import { RuntimeSceneBridge } from "./RuntimeSceneBridge";
import { runtimeController } from "@/services/RuntimeController";
import { bodyVisualPose } from "@/domain/runtime/bodyVisualPose";
import { DeviceTransformControls } from "./DeviceTransformControls";
import { useInteraction } from "@/stores/interaction";
import {
  Component,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import { Canvas, useThree, useFrame } from "@react-three/fiber";
import { OrbitControls, GizmoHelper, GizmoViewport } from "@react-three/drei";
import { Box3, Fog, Group, PerspectiveCamera, Vector3 } from "three";
import type { ComponentRef } from "react";
type OrbitControlsImpl = ComponentRef<typeof OrbitControls>;
import { InterfaceMarkers } from "./InterfaceMarkers";
import { useWorkspace } from "@/stores/workspace";
import type { DeviceDefinition, DeviceInstance } from "@/contracts/device";
import { DeviceShape } from "./DeviceShape";
import { sceneObjects } from "./SceneObjectRegistry";

function Device({
  instance,
  definition,
  selected,
}: {
  instance: DeviceInstance;
  definition: DeviceDefinition;
  selected: boolean;
}) {
  const root = useRef<Group>(null!);
  const runtime = useSyncExternalStore(
    runtimeController.subscribe,
    runtimeController.snapshot,
    runtimeController.snapshot,
  );
  const authored = useInteraction((s) =>
    s.drag?.instanceId === instance.instanceId
      ? s.drag.transform
      : instance.transform,
  );
  const offset = runtime.mounted?.offsets[instance.instanceId];
  const live = offset
    ? {
        ...authored,
        position: new Vector3(...authored.position)
          .add(new Vector3(...offset))
          .toArray(),
      }
    : (["ready", "running", "paused"].includes(runtime.status) ||
          !!runtime.workcell) &&
        runtime.subjectId === instance.instanceId &&
        runtime.materialInstanceId &&
        runtime.pose &&
        runtime.bodyLocalMatrix
      ? bodyVisualPose(runtime.pose, runtime.bodyLocalMatrix)
      : authored;
  const locked = useWorkspace((s) => s.documentLocked);
  const body = useRef<Group>(null!);
  useEffect(
    () =>
      root.current
        ? sceneObjects.register(instance.instanceId, root.current)
        : undefined,
    [instance.instanceId],
  );
  return (
    <>
      <group
        ref={root}
        visible={instance.visible}
        position={live.position}
        rotation={live.rotation}
        scale={live.scale}
        onClick={(e) => {
          e.stopPropagation();
          if (
            !useInteraction.getState().drag &&
            Date.now() > useInteraction.getState().suppressClickUntil
          )
            useWorkspace.getState().select(instance.instanceId);
        }}
        onDoubleClick={(e) => {
          e.stopPropagation();
          useWorkspace.setState((s) => ({
            selectedId: instance.instanceId,
            selectedSceneDeviceId: null,
            focusToken: s.focusToken + 1,
          }));
        }}
      >
        <group
          position={definition.asset.importTransform?.position}
          rotation={definition.asset.importTransform?.rotation}
          scale={definition.asset.importTransform?.scale}
        >
          <group ref={body}>
            {definition.asset.assetId ? (
              <ImportedModel
                key={definition.asset.assetId}
                assetId={definition.asset.assetId}
                instanceId={instance.instanceId}
                selected={selected}
              />
            ) : (
              <DeviceShape
                type={
                  definition.deviceType === "workpiece" &&
                  definition.typeSpecificContract.carrying
                    ? "workpiece_carrier"
                    : definition.deviceType
                }
              />
            )}
          </group>
          {selected && (
            <InterfaceMarkers
              definition={definition}
              instance={instance}
              occluder={body}
            />
          )}
        </group>
      </group>
      {selected && !locked && (
        <DeviceTransformControls instance={instance} root={root} />
      )}
    </>
  );
}
function CameraRig({ token }: { token: number }) {
  const controls = useRef<OrbitControlsImpl>(null);
  const camera = useThree((s) => s.camera);
  const scene = useThree((s) => s.scene);
  const lastToken = useRef(token);
  useEffect(() => {
    if (token === lastToken.current) return;
    lastToken.current = token;
    const id = useWorkspace.getState().selectedId;
    const root = id ? sceneObjects.node(id, "$root") : null;
    if (!controls.current) return;
    const bounds = root && new Box3().setFromObject(root);
    const usable =
      bounds &&
      !bounds.isEmpty() &&
      [...bounds.min.toArray(), ...bounds.max.toArray()].every(Number.isFinite);
    const center = usable
      ? bounds.getCenter(new Vector3())
      : new Vector3(0, 0.4, 0);
    const direction = new Vector3(1, 0.8, 1.2).normalize();
    let distance = 14;
    if (
      usable &&
      camera instanceof PerspectiveCamera &&
      Number.isFinite(camera.aspect) &&
      camera.aspect > 0
    ) {
      const right = new Vector3()
        .crossVectors(camera.up, direction)
        .normalize();
      const up = new Vector3().crossVectors(direction, right);
      const tanY = Math.tan((camera.getEffectiveFOV() * Math.PI) / 360);
      const tanX = tanY * camera.aspect;
      distance = 2;
      for (const x of [bounds.min.x, bounds.max.x])
        for (const y of [bounds.min.y, bounds.max.y])
          for (const z of [bounds.min.z, bounds.max.z]) {
            const corner = new Vector3(x, y, z).sub(center);
            distance = Math.max(
              distance,
              corner.dot(direction) +
                1.12 *
                  Math.max(
                    Math.abs(corner.dot(right)) / tanX,
                    Math.abs(corner.dot(up)) / tanY,
                  ),
            );
          }
    }
    controls.current.maxDistance = Math.max(45, distance * 1.5);
    camera.position.copy(center).addScaledVector(direction, distance);
    if (scene.fog instanceof Fog) {
      scene.fog.near = Math.max(20, distance);
      scene.fog.far = Math.max(55, distance * 2.5);
    }
    controls.current.target.copy(center);
    controls.current.update();
  }, [token, camera, scene]);
  return (
    <OrbitControls
      ref={controls}
      makeDefault
      minDistance={1}
      maxDistance={45}
      maxPolarAngle={Math.PI * 0.49}
      target={[0, 0.4, 0]}
    />
  );
}
class CanvasBoundary extends Component<
  { children: ReactNode },
  { failed: boolean }
> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? (
      <div className="empty-state">
        三维视口不可用，请检查浏览器 WebGL 支持。设备与项目面板仍可使用。
      </div>
    ) : (
      this.props.children
    );
  }
}
export default function SceneCanvas() {
  const project = useWorkspace((s) => s.project);
  const selectedId = useWorkspace((s) => s.selectedId);
  const focusToken = useWorkspace((s) => s.focusToken);
  const [ready, setReady] = useState(false);
  const selected = project?.instances.find((i) => i.instanceId === selectedId);
  return (
    <CanvasBoundary>
      <Canvas
        data-scene-ready={ready ? "true" : "false"}
        shadows
        dpr={[1, 1.5]}
        camera={{ position: [9, 7.5, 10], fov: 43 }}
        gl={{ antialias: true }}
        onPointerMissed={() => {
          if (
            !useInteraction.getState().drag &&
            Date.now() > useInteraction.getState().suppressClickUntil
          )
            useWorkspace.getState().select(null);
        }}
      >
        <color attach="background" args={["#171e26"]} />
        <fog attach="fog" args={["#171e26", 20, 55]} />
        <ambientLight intensity={1.1} />
        <hemisphereLight args={["#b2d9ee", "#394452", 1.4]} />
        <directionalLight
          position={[5, 10, 5]}
          intensity={3}
          castShadow
          shadow-mapSize={[2048, 2048]}
          shadow-camera-left={-12}
          shadow-camera-right={12}
          shadow-camera-top={12}
          shadow-camera-bottom={-12}
          shadow-bias={-0.0005}
        />
        <mesh
          rotation={[-Math.PI / 2, 0, 0]}
          position={[0, -0.025, 0]}
          receiveShadow
        >
          <planeGeometry args={[200, 200]} />
          <meshStandardMaterial color="#202b35" roughness={0.9} />
        </mesh>
        <gridHelper
          position={[0, -0.01, 0]}
          args={[100, 200, "#455968", "#34424f"]}
        />
        {project?.instances.map((i) => {
          const d = project.definitions.find((d) => d.specId === i.specId);
          return d ? (
            <Device
              key={i.instanceId}
              instance={i}
              definition={d}
              selected={selectedId === i.instanceId}
            />
          ) : null;
        })}
        <RuntimeSceneBridge />
        {project?.scenePackages?.map((scene) => (
          <ScenePackageObject key={scene.id} scene={scene} />
        ))}
        <RobotDebugOverlay />
        <CameraRig token={focusToken} />
        <FrameReady onReady={() => setReady(true)} />
        <GizmoHelper alignment="top-right" margin={[55, 60]}>
          <GizmoViewport
            axisColors={["#e67f79", "#8fca94", "#75aee1"]}
            labelColor="#e7edf4"
            hideNegativeAxes
          />
        </GizmoHelper>
      </Canvas>
      {ready && selected && (
        <div className="viewport-selection">
          <div className="scene-label">
            {selected.name}
            <span>SELECTED</span>
          </div>
        </div>
      )}
    </CanvasBoundary>
  );
}

function FrameReady({ onReady }: { onReady: () => void }) {
  const frames = useRef(0);
  useFrame(() => {
    if (++frames.current === 2) onReady();
  });
  return null;
}
