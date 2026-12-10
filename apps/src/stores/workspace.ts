import type { CatalogEntry } from "@/contracts/catalog";
import { create } from "zustand";
import { createEmptyProject, instantiate } from "@/domain/catalog";
import type {
  DeviceDefinition,
  DeviceInstance,
  ProjectDocument,
} from "@/contracts/device";
export interface LogEntry {
  id: number;
  time: string;
  level: "info" | "error" | "warning";
  message: string;
}
interface WorkspaceState {
  addingAsset: string | null;
  publicEntries: CatalogEntry[];
  catalogDefinitions: Record<string, DeviceDefinition>;
  catalogStatus: "idle" | "loading" | "ready" | "error";
  catalogError: string;
  inspectorTarget: "scene" | "catalog";
  selectedInterface: string | null;
  selectAsset(id: string): void;
  project: ProjectDocument | null;
  selectedId: string | null;
  selectedSceneDeviceId: string | null;
  activeSceneId: string | null;
  setActiveScene(id: string): void;
  selectedAsset: string | null;
  dock: "plc" | "terminal";
  dockOpen: boolean;
  dirty: boolean;
  saving: boolean;
  notice: string;
  documentLocked: boolean;
  logs: LogEntry[];
  focusToken: number;
  modelNodes: Record<string, string[]>;
  modelErrors: Record<string, string>;
  initialize(project?: ProjectDocument): void;
  select(id: string | null, sceneDeviceId?: string): void;
  updateProject(fn: (p: ProjectDocument) => ProjectDocument): void;
  updateInstance(id: string, patch: Partial<DeviceInstance>): void;
  add(def: DeviceDefinition): void;
  log(message: string, level?: LogEntry["level"]): void;
}
let logId = 0;
export const useWorkspace = create<WorkspaceState>((set, get) => ({
  addingAsset: null,
  publicEntries: [],
  catalogDefinitions: {},
  catalogStatus: "idle",
  catalogError: "",
  inspectorTarget: "scene",
  selectedInterface: null,
  selectAsset(id) {
    set({
      selectedAsset: id,
      selectedId: null,
      selectedSceneDeviceId: null,
      inspectorTarget: "catalog",
      selectedInterface: null,
    });
  },
  project: null,
  selectedId: null,
  selectedSceneDeviceId: null,
  activeSceneId: null,
  selectedAsset: null,
  dock: "plc",
  dockOpen: true,
  dirty: false,
  saving: false,
  notice: "",
  documentLocked: false,
  logs: [],
  focusToken: 0,
  modelNodes: {},
  modelErrors: {},
  initialize(project = createEmptyProject()) {
    const activeSceneId = project.scenePackages?.at(-1)?.id ?? null;
    set({
      project,
      activeSceneId,
      dock: "plc",
      dockOpen: true,
      inspectorTarget: "scene",
      selectedInterface: null,
      selectedId: project.instances[0]?.instanceId ?? null,
      selectedSceneDeviceId: null,
      selectedAsset: project.definitions[0]?.specId ?? null,
      dirty: false,
      modelErrors: {},
      modelNodes: {},
    });
  },
  select(id, sceneDeviceId) {
    set((s) => ({
      selectedId: id,
      selectedSceneDeviceId: sceneDeviceId ?? null,
      inspectorTarget: "scene",
      selectedInterface: null,
      activeSceneId:
        !s.documentLocked &&
        s.project?.scenePackages?.some((scene) => scene.id === id)
          ? id
          : s.activeSceneId,
    }));
  },
  setActiveScene(id) {
    const s = get();
    if (
      !s.documentLocked &&
      s.project?.scenePackages?.some((scene) => scene.id === id)
    ) {
      set({ activeSceneId: id });
    }
  },
  updateProject(fn) {
    if (get().documentLocked) {
      get().log("请先停止预览再编辑场景文档", "warning");
      return;
    }
    const p = get().project;
    if (p) {
      const project = { ...fn(p), revision: p.revision + 1 };
      const { activeSceneId } = get();
      set({
        project,
        dirty: true,
        activeSceneId: project.scenePackages?.some(
          (scene) => scene.id === activeSceneId,
        )
          ? activeSceneId
          : (project.scenePackages?.at(-1)?.id ?? null),
      });
    }
  },
  updateInstance(id, patch) {
    get().updateProject((p) => ({
      ...p,
      ...((patch.transform || patch.paramOverrides) && p.connections
        ? {
            connections: p.connections.filter(
              (c) => c.a.instanceId !== id && c.b.instanceId !== id,
            ),
          }
        : {}),
      instances: p.instances.map((i) =>
        i.instanceId === id ? { ...i, ...patch } : i,
      ),
    }));
  },
  add(def) {
    const p = get().project;
    if (!p || get().documentLocked) return;
    const item = instantiate(def, p.instances.length);
    get().updateProject((p) => ({ ...p, instances: [...p.instances, item] }));
    set({
      selectedId: item.instanceId,
      selectedSceneDeviceId: null,
      inspectorTarget: "scene",
      selectedInterface: null,
    });
    get().log(`添加实例 ${item.name}`);
  },
  log(message, level = "info") {
    set((s) => ({
      logs: [
        ...s.logs.slice(-499),
        {
          id: ++logId,
          time: new Date().toLocaleTimeString("zh-CN", { hour12: false }),
          level,
          message,
        },
      ],
      notice: level === "error" ? message : s.notice,
    }));
  },
}));
