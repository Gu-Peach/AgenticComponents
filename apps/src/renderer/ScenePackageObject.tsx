import { useEffect, useRef, useMemo } from "react";
import { Group } from "three";
import type { ScenePackageInstance } from "@/contracts/scene-package";
import { sceneMeshOwners } from "@/contracts/scene-package";
import { ImportedModel } from "./ImportedModel";
import { raycastScenePackage } from "./sceneDeviceMaterials";
import { sceneObjects } from "./SceneObjectRegistry";
import { useWorkspace } from "@/stores/workspace";

export function ScenePackageObject({ scene }: { scene: ScenePackageInstance }) {
  const root = useRef<Group>(null!);
  const owners = useMemo(() => sceneMeshOwners(scene.bundle), [scene.bundle]);
  const selected = useWorkspace((s) => s.selectedId === scene.id);
  useEffect(() => sceneObjects.register(scene.id, root.current), [scene.id]);
  return (
    <group
      ref={root}
      raycast={raycastScenePackage}
      onClick={(e) => {
        e.stopPropagation();
        let node: import("three").Object3D | null = e.object;
        let id: string | undefined;
        while (node && !id) {
          id = owners.get(node.userData.sceneNodeIndex);
          node = node.parent;
        }
        useWorkspace.getState().select(scene.id, id);
      }}
    >
      <ImportedModel
        scenePackage={scene}
        assetId={scene.assetId}
        instanceId={scene.id}
        selected={selected}
      />
    </group>
  );
}
