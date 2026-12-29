import { reportError } from "@/commands/workspaceCommands";
import {
  useActiveResult,
  showGenerated,
  restoreGenerated,
} from "@/stores/jobs";
import { useState } from "react";
import { FileCode2, Search, FolderOpen, Folder } from "lucide-react";
import { useWorkspace } from "@/stores/workspace";
import { showProcess } from "@/services/programSources";
import { typeLabels } from "@/contracts/device";
import type { BomMember } from "./model";
import { SceneFolder } from "./SceneFolder";

export function ActiveSceneBom({ rows }: { rows: BomMember[] }) {
  const generated = useActiveResult();
  const [query, search] = useState("");
  const archived = useWorkspace((s) => s.sceneMeta?.artifacts);
  const project = useWorkspace((s) => s.project);
  const [closed, toggle] = useState<string[]>([]);
  if (!project) return null;
  const filter = query.trim().toLowerCase();
  const groups = [
    ...(project.scenePackages ?? []),
    ...(project.instances.length ? [undefined] : []),
  ];
  return (
    <section className="sidebar-pane active-bom" aria-label="当前项目">
      <label className="search-field">
        <Search size={13} />
        <input
          aria-label="搜索当前设备"
          placeholder="查找设备、接口或行为…"
          value={query}
          onChange={(e) => search(e.target.value)}
        />
      </label>
      <div className="sidebar-pane-body">
        {groups.map((scene) => {
          const key = scene?.id ?? project.id;
          const open = !!filter || !closed.includes(key);
          const name = scene ? scene.bundle.name + " · 场景" : project.name;
          const devices = rows.filter((row) => row.scene?.id === scene?.id);
          const visible = devices.filter((d) =>
            [
              d.name,
              d.id,
              d.type && typeLabels[d.type],
              ...d.ports,
              ...d.behaviors,
              ...d.signals,
            ]
              .join(" ")
              .toLowerCase()
              .includes(filter),
          );
          const renderMember = (m: BomMember): React.ReactNode => (
            <SceneFolder member={m} key={m.id}>
              {!filter &&
                devices
                  .filter((child) => child.parent === m.id)
                  .map((child) => (
                    <div className="bom-mounted" key={child.id}>
                      {renderMember(child)}
                    </div>
                  ))}
            </SceneFolder>
          );
          return (
            <div key={key} className="scene-folder">
              <button
                className="scene-folder-toggle project-folder-toggle"
                aria-label={name}
                aria-expanded={open}
                onClick={() => {
                  toggle(
                    open ? [...closed, key] : closed.filter((k) => k !== key),
                  );
                  if (scene) useWorkspace.getState().select(scene.id);
                }}
              >
                {open ? <FolderOpen size={15} /> : <Folder size={15} />}
                <span>{name}</span>
                <small className="folder-count">{visible.length}</small>
              </button>
              <div hidden={!open}>
                {generated?.program && (
                  <button
                    className="script-row"
                    onClick={() => void showGenerated(generated)}
                  >
                    <FileCode2 size={14} />
                    生成工艺 · process.py
                  </button>
                )}
                {archived
                  ?.filter(
                    (r) =>
                      r.kind === "generated" && r.jobId !== generated?.jobId,
                  )
                  .map((record) => (
                    <button
                      className="script-row"
                      title="重新校验布局、版本和程序摘要"
                      key={String(record.jobId)}
                      onClick={() =>
                        void restoreGenerated(record).catch(reportError)
                      }
                    >
                      <FileCode2 size={14} />
                      生成版本 · {String(record.hash).slice(0, 8)}
                    </button>
                  ))}
                {scene?.bundle.source_hashes["process.py"] ? (
                  <button
                    className="script-row"
                    onClick={() => void showProcess(scene)}
                  >
                    <FileCode2 size={14} />
                    已有工艺 · process.py
                  </button>
                ) : (
                  !generated?.program &&
                  !archived?.length && (
                    <p className="scene-tree-message">尚无场景工艺</p>
                  )
                )}
                {visible
                  .filter(
                    (d) =>
                      filter ||
                      !d.parent ||
                      !devices.some((p) => p.id === d.parent),
                  )
                  .map(renderMember)}
                {!visible.length && filter && (
                  <p className="scene-tree-message">未找到匹配设备</p>
                )}
              </div>
            </div>
          );
        })}
        {!groups.length && (
          <p className="empty-state">场景为空，拖入资产或加载下方场景。</p>
        )}
      </div>
    </section>
  );
}
