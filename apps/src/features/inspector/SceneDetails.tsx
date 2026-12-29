import { useActiveResult } from "@/stores/jobs";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import {
  Box,
  ChevronDown,
  FileCode2,
  Layers3,
  Network,
  ScanLine,
  Workflow,
} from "lucide-react";
import type { ScenePackageInstance } from "@/contracts/scene-package";
import { useWorkspace } from "@/stores/workspace";
import { jumpSection, useDisplay } from "@/stores/display";
import { members, records } from "@/features/bom/model";
import { sceneRuntimeController as controller } from "@/services/SceneRuntimeController";
import { sceneSignalDisplay } from "@/domain/runtime/sceneSignalDisplay";
import { showDeviceSource, showProcess } from "@/services/programSources";
import styles from "./SceneDetails.module.css";

export function SceneSummary() {
  const job = useActiveResult();
  const { project, sceneMeta, history, modelErrors } = useWorkspace();
  if (!project) return null;
  const items = members(project);
  const list = project.scenePackages ?? [];
  const edges =
    (project.connections?.length ?? 0) +
    list.reduce((n, p) => n + (p.bundle.connections?.length ?? 0), 0);
  const issue = items.find(
    (i) => (!i.bound && !i.scene) || modelErrors[i.scene?.id ?? i.id],
  );
  const hasScript = list.some((p) => p.bundle.source_hashes["process.py"]);
  return (
    <aside className="panel inspector">
      <div className="panel-heading">
        <span>场景摘要</span>
        <Layers3 size={15} />
      </div>
      <div className={"inspector-scroll " + styles.summary}>
        <h3>{list[0]?.bundle.name ?? project.name}</h3>
        <small>
          {sceneMeta?.revision ? "修订 v" + sceneMeta.revision : "设计初态"} · Y
          向上 · m
        </small>
        <div className={styles.counts}>
          <span>
            <Box size={15} />
            设备与原型 <b>{items.length}</b>
          </span>
          <span>
            <Network size={15} />
            连接 <b>{edges}</b>
          </span>
        </div>
        <div className={styles.info}>
          <span>装配</span>
          <strong>{issue ? "待补模型" : "可编辑"}</strong>
        </div>
        <div className={styles.info}>
          <span>规划</span>
          <strong>
            {!items.length
              ? "等待设备"
              : issue
                ? "待补齐资源"
                : job?.points?.geometry_feasible
                  ? "几何可行"
                  : job?.status === "blocked"
                    ? "已阻断"
                    : "待订单校验"}
          </strong>
        </div>
        <div className={styles.info}>
          <span>运行</span>
          <strong>
            {job?.compiled
              ? "生成版已编译"
              : hasScript
                ? "已有工艺 · 待准备"
                : "等待工艺"}
          </strong>
        </div>
        {issue && <p className="warning-note">请检查 {issue.id} 的 GLB 绑定</p>}
        {items.length === 0 ? (
          <div className={styles.hint}>
            <ScanLine size={22} />
            <strong>搭建第一个工位</strong>
            <p>从左侧拖入设备，或单击「可导入场景」中的任意一行加载整场。</p>
            <button onClick={() => useDisplay.setState({ left: "assets" })}>
              浏览设备资产
            </button>
          </div>
        ) : (
          <button
            className="full-width"
            onClick={() => useDisplay.setState({ left: "bom" })}
          >
            <Workflow size={14} />
            查看场景 BOM
          </button>
        )}
        {list.map(
          (scene) =>
            scene.bundle.source_hashes["process.py"] && (
              <button
                key={scene.id}
                className="script-row"
                onClick={() => void showProcess(scene)}
              >
                <FileCode2 size={14} />
                {scene.bundle.id} / process.py
              </button>
            ),
        )}
        {history.length > 0 && <h4>最近选择</h4>}
        {history.map(({ id, sceneId }) => {
          const found = items.find(
            (i) => i.id === id && i.scene?.id === sceneId,
          );
          return found ? (
            <button
              key={id + sceneId}
              className="text-button"
              onClick={() =>
                useWorkspace
                  .getState()
                  .select(sceneId ?? id, sceneId ? id : undefined)
              }
            >
              {found.name} · {id}
            </button>
          ) : null;
        })}
      </div>
    </aside>
  );
}
const tabs = [
  ["base", "基本"],
  ["geometry", "几何"],
  ["params", "参数"],
  ["spatial", "接口"],
  ["behavior", "行为"],
  ["interfaces", "信号"],
];
export function Sections() {
  const ref = useRef<HTMLElement>(null);
  const [active, set] = useState("base");
  useEffect(() => {
    const pane = ref.current?.parentElement?.querySelector(".inspector-scroll");
    if (!pane) return;
    const onScroll = () => {
      const top = pane.getBoundingClientRect().top;
      const targets = Array.from(
        pane.querySelectorAll<HTMLElement>(
          '[id^="inspector-"].inspector-section',
        ),
      );
      const hit = targets
        .filter((e) => e.getBoundingClientRect().top <= top + 12)
        .pop();
      set(hit?.id.slice(10) ?? "base");
    };
    pane.addEventListener("scroll", onScroll);
    return () => pane.removeEventListener("scroll", onScroll);
  }, []);
  return (
    <nav ref={ref} className={styles.anchors}>
      {tabs.map(([id, label]) => (
        <button
          key={id}
          aria-current={active === id}
          onClick={() => jumpSection("inspector-" + id)}
        >
          {label}
        </button>
      ))}
    </nav>
  );
}
function fmt(v: unknown): string {
  if (typeof v === "number") return String(Number(v.toFixed(5)));
  if (Array.isArray(v)) return v.map(fmt).join(", ");
  if (typeof v === "object") return JSON.stringify(v);
  return String(v ?? "—");
}
export function SizeDiagram({ size }: { size?: number[] }) {
  return size?.length === 3 ? (
    <div className={styles.size}>
      <svg
        viewBox="0 0 108 92"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.3"
        aria-label="外形尺寸"
      >
        <path d="M13 29L52 13L95 28L55 45Z M13 29V64L55 80V45 M55 80L95 63V28" />
        <path strokeDasharray="3 3" d="M13 64L52 49L95 63M52 49V13" />
        <g stroke="none" fill="currentColor" fontSize="10">
          <text x="26" y="83">
            X
          </text>
          <text x="2" y="48">
            Y
          </text>
          <text x="81" y="80">
            Z
          </text>
        </g>
      </svg>
      <div>
        {size.map((n, i) => (
          <div key={i}>
            <b>{"XYZ"[i]}</b> {fmt(n)} m
          </div>
        ))}
      </div>
    </div>
  ) : null;
}
type Member = ScenePackageInstance["bundle"]["devices"][number];
function object(raw: unknown) {
  return raw && typeof raw === "object" ? (raw as Record<string, unknown>) : {};
}
function Nodes({
  scene,
  indices,
}: {
  scene: ScenePackageInstance;
  indices: number[];
}) {
  const [open, expand] = useState(false);
  return (
    <details open={open} onToggle={(e) => expand(e.currentTarget.open)}>
      <summary>GLB 节点树 · {indices.length}</summary>
      {open &&
        indices.map((i) => {
          const node = scene.bundle.nodes[i];
          return node ? (
            <div key={i} className={styles.branch}>
              <code>{node.name || "#" + i}</code>
              {node.children.length > 0 && (
                <Nodes scene={scene} indices={node.children} />
              )}
            </div>
          ) : null;
        })}
    </details>
  );
}
export function SceneDetails({
  scene,
  device: d,
}: {
  scene: ScenePackageInstance;
  device: Member;
}) {
  const run = useSyncExternalStore(
    controller.subscribe,
    () => controller.snapshot(scene.id),
    () => undefined,
  );
  const c = d.contract,
    id = d.instance_id;
  const type = String(c.device_type ?? ""),
    geo = object(d.geometry),
    binding = object(d.node_binding.root);
  const params = object(d.parameters),
    schema = object(c.params_schema);
  const ports = records(c.interfaces),
    signals = records(c.signal_ports),
    actions = records(c.transport_behaviors);
  const links = scene.bundle.connections ?? [];
  const title = String(c.display_name ?? object(c.definition).label ?? id);
  return (
    <aside className="panel inspector">
      <div className="panel-heading">
        设备明细 <small>{id}</small>
      </div>
      <Sections />
      <div className={"inspector-scroll " + styles.details}>
        <details open id="inspector-base" className="inspector-section">
          <summary>
            <ChevronDown size={12} />
            基本信息
          </summary>
          <div className="section-content">
            <h3>{title}</h3>
            <div className="id-line">
              <span>实例 ID</span>
              <code>{id}</code>
            </div>
            <div className="id-line">
              <span>所属场景</span>
              <span>{scene.bundle.name}</span>
            </div>
            <div className="id-line">
              <span>型号</span>
              <code>{fmt(c.device_spec_id)}</code>
            </div>
            <div className="id-line">
              <span>世界坐标 m</span>
              <code>{fmt(geo.world_position)}</code>
            </div>
            <div className="id-line">
              <span>姿态 xyzw</span>
              <code>{fmt(geo.world_rotation)}</code>
            </div>
          </div>
        </details>
        <details open id="inspector-geometry" className="inspector-section">
          <summary>
            <ChevronDown size={12} />
            几何与节点
          </summary>
          <div className="section-content">
            <code>{fmt(binding.name ?? d.node_binding.status)}</code>
            <SizeDiagram
              size={object(geo.bounds).size as number[] | undefined}
            />
            <Nodes scene={scene} indices={d.node_binding.node_indices} />
          </div>
        </details>
        <details open id="inspector-params" className="inspector-section">
          <summary>
            <ChevronDown size={12} />
            设备参数
          </summary>
          <div className="section-content">
            {[...new Set([...Object.keys(schema), ...Object.keys(params)])].map(
              (key) => {
                const spec = object(schema[key]),
                  value = params[key] ?? spec.default,
                  changed = params[key] !== undefined && value !== spec.default;
                return (
                  <div
                    className={styles.parameter}
                    key={key}
                    title={
                      "默认 " +
                      fmt(spec.default) +
                      " → 实例 " +
                      fmt(value) +
                      " " +
                      (spec.unit ?? "")
                    }
                  >
                    <div>
                      <strong>
                        {changed && <i />}
                        {key}
                      </strong>
                      <small>{fmt(spec.description ?? "")}</small>
                    </div>
                    <code>
                      {fmt(value)} {fmt(spec.unit ?? "")}
                      {changed && <small>默认 {fmt(spec.default)}</small>}
                    </code>
                  </div>
                );
              },
            )}
          </div>
        </details>
        <details open id="inspector-spatial" className="inspector-section">
          <summary>
            <ChevronDown size={12} />
            空间接口 · {ports.length}
          </summary>
          <div className="section-content">
            {ports.map((port) => {
              const name = String(port.interface_id);
              const link = links.find((e) =>
                [e.a, e.b].some(
                  (x) => x.instanceId === id && x.interfaceId === name,
                ),
              );
              const other =
                link && (link.a.instanceId === id ? link.b : link.a);
              return (
                <details key={name} id={"inspector-spatial-" + name}>
                  <summary>
                    {name} · {fmt(port.name)}
                  </summary>
                  <div>
                    角色 {fmt(object(object(port.capabilities).snap).role)}
                  </div>
                  <div>
                    局部坐标 m · {fmt(object(port.local_frame).position)}
                  </div>
                  {Object.entries(object(d.locations))
                    .filter(([, v]) => object(v).interface_id === name)
                    .map(([key, v]) => (
                      <div key={key}>
                        {key} · 世界坐标 m · {fmt(object(v).position)}
                      </div>
                    ))}
                  <code>
                    {other
                      ? "↔ " + other.instanceId + "." + other.interfaceId
                      : "无连接"}
                  </code>
                  <pre className="contract-json">
                    {JSON.stringify(port, null, 2)}
                  </pre>
                </details>
              );
            })}
          </div>
        </details>
        <details open id="inspector-behavior" className="inspector-section">
          <summary>
            <ChevronDown size={12} />
            行为 · {actions.length}
          </summary>
          <div className="section-content">
            {type ? (
              <button
                className="script-row"
                onClick={() => void showDeviceSource(type, fmt(c.version))}
              >
                <FileCode2 size={13} />
                行为脚本 · behavior.ts
              </button>
            ) : (
              <small>没有已登记的设备驱动</small>
            )}
            {actions.map((a) => (
              <details
                key={String(a.behavior_id)}
                id={"inspector-behavior-" + a.behavior_id}
              >
                <summary>
                  {fmt(a.behavior_id)} · {fmt(a.display_name)}
                </summary>
                <code>{fmt(a.executor_ref)}</code>
                <pre className="contract-json">
                  {JSON.stringify(
                    {
                      参数: a.arguments_schema,
                      条件: a.condition_contract,
                      完成: a.completion_contract,
                      输入: a.input_signals,
                      输出: a.output_signals,
                    },
                    null,
                    2,
                  )}
                </pre>
              </details>
            ))}
          </div>
        </details>
        <details open id="inspector-interfaces" className="inspector-section">
          <summary>
            <ChevronDown size={12} />
            信号接口 · {signals.length}
          </summary>
          <div className="section-content">
            {signals.map((p) => {
              const port = String(p.port_id),
                dir = p.direction === "input" ? "IN" : "OUT";
              const sample = sceneSignalDisplay(run, scene.id, id, port);
              return (
                <div
                  key={port}
                  className={styles.parameter}
                  id={"inspector-interfaces-" + dir + " · " + port}
                >
                  <div>
                    <strong>
                      {dir} · {port}
                    </strong>
                    <small>
                      {fmt(p.plc_type)} · {fmt(p.description)}
                    </small>
                  </div>
                  <code>
                    {sample.quality === "good" ? sample.text : "未观测"}
                    <small>
                      {sample.tick !== undefined
                        ? "t" + sample.tick + " · "
                        : ""}
                      {sample.quality}
                    </small>
                  </code>
                </div>
              );
            })}
          </div>
        </details>
      </div>
    </aside>
  );
}
