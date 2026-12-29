import { useEffect, useState, useMemo } from "react";
import { useThree } from "@react-three/fiber";
import {
  Plane,
  Raycaster,
  Vector2,
  Vector3,
  Mesh,
  MeshBasicMaterial,
  type Object3D,
} from "three";
import { addPublicAsset, reportError } from "@/commands/workspaceCommands";
import { catalogDragType, type CatalogEntry } from "@/contracts/catalog";
import type { DeviceDefinition, Vec3 } from "@/contracts/device";
import { useWorkspace } from "@/stores/workspace";
import { useInteraction } from "@/stores/interaction";
import { instantiate } from "@/domain/catalog";
import { placeOnFloor } from "@/editor/catalogPlacement";
import {
  fetchPublicDefinition,
  fetchPublicModel,
} from "@/services/PublicModelCatalog";
import { acquireModel } from "@/services/ModelRepository";

function Ghost({ entry, point }: { entry: CatalogEntry; point: Vec3 }) {
  const [preview, set] = useState<{
    model: Object3D;
    definition: DeviceDefinition;
  }>();
  const project = useWorkspace((s) => s.project);
  const snap = useInteraction((s) => s.snapEnabled);
  useEffect(() => {
    let live = true;
    let release: (() => void) | undefined;
    void fetchPublicDefinition(entry)
      .then(async (definition) => {
        if (!live) return;
        const loaded = await acquireModel("sha256-" + entry.modelSha256, () =>
          fetchPublicModel(entry),
        );
        if (!live) {
          loaded.release();
          return;
        }
        const mat = new MeshBasicMaterial({
          color: "#55d4da",
          transparent: true,
          opacity: 0.36,
          depthWrite: false,
        });
        const original = new Map<Mesh, Mesh["material"]>();
        loaded.root.traverse((o) => {
          if (o instanceof Mesh) {
            original.set(o, o.material);
            o.material = mat;
          }
        });
        release = () => {
          for (const [mesh, material] of original) mesh.material = material;
          mat.dispose();
          loaded.release();
        };
        set({ model: loaded.root, definition });
      })
      .catch(() => {
        /* A drop reports load failures without committing an instance. */
      });
    return () => {
      live = false;
      release?.();
    };
  }, [entry]);
  const item = useMemo(
    () => (preview ? instantiate(preview.definition, 0) : null),
    [preview],
  );
  if (!preview || !item || !project)
    return (
      <mesh position={point}>
        <ringGeometry args={[0.1, 0.13]} />
        <meshBasicMaterial color="#55d4da" />
      </mesh>
    );
  const {
    instance: { transform },
  } = placeOnFloor(project, preview.definition, item, point, snap);
  const offset = preview.definition.asset.importTransform;
  return (
    <group
      name="catalog-preview"
      position={transform.position}
      rotation={transform.rotation}
      scale={transform.scale}
    >
      <group
        position={offset?.position}
        rotation={offset?.rotation}
        scale={offset?.scale}
      >
        <primitive object={preview.model} dispose={null} />
      </group>
    </group>
  );
}

export function CatalogDropTarget() {
  const { gl, camera } = useThree();
  const entry = useInteraction((s) => s.catalogDrag);
  const [hover, setHover] = useState<Vec3 | null>(null);
  useEffect(() => {
    const canvas = gl.domElement;
    const floor = new Plane(new Vector3(0, 1, 0), 0);
    const raycaster = new Raycaster();
    function intersect(e: DragEvent): Vec3 | null {
      const box = canvas.getBoundingClientRect();
      raycaster.setFromCamera(
        new Vector2(
          ((e.clientX - box.left) / box.width) * 2 - 1,
          1 - ((e.clientY - box.top) / box.height) * 2,
        ),
        camera,
      );
      const point = raycaster.ray.intersectPlane(floor, new Vector3());
      return point ? [point.x, 0, point.z] : null;
    }
    function dragOver(e: DragEvent) {
      if (!e.dataTransfer?.types.includes(catalogDragType)) return;
      e.preventDefault();
      const state = useWorkspace.getState();
      const point =
        state.documentLocked || state.addingAsset ? null : intersect(e);
      e.dataTransfer.dropEffect = point ? "copy" : "none";
      setHover(point);
    }
    function leave() {
      setHover(null);
    }
    function drop(e: DragEvent) {
      if (!e.dataTransfer?.types.includes(catalogDragType)) return;
      e.preventDefault();
      leave();
      const state = useWorkspace.getState();
      if (!state.project || state.documentLocked || state.addingAsset) return;
      const id = e.dataTransfer.getData(catalogDragType);
      const item = state.publicEntries.find((i) => i.specId === id);
      const point = intersect(e);
      if (item && point) void addPublicAsset(item, point).catch(reportError);
    }
    canvas.addEventListener("dragover", dragOver);
    canvas.addEventListener("dragleave", leave);
    window.addEventListener("dragend", leave);
    canvas.addEventListener("drop", drop);
    return () => {
      canvas.removeEventListener("dragover", dragOver);
      canvas.removeEventListener("dragleave", leave);
      window.removeEventListener("dragend", leave);
      canvas.removeEventListener("drop", drop);
    };
  }, [gl, camera]);
  return entry && hover ? (
    <Ghost key={entry.specId} entry={entry} point={hover} />
  ) : null;
}
