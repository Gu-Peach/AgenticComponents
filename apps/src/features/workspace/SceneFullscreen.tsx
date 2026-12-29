import { useJournal } from "@/services/runtimeJournal";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type RefObject,
  useSyncExternalStore,
} from "react";
import { Minimize } from "lucide-react";
import { useDisplay } from "@/stores/display";
import { useInteraction } from "@/stores/interaction";
import { useWorkspace } from "@/stores/workspace";
import { useActiveScene } from "@/hooks/useActiveScene";
import { sceneRuntimeController } from "@/services/SceneRuntimeController";
import { runtimeController } from "@/services/RuntimeController";
import { RuntimeTransport } from "@/features/runtime/RuntimeTransport";
import { ScenePlaybackControls } from "@/features/runtime/ScenePlaybackControls";

export function useSceneFullscreen(ref: RefObject<HTMLElement | null>) {
  const full = useDisplay((s) => s.full);
  const prior = useRef<HTMLElement | null>(null);
  const [fallback, setFallback] = useState(false);
  const leave = useCallback(() => {
    if (!useDisplay.getState().full) return;
    useDisplay.setState({ full: false });
    setFallback(false);
    if (
      document.fullscreenElement === ref.current &&
      document.fullscreenElement
    )
      void document.exitFullscreen().catch(() => {});
    requestAnimationFrame(() => prior.current?.focus());
  }, [ref]);
  const enter = async () => {
    if (useInteraction.getState().drag) {
      useWorkspace.getState().log("请先结束变换，再进入全局模式", "error");
      return;
    }
    prior.current = document.activeElement as HTMLElement | null;
    const viewport = ref.current;
    if (!viewport) return;
    useDisplay.setState({ full: true });
    try {
      await viewport.requestFullscreen();
    } catch {
      if (useDisplay.getState().full) setFallback(true);
    }
    viewport.focus({ preventScroll: true });
  };
  useEffect(() => {
    const sync = () => {
      if (document.fullscreenElement !== ref.current) leave();
    };
    const key = (e: KeyboardEvent) => {
      if (
        e.key === "Escape" &&
        useDisplay.getState().full &&
        !e.defaultPrevented &&
        !useInteraction.getState().drag
      ) {
        e.preventDefault();
        leave();
      }
    };
    document.addEventListener("fullscreenchange", sync);
    window.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("fullscreenchange", sync);
      window.removeEventListener("keydown", key);
    };
  }, [leave, ref]);
  return { enter, leave, full, fallback };
}
export function FullscreenTools({
  leave,
  fallback,
}: {
  leave: () => void;
  fallback: boolean;
}) {
  const [show, setShow] = useState(true);
  const scene = useActiveScene();
  const active = useSyncExternalStore(
    sceneRuntimeController.subscribe,
    () => scene && sceneRuntimeController.snapshot(scene.id),
    () => undefined,
  );
  const runtime = useSyncExternalStore(
    runtimeController.subscribe,
    runtimeController.snapshot,
    runtimeController.snapshot,
  );
  const notice = useWorkspace((s) => s.notice);
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    const wake = () => {
      setShow(true);
      clearTimeout(timer);
      timer = setTimeout(() => setShow(false), 2100);
    };
    wake();
    window.addEventListener("pointermove", wake);
    window.addEventListener("pointerdown", wake);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("pointermove", wake);
      window.removeEventListener("pointerdown", wake);
    };
  }, []);
  const { current } = useJournal();
  const incident =
    current?.runId === active?.runId ||
    current?.runId === runtimeController.workcellProgram()?.runId
      ? current?.fault
      : undefined;
  const fault = incident
    ? [incident.actor, incident.material, incident.node, incident.message]
        .filter(Boolean)
        .join(" · ")
    : active?.error || notice;
  return (
    <>
      <div
        className="scene-floatbar"
        data-awake={show}
        role="group"
        aria-label="全局模式控制"
      >
        <button
          className="icon-button"
          title="退出全局模式 (Esc)"
          aria-label="退出全局模式"
          onClick={leave}
        >
          <Minimize size={16} />
        </button>
        {scene ? (
          <ScenePlaybackControls scene={scene} />
        ) : runtime.status !== "idle" ? (
          <RuntimeTransport />
        ) : (
          <span>{fallback ? "窗口内全局模式" : "全局模式"} · Esc 退出</span>
        )}
      </div>
      {fault && (
        <div className="toast" role="alert">
          <p>{fault}</p>
          <button
            onClick={() => {
              leave();
              useDisplay.setState({ right: "agent" });
            }}
          >
            查看详情
          </button>
        </div>
      )}
    </>
  );
}
