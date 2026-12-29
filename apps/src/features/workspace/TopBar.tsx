"use client";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import {
  ChevronDown,
  Maximize,
  Moon,
  Sun,
  Workflow,
  Play,
  Pause,
  Square,
  Save,
  FolderOpen,
  FilePlus2,
  Brush,
  Upload,
  Download,
  Cuboid,
  CircleHelp,
} from "lucide-react";
import { runtimeController } from "@/services/RuntimeController";
import { RuntimeTransport } from "@/features/runtime/RuntimeTransport";
import { ScenePlaybackControls } from "@/features/runtime/ScenePlaybackControls";
import { useActiveScene } from "@/hooks/useActiveScene";
import { isActive as isPreviewActive } from "@/contracts/preview";
import { ProjectMark } from "@/components/ui/ProjectMark";
import { useWorkspace } from "@/stores/workspace";
import { projectDisplayName, untitledProjectName } from "@/domain/catalog";
import { usePreview } from "@/hooks/usePreview";
import { preview } from "@/runtime/services";
import {
  commandRegistry,
  importDefinition,
  associateGlb,
  reportError,
} from "@/commands/workspaceCommands";
import {
  exportScene,
  importSceneFiles,
  saveActive,
} from "@/services/SceneLibraryRepository";
import { switchTheme, useTheme } from "@/styles/appearance";
export function TopBar({
  onFull,
  openOrder,
}: {
  onFull: () => void;
  openOrder: () => void;
}) {
  const theme = useTheme();
  const p = useWorkspace((s) => s.project);
  const dirty = useWorkspace((s) => s.dirty);
  const saving = useWorkspace((s) => s.saving);
  const locked = useWorkspace((s) => s.documentLocked);
  const state = usePreview();
  const scene = useActiveScene();
  const runtime = useSyncExternalStore(
    runtimeController.subscribe,
    runtimeController.snapshot,
    runtimeController.snapshot,
  );
  const menu = useRef<HTMLDetailsElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const [importKind, setImportKind] = useState<
    "project" | "definition" | "glb"
  >("project");
  useEffect(() => {
    const close = (e: PointerEvent) => {
      if (!menu.current?.contains(e.target as Node))
        menu.current?.removeAttribute("open");
    };
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, []);
  const choose = (kind: typeof importKind) => {
    setImportKind(kind);
    if (picker.current) {
      picker.current.multiple = kind === "project";
      picker.current.accept =
        kind === "glb" ? ".glb" : kind === "project" ? ".json,.glb" : ".json";
      picker.current.click();
    }
    menu.current?.removeAttribute("open");
  };
  const action = (fn: () => unknown) => {
    menu.current?.removeAttribute("open");
    Promise.resolve().then(fn).catch(reportError);
  };
  const owner = p?.instances.find(
    (i) => i.instanceId === state.request?.instanceId,
  )?.name;
  return (
    <header className="topbar">
      <div className="brand-mark" title="Agentic Components">
        <ProjectMark />
      </div>
      <div className="brand-name">
        AGENTIC<span>COMPONENTS</span>
      </div>
      <span className="top-divider" />
      <div className="project-name">
        <input
          aria-label="项目名称"
          placeholder="项目名称"
          value={projectDisplayName(p?.name)}
          onChange={(e) =>
            useWorkspace.getState().updateProject((p) => ({
              ...p,
              name: e.target.value || untitledProjectName,
            }))
          }
        />
        {dirty && <span className="dirty-dot" title="尚未保存" />}
      </div>
      <details
        className="file-menu"
        ref={menu}
        onKeyDown={(e) => {
          if (e.key === "Escape") menu.current?.removeAttribute("open");
        }}
      >
        <summary>
          文件 <ChevronDown size={12} />
        </summary>
        <div className="menu-popover">
          <button onClick={() => action(commandRegistry.new.run)}>
            <FilePlus2 size={15} />
            新建项目
          </button>
          <button
            disabled={locked}
            onClick={() => action(commandRegistry.clear_scene.run)}
          >
            <Brush size={15} />
            清理场景
          </button>
          <button onClick={() => action(commandRegistry.save.run)}>
            <Save size={15} />
            保存到浏览器 <kbd>Ctrl S</kbd>
          </button>
          <button
            disabled={locked}
            onClick={() => action(() => saveActive("local"))}
          >
            <Save size={15} />
            另存场景
          </button>
          <button
            disabled={locked}
            onClick={() => action(() => saveActive("generated"))}
          >
            <Cuboid size={15} />
            生成场景副本
          </button>
          <button onClick={() => action(exportScene)}>
            <Download size={15} />
            导出场景 JSON
          </button>
          <button
            disabled={locked}
            title="可选场景 JSON、项目 v1 和配套 GLB"
            onClick={() => choose("project")}
          >
            <FolderOpen size={15} />
            导入项目 JSON / 场景 JSON
          </button>
          <button onClick={() => action(commandRegistry.export.run)}>
            <Download size={15} />
            导出项目数据
          </button>
          <hr />
          <button onClick={() => choose("definition")}>
            <Upload size={15} />
            导入设备 DeviceSpec
          </button>
          <button onClick={() => choose("glb")}>
            <Cuboid size={15} />
            为选中设备关联 GLB
          </button>
          <p>JSON 导出不含模型；浏览器保存包含已导入模型。</p>
        </div>
      </details>
      <input
        type="file"
        hidden
        ref={picker}
        onChange={async (e) => {
          const files = Array.from(e.target.files ?? []);
          const file = files[0];
          e.target.value = "";
          if (!file) return;
          try {
            if (importKind === "project") await importSceneFiles(files);
            else if (importKind === "definition")
              await importDefinition(JSON.parse(await file.text()));
            else await associateGlb(file);
          } catch (e) {
            reportError(e);
          }
        }}
      />
      {scene &&
      !isPreviewActive(state.status) &&
      !runtimeController.isBusy() ? (
        <ScenePlaybackControls key={scene.id} scene={scene} />
      ) : runtime.status !== "idle" && !isPreviewActive(state.status) ? (
        <RuntimeTransport />
      ) : (
        <div className="transport-controls">
          <span className="preview-indicator" title={owner ?? "在右侧选择行为"}>
            {state.request?.mode === "mock" ? "MOCK" : "预览"}
            <span
              className={state.status === "running" ? "led green" : "led"}
            />
          </span>
          <button
            className="icon-button play"
            aria-label="继续预览"
            title="继续已暂停的预览；新预览请从右侧启动"
            disabled={state.status !== "paused"}
            onClick={() => preview.resume()}
          >
            <Play size={15} fill="currentColor" />
          </button>
          <button
            className="icon-button"
            aria-label="暂停预览"
            title="暂停预览"
            disabled={state.status !== "running" || !state.supportsPause}
            onClick={() => preview.pause()}
          >
            <Pause size={15} />
          </button>
          <button
            className="icon-button stop"
            aria-label="停止预览"
            title="停止预览"
            disabled={
              !["running", "paused", "preparing"].includes(state.status)
            }
            onClick={() => preview.stop().catch(reportError)}
          >
            <Square size={13} fill="currentColor" />
          </button>
          <span className="clock-display">{state.time.toFixed(2)} s</span>
        </div>
      )}
      <div className="top-actions">
        <button className="primary" onClick={openOrder}>
          <Workflow size={14} />
          订单
        </button>
        <span className="save-hint">
          {saving ? "保存中…" : dirty ? "未保存" : "本地工作区"}
        </span>
        <button
          className="icon-button"
          title="使用帮助"
          aria-label="使用帮助"
          onClick={() => {
            useWorkspace.setState({ dock: "terminal", dockOpen: true });
            useWorkspace
              .getState()
              .log(
                "从左上拖入资产，或在左下加载 W01–W05 体验订单规划。点击「订单」查看工艺点、生成并运行。已有工艺可直接播放。在场景 BOM 打开脚本，按 Esc 退出全局模式。",
              );
          }}
        >
          <CircleHelp size={17} />
        </button>
        <button
          className="icon-button"
          aria-label={theme === "dark" ? "切换到浅色" : "切换到深色"}
          title={theme === "dark" ? "切换到浅色" : "切换到深色"}
          onClick={switchTheme}
        >
          {theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}
        </button>
        <button
          className="icon-button"
          aria-label="进入全局模式"
          title="全局模式 · 仅显示三维现场"
          onClick={onFull}
        >
          <Maximize size={17} />
        </button>
      </div>
    </header>
  );
}
