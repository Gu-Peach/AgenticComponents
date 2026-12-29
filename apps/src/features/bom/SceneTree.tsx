import { useMemo, useState } from "react";
import { Search, Crosshair, Trash2, Brush, Boxes, Network } from "lucide-react";
import { useWorkspace } from "@/stores/workspace";
import { clearScene } from "@/commands/sceneCommands";
import { removeSelected, reportError } from "@/commands/workspaceCommands";
import { AssetPanel } from "@/features/catalog/AssetPanel";
import { SceneLibrary } from "./SceneLibrary";
import { useDisplay } from "@/stores/display";
import { ActiveSceneBom } from "./ActiveSceneBom";
import { members } from "./model";

export function SceneTree() {
  const {
    project,
    selectedId,
    selectedSceneDeviceId,
    documentLocked,
    publicEntries,
  } = useWorkspace();
  const [search, setSearch] = useState("");
  const query = search.trim().toLowerCase();
  const left = useDisplay((s) => s.left);
  const rows = useMemo(() => (project ? members(project) : []), [project]);
  const assets = new Set([
    ...publicEntries.map((e) => e.specId),
    ...(project?.definitions.map((d) => d.specId) ?? []),
  ]).size;
  return (
    <aside className="panel bom" aria-label="资产与场景">
      <div className="sidebar-top">
        <div className="panel-switch" role="tablist" aria-label="资源视图">
          <button
            role="tab"
            aria-label="资产"
            aria-selected={left === "assets"}
            onClick={() => useDisplay.setState({ left: "assets" })}
          >
            <Boxes size={14} />
            资产<small>{assets}</small>
          </button>
          <button
            role="tab"
            aria-label="场景 BOM"
            aria-selected={left === "bom"}
            onClick={() => useDisplay.setState({ left: "bom" })}
          >
            <Network size={14} />
            场景 BOM<small>{rows.length}</small>
          </button>
        </div>
        <div className="pane-fill" hidden={left !== "assets"}>
          <AssetPanel />
        </div>
        <div className="pane-fill" hidden={left !== "bom"}>
          <ActiveSceneBom rows={rows} />
        </div>
      </div>
      <section className="sidebar-pane scene-browser" aria-label="场景库">
        <div className="panel-heading">
          <span>可导入场景</span>
          <div className="sidebar-heading-tools">
            <button
              type="button"
              className="icon-button"
              aria-label="清理场景"
              title={
                documentLocked
                  ? "请先停止并重置仿真"
                  : "清理当前设备、场景和连接"
              }
              disabled={
                documentLocked ||
                !project ||
                !(
                  project.instances.length ||
                  project.scenePackages?.length ||
                  project.connections?.length ||
                  project.plc
                )
              }
              onClick={() => void clearScene().catch(reportError)}
            >
              <Brush size={14} />
            </button>
            <button
              type="button"
              className="icon-button"
              aria-label="定位"
              title="定位选中的现场资产"
              disabled={!selectedId}
              onClick={() =>
                useWorkspace.setState((s) => ({ focusToken: s.focusToken + 1 }))
              }
            >
              <Crosshair size={14} />
            </button>
            <button
              type="button"
              className="icon-button"
              aria-label="移除"
              title="移除选中的现场资产"
              disabled={
                !selectedId || !!selectedSceneDeviceId || documentLocked
              }
              onClick={() => removeSelected().catch(reportError)}
            >
              <Trash2 size={14} />
            </button>
          </div>
        </div>
        <div className="search-field">
          <Search size={13} />
          <input
            aria-label="搜索场景"
            placeholder="搜索名称、场景 ID 或来源…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <div className="sidebar-pane-body">
          <SceneLibrary query={query} />
        </div>
      </section>
    </aside>
  );
}
