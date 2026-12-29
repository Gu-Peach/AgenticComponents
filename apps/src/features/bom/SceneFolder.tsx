import { useState, useSyncExternalStore, type ReactNode } from "react";
import {
  ChevronDown,
  ChevronRight,
  Eye,
  EyeOff,
  FileCode2,
  Settings,
  SlidersHorizontal,
  Zap,
  Cable,
  Box,
} from "lucide-react";
import { DeviceIcon } from "@/components/ui/DeviceIcon";
import { useWorkspace } from "@/stores/workspace";
import { jumpSection, useDisplay } from "@/stores/display";
import { showDeviceSource } from "@/services/programSources";
import { sceneRuntimeController as controller } from "@/services/SceneRuntimeController";
import { toggleVisibility, type BomMember } from "./model";

function StateDot({ member }: { member: BomMember }) {
  const scene = member.scene!;
  const run = useSyncExternalStore(
    controller.subscribe,
    () => controller.snapshot(scene.id),
    () => undefined,
  );
  if (!run) return null;
  const nodes = new Set(
    scene.bundle.calls.filter((c) => c.device === member.id).map((c) => c.node),
  );
  const action = [...run.process.activations]
    .reverse()
    .find((a) => nodes.has(a.node));
  const state = action?.state ?? "idle";
  const status = /fail|error/.test(state)
    ? "failed"
    : /wait|blocked/.test(state)
      ? "waiting"
      : /succeed|complete/.test(state)
        ? "succeeded"
        : action
          ? "running"
          : "idle";
  return (
    <i
      className="led"
      title={state}
      role="img"
      aria-label={state}
      style={{
        background: "var(--status-" + status + ")",
        height: 6,
        width: 6,
      }}
    />
  );
}
export function SceneFolder({
  member: m,
  children,
}: {
  member: BomMember;
  children?: ReactNode;
}) {
  const locked = useWorkspace((s) => s.documentLocked);
  const selected = useWorkspace((s) =>
    m.scene
      ? s.selectedId === m.scene.id && s.selectedSceneDeviceId === m.id
      : s.selectedId === m.id,
  );
  const [open, expand] = useState(false);
  const choose = () => {
    useWorkspace
      .getState()
      .select(m.scene?.id ?? m.id, m.scene ? m.id : undefined);
    useDisplay.setState({ right: "device" });
  };
  const section = (id: string) => {
    choose();
    jumpSection("inspector-" + id);
  };
  const groups = [
    { id: "behavior", label: "行为", Icon: Settings, items: m.behaviors },
    { id: "spatial", label: "空间接口", Icon: Cable, items: m.ports },
    { id: "interfaces", label: "信号接口", Icon: Zap, items: m.signals },
  ];
  return (
    <div className="bom-member" data-member={m.id}>
      <div
        className={
          "tree-row scene-device-row" +
          (selected ? " selected" : "") +
          (m.hidden ? " hidden-object" : "")
        }
      >
        <button
          className="tree-select"
          aria-label={m.scene ? "选择 " + m.id : m.name}
          title={m.name + " · " + m.id}
          aria-expanded={open}
          aria-pressed={selected}
          onClick={() => {
            choose();
            expand(!open);
          }}
          onDoubleClick={() =>
            useWorkspace.setState((s) => ({ focusToken: s.focusToken + 1 }))
          }
        >
          {open ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
          <DeviceIcon type={m.type} size={15} />
          <span>{m.name}</span>
          <small className="scene-device-id">{m.id}</small>
          {m.scene && <StateDot member={m} />}
        </button>
        <button
          className="icon-button visibility"
          disabled={locked || (!!m.scene && !m.bound)}
          title={
            locked
              ? "请先停止仿真"
              : !m.bound
                ? "未绑定场景网格"
                : m.hidden
                  ? "显示"
                  : "隐藏"
          }
          aria-label={
            (m.hidden ? "显示 " : "隐藏 ") + (m.scene ? m.id : m.name)
          }
          onClick={() => toggleVisibility(m)}
        >
          {m.hidden ? <EyeOff size={13} /> : <Eye size={13} />}
        </button>
      </div>
      <div className="bom-branches" hidden={!open}>
        <button onClick={() => section("params")}>
          <SlidersHorizontal size={13} />
          属性与参数
        </button>
        <button onClick={() => section("geometry")}>
          <Box size={13} />
          几何与节点
        </button>
        {m.type ? (
          <button
            onClick={() => {
              choose();
              void showDeviceSource(m.type!, m.version);
            }}
          >
            <FileCode2 size={13} />
            行为脚本 · behavior.ts
          </button>
        ) : (
          <small>无已登记的行为脚本</small>
        )}
        {groups.map(({ id, label, Icon, items }) => (
          <details key={id}>
            <summary onClick={() => section(id)}>
              <Icon size={13} />
              {label}
              <small>{items.length}</small>
            </summary>
            {items.map((name) => (
              <button
                key={name}
                title={name}
                onClick={() => {
                  section(m.scene ? id + "-" + name : id);
                  if (id === "spatial")
                    useWorkspace.setState({ selectedInterface: name });
                }}
              >
                {name}
              </button>
            ))}
          </details>
        ))}
      </div>
      {children}
    </div>
  );
}
