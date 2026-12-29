import styles from "./Runtime.module.css";
import {
  mountedPairs,
  extractMountedDevices,
} from "@/services/extractMountedDevices";
import { useWorkspace } from "@/stores/workspace";
import { useState, useSyncExternalStore } from "react";
import type { ScenePackageInstance } from "@/contracts/scene-package";
import { sceneRuntimeController as controller } from "@/services/SceneRuntimeController";

export function SceneRunPanel({ scene }: { scene: ScenePackageInstance }) {
  const runtime = useSyncExternalStore(
    controller.subscribe,
    () => controller.snapshot(scene.id),
    () => undefined,
  );
  const preparation = useSyncExternalStore(
    controller.subscribe,
    () => controller.readiness(scene.id),
    () => undefined,
  );
  const [error, setError] = useState("");
  const act = (fn: () => unknown) => {
    setError("");
    Promise.resolve()
      .then(fn)
      .catch((e) => setError(String(e.message ?? e)));
  };
  const status = runtime?.status;
  const locked = useWorkspace((s) => s.documentLocked);
  const [extracting, setExtracting] = useState(false);
  return (
    <section aria-label="场景运行" className={styles.panel}>
      <strong>场景运行 · {status ?? preparation?.status ?? "未准备"}</strong>
      <p>候选仿真使用真实物理与契约反馈；通过准入不代表整场工艺已验收。</p>
      <div className={styles.controls}>
        {mountedPairs(scene.bundle).map(({ rail, child }) => (
          <button
            key={rail.instanceId}
            disabled={locked || extracting}
            onClick={() =>
              act(async () => {
                setExtracting(true);
                try {
                  await extractMountedDevices(scene, rail.instanceId);
                } finally {
                  setExtracting(false);
                }
              })
            }
          >
            提取独立设备 · {rail.instanceId} / {child.instanceId}
          </button>
        ))}
        {!runtime && preparation?.status !== "preparing" && (
          <button
            onClick={() =>
              act(() =>
                controller.prepare(
                  useWorkspace
                    .getState()
                    .project?.scenePackages?.find((p) => p.id === scene.id) ??
                    scene,
                  "validation",
                ),
              )
            }
          >
            准备候选仿真
          </button>
        )}
        {preparation?.status === "preparing" && (
          <button onClick={() => controller.cancelPrepare(scene.id)}>
            取消准备
          </button>
        )}
        {status === "ready" && (
          <button onClick={() => act(() => controller.start(scene.id))}>
            运行
          </button>
        )}
        {status === "running" && (
          <button onClick={() => act(() => controller.pause(scene.id))}>
            暂停
          </button>
        )}
        {status === "paused" && (
          <button onClick={() => act(() => controller.resume(scene.id))}>
            继续
          </button>
        )}
        {["ready", "running", "paused"].includes(status ?? "") && (
          <button onClick={() => act(() => controller.stop(scene.id))}>
            停止
          </button>
        )}
        {runtime &&
          !["running", "paused", "stopping", "attention_required"].includes(
            status ?? "",
          ) && (
            <button onClick={() => act(() => controller.detach(scene.id))}>
              重置
            </button>
          )}
        {status === "attention_required" &&
          (controller.configuration(scene.id)?.warehouse ||
            controller.configuration(scene.id)?.loading ||
            controller.configuration(scene.id)?.machining ||
            controller.configuration(scene.id)?.handoff ||
            controller.configuration(scene.id)?.indexedPipeline ||
            controller.configuration(scene.id)?.rowLoading ||
            controller.configuration(scene.id)?.machineTending ||
            controller.configuration(scene.id)?.conveyorAssembly ||
            controller.configuration(scene.id)?.sheetCutting ||
            controller.configuration(scene.id)?.parallelLoading ||
            controller.configuration(scene.id)?.layerPackaging ||
            controller.configuration(scene.id)?.indexedProcessing) && (
            <button onClick={() => act(() => controller.discard(scene.id))}>
              放弃本次仿真并恢复初态
            </button>
          )}
      </div>
      {(error || preparation?.error || runtime?.error) && (
        <p role="alert">{error || preparation?.error || runtime?.error}</p>
      )}
      {preparation?.warnings.length ? (
        <details>
          <summary>仿真范围与标定说明</summary>
          <ul>
            {preparation.warnings.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        </details>
      ) : null}
      {runtime && (
        <p>
          run {runtime.runId} · tick {runtime.tick} ·{" "}
          {runtime.process.activations
            .filter((a) => a.blockedBy.length)
            .at(-1)
            ?.blockedBy.join("；")}
        </p>
      )}
    </section>
  );
}
