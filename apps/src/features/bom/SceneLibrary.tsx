import {
  fetchLayouts,
  openWorkcell,
  type Workcell,
} from "@/services/WorkcellCatalog";
import { useEffect, useRef, useState } from "react";
import { ArrowDownToLine, Check, LoaderCircle, RotateCw } from "lucide-react";
import type { SceneEntry } from "@/contracts/scene-package";
import type { LibraryRow } from "@/contracts/scene-document";
import {
  fetchSceneCatalog,
  importScenePackage,
} from "@/services/PublicSceneCatalog";
import { projectRepository } from "@/services/BrowserProjectRepository";
import { confirmSwitch, loadVersion } from "@/services/SceneLibraryRepository";
import { useWorkspace } from "@/stores/workspace";

const sources = {
  builtin: "内置",
  generated: "生成",
  local: "本地",
  imported: "导入",
};
type Row = LibraryRow & { entry?: SceneEntry; layout?: Workcell };
const rowKey = (s: Pick<LibraryRow, "source" | "sceneId">) =>
  s.source + ":" + s.sceneId;

export function SceneLibrary({ query }: { query: string }) {
  const locked = useWorkspace((s) => s.documentLocked);
  const active = useWorkspace((s) => s.sceneMeta);
  const revision = useWorkspace((s) => s.libraryChange);
  const [entries, setEntries] = useState<Row[]>([]);
  const [workcells, setWorkcells] = useState<Row[]>([]);
  const [stored, setStored] = useState<LibraryRow[]>([]);
  const [retry, reload] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const generation = useRef(0);
  useEffect(() => {
    let live = true;
    fetchLayouts()
      .then((data) => {
        if (live)
          setWorkcells(
            data.map((layout) => ({
              sceneId: layout.id,
              name: layout.name,
              revision: layout.revision,
              source: "generated",
              layout,
            })),
          );
      })
      .catch((e) => {
        if (live) setError(e.message);
      });
    fetchSceneCatalog()
      .then((data) => {
        if (live)
          setEntries(
            data.map((entry) => ({
              sceneId: entry.id,
              name: entry.name,
              revision: 1,
              source: "builtin",
              entry,
            })),
          );
      })
      .catch((e) => {
        if (live) setError(e.message);
      });
    return () => {
      live = false;
    };
  }, [retry]);
  useEffect(() => {
    let live = true;
    projectRepository
      .list()
      .then((rows) => {
        if (live) setStored(rows);
      })
      .catch((e) => {
        if (live) setError(e.message);
      });
    return () => {
      live = false;
    };
  }, [revision, retry]);
  async function load(row: Row) {
    const token = ++generation.current;
    const current = () => generation.current === token;
    setError("");
    try {
      if (!(await confirmSwitch()) || !current()) return;
      setBusy(rowKey(row));
      if (row.layout) await openWorkcell(row.layout, current);
      else if (row.entry) await importScenePackage(row.entry, current);
      else await loadVersion(row, current);
    } catch (error) {
      if (current())
        setError(error instanceof Error ? error.message : String(error));
    } finally {
      if (current()) setBusy("");
    }
  }
  const rows = [...stored, ...workcells, ...entries].filter((s) =>
    (s.name + " " + s.sceneId + " " + sources[s.source])
      .toLowerCase()
      .includes(query),
  );
  return (
    <div className="scene-library">
      {error && (
        <div role="alert" className="error-banner">
          {error}
          <button
            aria-label="重试读取场景"
            onClick={() => {
              setError("");
              reload((r) => r + 1);
            }}
          >
            <RotateCw size={14} />
          </button>
        </div>
      )}
      {rows.map((row) => {
        const key = rowKey(row),
          loading = busy === key,
          selected = !!active && rowKey(active) === key;
        return (
          <button
            key={key}
            className="library-row"
            title={
              locked ? "请先停止并重置仿真" : row.name + " · " + row.sceneId
            }
            aria-label={row.name}
            aria-current={selected ? "true" : undefined}
            aria-busy={loading}
            data-scene-id={row.sceneId}
            disabled={locked || loading}
            onClick={() => void load(row)}
          >
            <small className={"source-badge " + row.source}>
              {sources[row.source]}
            </small>
            <span>{row.name}</span>
            <small className="version">v{row.revision}</small>
            {loading ? (
              <LoaderCircle size={13} />
            ) : selected ? (
              <Check size={13} />
            ) : (
              <ArrowDownToLine size={13} />
            )}
          </button>
        );
      })}
      {!rows.length && (
        <p className="scene-tree-message">
          {entries.length ? "没有匹配的场景" : "正在读取场景目录…"}
        </p>
      )}
    </div>
  );
}
