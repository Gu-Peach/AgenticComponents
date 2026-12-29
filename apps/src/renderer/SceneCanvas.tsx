"use client";
import { WorkshopFloor } from "./WorkshopFloor";
import { ProcessOverlay } from "./ProcessOverlay";
import { useJobs } from "@/stores/jobs";
import { usePalette } from "@/styles/appearance";
import { useDisplay } from "@/stores/display";
import { ImportedModel } from "./ImportedModel";
import { CatalogDropTarget } from "./CatalogDropTarget";
import { ScenePackageObject } from "./ScenePackageObject";
import { RobotDebugOverlay } from "./RobotDebugOverlay";
import { RuntimeSceneBridge } from "./RuntimeSceneBridge";
import { runtimeController } from "@/services/RuntimeController";
import { sceneRuntimeController } from "@/services/SceneRuntimeController";
import { preview } from "@/runtime/services";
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
import type {
  DeviceDefinition,
  DeviceInstance,
  Vec3,
} from "@/contracts/device";
import { sceneObjects } from "./SceneObjectRegistry";

function Device({
  instance,
  definition,
  assetId,
  selected,
}: {
  instance: DeviceInstance;
  definition: DeviceDefinition;
  assetId: string;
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
  const full = useDisplay((s) => s.full);
  const interfaces = useJobs((s) => s.layers.interfaces);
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
            <ImportedModel
              key={assetId}
              assetId={assetId}
              instanceId={instance.instanceId}
              selected={selected}
            />
          </group>
          {selected && instance.visible && interfaces && (
            <InterfaceMarkers
              definition={definition}
              instance={instance}
              occluder={body}
            />
          )}
        </group>
      </group>
      {selected && !locked && !full && (
        <DeviceTransformControls instance={instance} root={root} />
      )}
    </>
  );
}
function CameraRig({ token }: { token: number }) {
  const controls = useRef<OrbitControlsImpl>(null);
  const getSceneState = useThree((s) => s.get);
  const lastToken = useRef(token);
  useEffect(() => {
    if (token === lastToken.current) return;
    lastToken.current = token;
    const { camera, scene } = getSceneState();
    const fitAll = useDisplay.getState().fitAllToken === token;
    const id = fitAll ? null : useWorkspace.getState().selectedId;
    const root = id ? sceneObjects.node(id, "$root") : null;
    if (!controls.current) return;
    const state = useWorkspace.getState();
    const packageScene = state.project?.scenePackages?.find(
      (s) => s.id === (id ?? state.activeSceneId),
    );
    let bounds = root ? new Box3().setFromObject(root) : new Box3();
    if (packageScene) {
      const placed = new Box3();
      for (const d of packageScene.bundle.devices) {
        if (
          !fitAll &&
          state.selectedSceneDeviceId &&
          state.selectedSceneDeviceId !== d.instance_id
        )
          continue;
        if (
          typeof d.asset_kind === "string" &&
          d.asset_kind.startsWith("runtime_")
        )
          continue;
        const box = (
          d.geometry as { bounds?: { min: Vec3; max: Vec3 } } | undefined
        )?.bounds;
        if (box)
          placed.union(
            new Box3(new Vector3(...box.min), new Vector3(...box.max)),
          );
      }
      if (!placed.isEmpty()) {
        // Include nearby fixtures and safety fences. Ignore distant parked meshes.
        const assembly = sceneObjects.node(packageScene.id, "$root");
        const size = placed.getSize(new Vector3()).length();
        if (assembly && (fitAll || !state.selectedSceneDeviceId)) {
          const complete = new Box3().setFromObject(assembly);
          if (complete.getSize(new Vector3()).length() < size * 1.8)
            placed.union(complete);
        }
        bounds = placed;
      }
    } else if (!id && state.project?.instances.length) {
      bounds = new Box3();
      for (const instance of state.project.instances) {
        const object = sceneObjects.node(instance.instanceId, "$root");
        if (object && instance.visible) bounds.expandByObject(object);
      }
    }
    const usable =
      !bounds.isEmpty() &&
      [...bounds.min.toArray(), ...bounds.max.toArray()].every(Number.isFinite);
    const center = usable
      ? bounds.getCenter(new Vector3())
      : new Vector3(0, 0.4, 0);
    const preset = useDisplay.getState().camera;
    const operator = packageScene?.bundle.devices.find(
      (d) => d.contract.device_type === "human_operator",
    );
    const front = (operator?.geometry as { world_position?: Vec3 } | undefined)
      ?.world_position;
    const viewing =
      front && front[0] < center.x
        ? new Vector3(-1, 1.04, 1)
        : new Vector3(1, 0.8, 1.2);
    const direction = (
      preset === "top"
        ? new Vector3(0, 1, 0.0001)
        : preset === "side"
          ? new Vector3(0.05, 0.235, 1)
          : viewing
    ).normalize();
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
  }, [token, getSceneState]);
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
function motionChanges(listener: () => void) {
  const unsubscribe = [
    runtimeController.subscribe(listener),
    sceneRuntimeController.subscribe(listener),
    preview.subscribe(listener),
  ];
  return () => {
    for (const stop of unsubscribe) stop();
  };
}
function isMoving() {
  const active = sceneRuntimeController.activeSessionId();
  const scene = active ? sceneRuntimeController.snapshot(active) : undefined;
  const cell = runtimeController.snapshot();
  return [
    scene?.status,
    cell.workcell?.status,
    cell.status,
    preview.getSnapshot().status,
  ].some((state) => state === "running" || state === "stopping");
}
export default function SceneCanvas() {
  const colors = usePalette();
  const full = useDisplay((s) => s.full);
  const project = useWorkspace((s) => s.project);
  const selectedId = useWorkspace((s) => s.selectedId);
  const focusToken = useWorkspace((s) => s.focusToken);
  const [ready, setReady] = useState(false);
  const animating = useSyncExternalStore(motionChanges, isMoving, () => false);
  const manipulating = useInteraction((s) => !!s.drag);
  const selected = project?.instances.find(
    (i) => i.instanceId === selectedId && i.visible,
  );
  const selectedAsset =
    selected &&
    project?.definitions.find((d) => d.specId === selected.specId)?.asset
      .assetId;
  return (
    <CanvasBoundary>
      <Canvas
        data-scene-ready={ready ? "true" : "false"}
        frameloop={!ready || animating || manipulating ? "always" : "demand"}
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
        <color attach="background" args={[colors.bg]} />
        <fog attach="fog" args={["#171e26", 20, 55]} color={colors.bg} />
        <ambientLight intensity={1.1} />
        <hemisphereLight args={["#b2d9ee", "#394452", 1.4]} />
        <WorkshopLight active={animating} />
        <WorkshopFloor />
        {project?.instances.map((i) => {
          const d = project.definitions.find((d) => d.specId === i.specId);
          return d?.asset.assetId ? (
            <Device
              key={i.instanceId}
              instance={i}
              definition={d}
              assetId={d.asset.assetId}
              selected={selectedId === i.instanceId}
            />
          ) : null;
        })}
        <RuntimeSceneBridge />
        <CatalogDropTarget />
        {project?.scenePackages?.map((scene) => (
          <ScenePackageObject key={scene.id} scene={scene} />
        ))}
        <RobotDebugOverlay />
        <ProcessOverlay />
        <CameraRig token={focusToken} />
        <FrameReady onReady={() => setReady(true)} />
        {!full && (
          <GizmoHelper alignment="top-right" margin={[55, 100]}>
            <GizmoViewport
              axisColors={["#e67f79", "#8fca94", "#75aee1"]}
              labelColor={colors.mode === "light" ? "#172533" : "#f8fafc"}
              hideNegativeAxes
            />
          </GizmoHelper>
        )}
      </Canvas>
      {ready && selected && selectedAsset && (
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

/** Avoid spending every frame on a 2048² shadow pass while the controls are lagging.
 * Camera, meshes, physics and the planner's calibrated observation images are unchanged. */
function WorkshopLight({ active }: { active: boolean }) {
  const [quality, setQuality] = useState<"full" | "reduced" | "unshadowed">(
    "full",
  );
  const slow = useRef(0),
    fast = useRef(0);
  useFrame((_, dt) => {
    if (!active || document.hidden) {
      slow.current = 0;
      fast.current = 0;
      return;
    }
    slow.current =
      dt > 0.085 ? slow.current + 1 : Math.max(0, slow.current - 2);
    fast.current = dt < 0.025 ? fast.current + 1 : 0;
    if (slow.current >= 10 && quality !== "unshadowed") {
      setQuality(quality === "full" ? "reduced" : "unshadowed");
      slow.current = 0;
    }
    if (fast.current >= 150 && quality !== "full") {
      setQuality(quality === "reduced" ? "full" : "reduced");
      fast.current = 0;
    }
  });
  const mode = active ? quality : "full";
  const size = mode === "full" ? 2048 : 768;
  return (
    <directionalLight
      key={mode}
      position={[5, 10, 5]}
      intensity={3}
      castShadow={mode !== "unshadowed"}
      shadow-mapSize={[size, size]}
      shadow-camera-left={-12}
      shadow-camera-right={12}
      shadow-camera-top={12}
      shadow-camera-bottom={-12}
      shadow-bias={-0.0005}
    />
  );
}
function FrameReady({ onReady }: { onReady: () => void }) {
  const invalidate = useThree((s) => s.invalidate);
  useEffect(() => {
    // Imperative material changes, visibility and selected ports also need a fresh frame.
    const ui = useWorkspace.subscribe((s, old) => {
      if (
        s.project !== old.project ||
        s.selectedId !== old.selectedId ||
        s.selectedSceneDeviceId !== old.selectedSceneDeviceId ||
        s.selectedInterface !== old.selectedInterface ||
        s.focusToken !== old.focusToken ||
        s.modelNodes !== old.modelNodes ||
        s.documentLocked !== old.documentLocked
      )
        invalidate(2);
    });
    const updateLastFrame = motionChanges(() => {
      if (!isMoving()) invalidate(2);
    });
    const plans = useJobs.subscribe((s, old) => {
      if (
        s.result !== old.result ||
        s.pointId !== old.pointId ||
        s.stepId !== old.stepId ||
        s.layers !== old.layers ||
        s.xray !== old.xray
      )
        invalidate(2);
    });
    return () => {
      ui();
      plans();
      updateLastFrame();
    };
  }, [invalidate]);
  const frames = useRef(0);
  useFrame(() => {
    if (++frames.current === 2) onReady();
  });
  return null;
}
