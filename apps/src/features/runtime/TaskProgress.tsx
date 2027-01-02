import { CheckCircle2, AlertTriangle } from "lucide-react";
import { useJournal } from "@/services/runtimeJournal";
import { useWorkspace } from "@/stores/workspace";
import { useDisplay } from "@/stores/display";
import { useActiveResult } from "@/stores/jobs";
import { runtimeController } from "@/services/RuntimeController";
import { sceneRuntimeController } from "@/services/SceneRuntimeController";
import styles from "./TaskProgress.module.css";

export function TaskProgress() {
  const { current: r } = useJournal();
  const scene = useWorkspace((s) => s.activeSceneId);
  const sceneId = useWorkspace((s) => s.sceneMeta?.sceneId);
  const rev = useWorkspace((s) => s.project?.revision);
  const job = useActiveResult();
  const version = useDisplay((s) => s.version);
  if (!r || r.sceneId !== sceneId || r.revision !== rev || r.status === "ready")
    return null;
  const live = scene
    ? sceneRuntimeController.snapshot(scene)?.runId
    : runtimeController.workcellProgram()?.runId;
  if (!live || r.runId !== live) return null;
  if (
    version === "generated" &&
    job?.program &&
    job.program.hash !== r.programHash
  )
    return null;
  const verified = r.status === "succeeded" && r.verified;
  const problem =
    r.fault || ["failed", "attention_required"].includes(r.status);
  const end = verified
    ? "任务通过 · 交付已核对"
    : problem
      ? "验收未通过"
      : r.status === "cancelled"
        ? "已停止"
        : r.total > 0 && r.delivered === r.total
          ? "待核验"
          : r.status === "paused"
            ? "已暂停"
            : "";
  return (
    <div
      className={styles.progress}
      role="status"
      aria-label="任务交付进度"
      data-run={r.runId}
      data-state={r.status}
      title={r.fault?.message}
    >
      {r.total > 0 ? (
        <>
          <progress aria-label="任务进度" max={r.total} value={r.delivered} />
          <span>
            已交付 {r.delivered}/{r.total} {r.unit}
          </span>
        </>
      ) : (
        <span>等待任务目标</span>
      )}
      {end && (
        <strong>
          {verified ? (
            <CheckCircle2 size={13} />
          ) : problem ? (
            <AlertTriangle size={13} />
          ) : null}
          {end}
        </strong>
      )}
    </div>
  );
}
