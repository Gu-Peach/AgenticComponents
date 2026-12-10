import { useEffect } from "react";
import { useThree } from "@react-three/fiber";
import { Plane, Raycaster, Vector2, Vector3 } from "three";
import { addPublicAsset, reportError } from "@/commands/workspaceCommands";
import { catalogDragType } from "@/contracts/catalog";
import { useWorkspace } from "@/stores/workspace";

export function CatalogDropTarget() {
  const { gl, camera } = useThree();
  useEffect(() => {
    const canvas = gl.domElement;
    const floor = new Plane(new Vector3(0, 1, 0), 0);
    const raycaster = new Raycaster();

    function dragOver(event: DragEvent) {
      const data = event.dataTransfer;
      if (!data?.types.includes(catalogDragType)) return;
      event.preventDefault();
      const state = useWorkspace.getState();
      data.dropEffect =
        state.documentLocked || state.addingAsset ? "none" : "copy";
    }

    function drop(event: DragEvent) {
      const data = event.dataTransfer;
      if (!data?.types.includes(catalogDragType)) return;
      event.preventDefault();
      const state = useWorkspace.getState();
      if (!state.project || state.documentLocked || state.addingAsset) return;
      const id = data.getData(catalogDragType);
      const entry = state.publicEntries.find((item) => item.specId === id);
      if (!entry) return;
      const rect = canvas.getBoundingClientRect();
      const cursor = new Vector2(
        ((event.clientX - rect.left) / rect.width) * 2 - 1,
        1 - ((event.clientY - rect.top) / rect.height) * 2,
      );
      raycaster.setFromCamera(cursor, camera);
      const point = raycaster.ray.intersectPlane(floor, new Vector3());
      if (point)
        void addPublicAsset(entry, [point.x, 0, point.z]).catch(reportError);
    }

    canvas.addEventListener("dragover", dragOver);
    canvas.addEventListener("drop", drop);
    return () => {
      canvas.removeEventListener("dragover", dragOver);
      canvas.removeEventListener("drop", drop);
    };
  }, [gl, camera]);
  return null;
}
