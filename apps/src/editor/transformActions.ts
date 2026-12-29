import {
  describeDetach,
  reconcileConnections,
} from "@/domain/spatial/connections";
import type { ProjectDocument, Transform } from "@/contracts/device";
import { useWorkspace } from "@/stores/workspace";
import type { SnapCandidate } from "@/domain/spatial/snap";
export function commitTransform(
  project: ProjectDocument,
  id: string,
  transform: Transform,
  candidate: SnapCandidate | null,
) {
  const state = useWorkspace.getState();
  if (state.project !== project || state.documentLocked) return false;
  if (
    ![...transform.position, ...transform.rotation, ...transform.scale].every(
      Number.isFinite,
    ) ||
    !transform.scale.every((n) => n > 0)
  )
    return false;
  const instance = project.instances.find((i) => i.instanceId === id);
  if (!instance) return false;
  if (
    !candidate &&
    JSON.stringify(instance.transform) === JSON.stringify(transform)
  )
    return true;
  try {
    const change = reconcileConnections(
      project,
      { ...instance, transform },
      candidate,
    );
    if (change.detached.length)
      state.log("解除连接 · " + describeDetach(change.detached), "warning");
    state.updateProject(() => change.project);
  } catch (error) {
    state.log(error instanceof Error ? error.message : String(error), "error");
    return false;
  }
  state.log(
    candidate
      ? `接口吸附：${candidate.sourceInterface} → ${candidate.targetInterface}`
      : "设备位姿已更新",
  );
  return true;
}
