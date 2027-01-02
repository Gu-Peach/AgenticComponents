"use client";
import {
  FaultToast,
  JournalStatus,
  JournalErrorCount,
} from "@/features/agent/RunFeedback";
import { runtimeController } from "@/services/RuntimeController";
import { sceneRuntimeController } from "@/services/SceneRuntimeController";
import { TransformToolbar } from "./TransformToolbar";
import dynamic from "next/dynamic";
import {
  useRef,
  useEffect,
  useState,
  useSyncExternalStore,
  type CSSProperties,
} from "react";
import {
  FileCode2,
  Terminal,
  ChevronDown,
  ChevronUp,
  PanelBottom,
  PanelLeftClose,
  PanelRightClose,
  PanelLeftOpen,
  PanelRightOpen,
  MousePointer2,
  Crosshair,
  RotateCcw,
  Grid2X2,
  X,
  CircleAlert,
} from "lucide-react";
import { ProjectMark } from "@/components/ui/ProjectMark";
import { TopBar } from "./TopBar";
import { SceneTree } from "@/features/bom/SceneTree";
import { Inspector } from "@/features/inspector/Inspector";
import { PlcPanel } from "@/features/plc/PlcPanel";
import { TerminalPanel } from "@/features/terminal/TerminalPanel";
import { useWorkspace } from "@/stores/workspace";
import { sceneBundleAssets } from "@/contracts/scene-package";
import { projectDisplayName } from "@/domain/catalog";
import { useActiveScene } from "@/hooks/useActiveScene";
import { usePreview } from "@/hooks/usePreview";
import { preview } from "@/runtime/services";
import { startPreviewClock } from "@/runtime/PreviewClock";
import { projectRepository } from "@/services/BrowserProjectRepository";
import {
  saveProject,
  reportError,
  refreshPublicCatalog,
} from "@/commands/workspaceCommands";
import styles from "./Workspace.module.css";
import { metadataOf } from "@/contracts/scene-document";
import { FullscreenTools, useSceneFullscreen } from "./SceneFullscreen";
import { useDisplay } from "@/stores/display";
import { ConversationPanel } from "@/features/agent/ConversationPanel";
import { TaskProgress } from "@/features/runtime/TaskProgress";
import { ProgramPane, ProgramTabs } from "@/features/program/ProgramPane";
import { useActiveResult } from "@/stores/jobs";
import { ProcessLegend } from "@/renderer/ProcessOverlay";
import { ScriptViewer } from "./ScriptViewer";
import { SwitchDialog } from "./SwitchDialog";
const SceneCanvas = dynamic(() => import("@/renderer/SceneCanvas"), {
  ssr: false,
  loading: () => (
    <div className="viewport-loading">
      <ProjectMark size={36} />
      <span>正在初始化三维工作区…</span>
    </div>
  ),
});
function SceneRuntimeLabel() {
  const scenes = useWorkspace((s) => s.project?.scenePackages);
  const runtime = useSyncExternalStore(
    sceneRuntimeController.subscribe,
    () =>
      scenes?.map((s) => sceneRuntimeController.snapshot(s.id)).find(Boolean),
    () => undefined,
  );
  if (!runtime) return null;
  return (
    <span className="scene-runtime-status">
      场景仿真 {runtime.status} · tick {runtime.tick} · 其他资产未参与
    </span>
  );
}
function Splitter({
  label,
  axis,
  reverse,
  value,
  min,
  max,
  onChange,
}: {
  label: string;
  axis: "x" | "y";
  reverse?: boolean;
  value: number;
  min: number;
  max: number;
  onChange: (v: number) => void;
}) {
  return (
    <div
      className={`splitter ${axis}`}
      role="separator"
      tabIndex={0}
      aria-label={label}
      aria-valuenow={value}
      aria-valuemin={min}
      aria-valuemax={max}
      aria-orientation={axis === "x" ? "vertical" : "horizontal"}
      onPointerDown={(e) => {
        e.preventDefault();
        const start = axis === "x" ? e.clientX : e.clientY;
        const element = e.currentTarget;
        element.setPointerCapture(e.pointerId);
        const move = (event: PointerEvent) =>
          onChange(
            Math.max(
              min,
              Math.min(
                max,
                value +
                  ((axis === "x" ? event.clientX : event.clientY) - start) *
                    (reverse ? -1 : 1),
              ),
            ),
          );
        const done = () => {
          element.removeEventListener("pointermove", move);
          element.removeEventListener("pointerup", done);
          element.removeEventListener("lostpointercapture", done);
        };
        element.addEventListener("pointermove", move);
        element.addEventListener("pointerup", done);
        element.addEventListener("lostpointercapture", done);
      }}
      onKeyDown={(e) => {
        if (
          ["ArrowLeft", "ArrowDown", "ArrowRight", "ArrowUp"].includes(e.key)
        ) {
          e.preventDefault();
          onChange(
            Math.max(
              min,
              Math.min(
                max,
                value + (["ArrowRight", "ArrowUp"].includes(e.key) ? 10 : -10),
              ),
            ),
          );
        }
      }}
    />
  );
}
export default function WorkspaceClient() {
  const {
    project,
    selectedId,
    selectedSceneDeviceId,
    dock,
    dockOpen,
    dirty,
    notice,
    logs,
  } = useWorkspace();
  const activeScene = useActiveScene();
  const rightPane = useDisplay((s) => s.right);
  const view = useDisplay((s) => s.view);
  const cameraPreset = useDisplay((s) => s.camera);
  const hasPlan = !!useActiveResult()?.points;
  const viewportTitle =
    projectDisplayName(project?.name) || activeScene?.bundle.name;
  const state = usePreview();
  const runtime = useSyncExternalStore(
    runtimeController.subscribe,
    runtimeController.snapshot,
    runtimeController.snapshot,
  );
  const viewport = useRef<HTMLElement>(null);
  const { enter, leave, full, fallback } = useSceneFullscreen(viewport);
  const [ready, setReady] = useState(false);
  const [left, setLeft] = useState(242);
  const [right, setRight] = useState(320);
  const [bottom, setBottom] = useState<number>();
  const [compact, setCompact] = useState(false);
  useEffect(() => {
    const measure = () => setCompact(window.innerHeight < 800);
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, []);
  const height = bottom ?? (compact ? 154 : 200);
  const [showLeft, setShowLeft] = useState(true);
  const [showRight, setShowRight] = useState(true);
  const [maximized, setMaximized] = useState(false);
  useEffect(
    () =>
      useDisplay.subscribe((s, prev) => {
        if (s.right === "agent" && s.right !== prev.right) setShowRight(true);
      }),
    [],
  );
  useEffect(() => {
    let alive = true;
    void refreshPublicCatalog();
    projectRepository
      .loadScene()
      .then((p) => {
        if (alive) {
          useWorkspace
            .getState()
            .initialize(p?.project, p ? metadataOf(p) : undefined);
          useWorkspace
            .getState()
            .log(
              p
                ? "已恢复浏览器保存的项目"
                : "空白项目已就绪，可从资产库添加设备或导入场景。",
            );
          setReady(true);
        }
      })
      .catch((e) => {
        if (alive) {
          useWorkspace.getState().initialize();
          reportError(new Error(`无法读取本地存储：${e.message}`));
          setReady(true);
        }
      });
    const stopClock = startPreviewClock(preview);
    return () => {
      alive = false;
      stopClock();
      runtimeController.reset();
      void preview.reset();
    };
  }, []);
  useEffect(() => {
    const keyboard = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        saveProject().catch(reportError);
      }
    };
    const leave = (e: BeforeUnloadEvent) => {
      if (useWorkspace.getState().dirty) {
        e.preventDefault();
        e.returnValue = "";
      }
    };
    window.addEventListener("keydown", keyboard);
    window.addEventListener("beforeunload", leave);
    return () => {
      window.removeEventListener("keydown", keyboard);
      window.removeEventListener("beforeunload", leave);
    };
  }, []);
  const selected = project?.instances.find((i) => i.instanceId === selectedId);
  const tabs = [
    { id: "plc", label: "PLC", icon: FileCode2 },
    { id: "terminal", label: "终端", icon: Terminal },
  ] as const;
  if (!ready)
    return (
      <div className="boot-screen">
        <div className="brand-mark">
          <ProjectMark size={48} />
        </div>
        <h1>Agentic Components</h1>
        <p>正在打开设备工作台…</p>
      </div>
    );
  return (
    <div
      className={styles.workspace}
      data-scene-only={full}
      style={
        {
          "--left-width": `${left}px`,
          "--right-width": `${right}px`,
          "--transport-shift": `${((showLeft ? left + 4 : 0) - (showRight ? right + 4 : 0)) / 2}px`,
        } as CSSProperties
      }
    >
      <SwitchDialog />
      <FaultToast />
      <TopBar
        onFull={enter}
        openOrder={() => {
          setShowRight(true);
          useDisplay.setState({ right: "agent" });
        }}
      />
      <div className={styles.main}>
        {showLeft && (
          <>
            <div className={styles.left}>
              <SceneTree />
            </div>
            <Splitter
              label="调整左侧栏宽度"
              axis="x"
              value={left}
              min={200}
              max={380}
              onChange={setLeft}
            />
          </>
        )}
        <main
          ref={viewport}
          tabIndex={-1}
          className={styles.viewport}
          aria-label="三维工作区"
        >
          <SceneCanvas />
          <ProgramPane />
          <ScriptViewer />
          <ProcessLegend />
          <TaskProgress />
          {full && <FullscreenTools leave={leave} fallback={fallback} />}
          <div className="viewport-top" data-view={view}>
            <ProgramTabs />
            <div className="viewport-toolstrip">
              <button
                className="icon-button"
                aria-label="切换资产与场景侧栏"
                title="显示或折叠左侧栏"
                onClick={() => setShowLeft(!showLeft)}
              >
                {showLeft ? (
                  <PanelLeftClose size={16} />
                ) : (
                  <PanelLeftOpen size={16} />
                )}
              </button>
              <TransformToolbar />
              <span className="divider" />
              <span className="tool-active" title="选择模式">
                <MousePointer2 size={16} />
              </span>
              <button
                className="icon-button"
                title="定位选中设备"
                aria-label="定位视口"
                onClick={() =>
                  useWorkspace.setState((s) => ({
                    focusToken: s.focusToken + 1,
                  }))
                }
              >
                <Crosshair size={16} />
              </button>
              <button
                className="icon-button"
                title="复位视角"
                aria-label="复位视角"
                onClick={() => {
                  useDisplay.setState({ camera: "oblique" });
                  useWorkspace.getState().select(null);
                  useWorkspace.setState((s) => ({
                    focusToken: s.focusToken + 1,
                  }));
                }}
              >
                <RotateCcw size={15} />
              </button>
              <span className="divider" />
              <select
                aria-label="标准视角"
                value={cameraPreset}
                onChange={(e) => {
                  useDisplay.setState({
                    camera: e.target.value as typeof cameraPreset,
                    fitAllToken: useWorkspace.getState().focusToken + 1,
                  });
                  useWorkspace.setState((s) => ({
                    focusToken: s.focusToken + 1,
                  }));
                }}
              >
                <option value="oblique">斜视</option>
                <option value="top">俯视</option>
                <option value="side">侧视</option>
              </select>
              <Grid2X2 size={15} />
              <span className="viewport-scale">0.5 m</span>
            </div>
            <button
              className="icon-button panel-toggle"
              aria-label="切换设备明细"
              title="显示/折叠设备明细"
              onClick={() => setShowRight(!showRight)}
            >
              {showRight ? (
                <PanelRightClose size={16} />
              ) : (
                <PanelRightOpen size={16} />
              )}
            </button>
          </div>
          {viewportTitle && !hasPlan && (
            <div className="viewport-title">
              <span>{viewportTitle}</span>
              <small>
                建模工作区 <i /> Y ↑ · m
              </small>
            </div>
          )}
          <div className="viewport-footer">
            <span>
              <span className="led green" />
              透视视图
            </span>
            <span>选中后拖动坐标轴 · Esc 取消 · 空白拖动旋转视角</span>
            <SceneRuntimeLabel />
          </div>
        </main>
        {showRight && (
          <>
            <Splitter
              label="调整明细宽度"
              axis="x"
              reverse
              value={right}
              min={280}
              max={440}
              onChange={setRight}
            />
            <div className={styles.right}>
              <div
                role="tablist"
                aria-label="任务与设备"
                className="panel-switch"
              >
                <button
                  role="tab"
                  aria-selected={rightPane === "device"}
                  onClick={() => useDisplay.setState({ right: "device" })}
                >
                  设备明细
                </button>
                <button
                  role="tab"
                  aria-selected={rightPane === "agent"}
                  onClick={() => useDisplay.setState({ right: "agent" })}
                >
                  订单与 Agent
                </button>
              </div>
              <div hidden={rightPane !== "device"} className="pane-fill">
                <Inspector key={selectedId} />
              </div>
              <div hidden={rightPane !== "agent"} className="pane-fill">
                <ConversationPanel />
              </div>
            </div>
          </>
        )}
      </div>
      {dockOpen && (
        <Splitter
          label="调整底部面板高度"
          axis="y"
          reverse
          value={height}
          min={140}
          max={450}
          onChange={(v) => {
            setBottom(v);
            setMaximized(false);
          }}
        />
      )}
      <section className="bottom-dock">
        <div className="dock-tabs" role="tablist" aria-label="底部工作面板">
          {tabs.map((t) => (
            <button
              role="tab"
              aria-selected={dock === t.id && dockOpen}
              aria-controls={`panel-${t.id}`}
              id={`tab-${t.id}`}
              key={t.id}
              className={dock === t.id && dockOpen ? "active" : ""}
              onClick={() =>
                useWorkspace.setState({
                  dock: t.id,
                  dockOpen: dock === t.id ? !dockOpen : true,
                })
              }
            >
              <t.icon size={14} />
              {t.label}
              {t.id === "terminal" && <small>{logs.length}</small>}
            </button>
          ))}
          <div className="dock-buttons">
            <button
              className="icon-button"
              aria-label="最大化底部面板"
              onClick={() => {
                setMaximized(!maximized);
                useWorkspace.setState({ dockOpen: true });
              }}
            >
              <PanelBottom size={14} />
            </button>
            <button
              className="icon-button"
              aria-label={dockOpen ? "折叠底部面板" : "展开底部面板"}
              onClick={() => useWorkspace.setState({ dockOpen: !dockOpen })}
            >
              {dockOpen ? <ChevronDown size={15} /> : <ChevronUp size={15} />}
            </button>
          </div>
        </div>
        <div
          className="dock-content"
          style={{ height: dockOpen ? (maximized ? "55vh" : height) : 0 }}
        >
          {tabs.map((t) => (
            <div
              role="tabpanel"
              aria-labelledby={`tab-${t.id}`}
              id={`panel-${t.id}`}
              key={t.id}
              hidden={dock !== t.id}
              className="dock-panel"
            >
              {t.id === "plc" ? <PlcPanel /> : <TerminalPanel />}
            </div>
          ))}
        </div>
      </section>
      <footer className="statusbar">
        <span>
          <span className={`led ${dirty ? "amber" : "green"}`} />
          {dirty ? "有未保存修改" : "本地项目"}
        </span>
        <span>{selectedSceneDeviceId ?? selected?.name ?? "未选择设备"}</span>
        <span className="status-spacer" />
        <JournalStatus />
        <span>
          {activeScene
            ? ""
            : runtime.status !== "idle"
              ? `仿真 ${runtime.status}`
              : `预览 ${state.status}`}
        </span>
        <span>
          {(project?.instances.length ?? 0) +
            (project?.scenePackages ?? []).reduce(
              (n, s) => n + sceneBundleAssets(s.bundle).length,
              0,
            )}{" "}
          个实例
        </span>
        <button
          onClick={() =>
            useWorkspace.setState({ dock: "terminal", dockOpen: true })
          }
        >
          <CircleAlert size={12} />
          <JournalErrorCount />
        </button>
      </footer>
      {notice && (
        <div className="toast" role="alert">
          <CircleAlert size={17} />
          <p>{notice}</p>
          <button
            className="icon-button"
            aria-label="关闭提示"
            onClick={() => useWorkspace.setState({ notice: "" })}
          >
            <X size={15} />
          </button>
        </div>
      )}
    </div>
  );
}
