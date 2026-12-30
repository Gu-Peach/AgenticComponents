import {
  SceneDetails,
  SceneSummary,
  SizeDiagram,
  Sections,
} from "./SceneDetails";
import { MountedAxisPanel } from "@/features/runtime/MountedAxisPanel";
import { RobotSimulationPanel } from "@/features/runtime/RobotSimulationPanel";
import { SimulationPanel } from "@/features/runtime/SimulationPanel";
import { RuntimeSignalsPanel } from "@/features/runtime/RuntimeSignalsPanel";
import { resolveInterfaceFrame } from "@/domain/resolveInterfaceFrame";
import { useState, type ReactNode } from "react";
import { SlidersHorizontal, ChevronDown, Info } from "lucide-react";
import { useWorkspace } from "@/stores/workspace";
import { DeviceIcon } from "@/components/ui/DeviceIcon";
import { ParameterField } from "@/components/ui/ParameterField";
import { BehaviorPanel } from "@/features/preview/BehaviorPanel";
import {
  typeLabels,
  type DeviceDefinition,
  type Vec3,
} from "@/contracts/device";
import { resolveParameters, semanticIssues } from "@/validation/contracts";
import { usePreview } from "@/hooks/usePreview";
import { isActive } from "@/contracts/preview";
import {
  upgradeModelContract,
  reportError,
} from "@/commands/workspaceCommands";
function Section({
  title,
  children,
  open = true,
  badge,
  sectionId,
}: {
  title: string;
  children: ReactNode;
  open?: boolean;
  badge?: string;
  sectionId?: string;
}) {
  return (
    <details id={sectionId} className="inspector-section" open={open}>
      <summary>
        <ChevronDown size={12} />
        {title}
        {badge && <small>{badge}</small>}
      </summary>
      <div className="section-content">{children}</div>
    </details>
  );
}
function ModelScope({ definition }: { definition: DeviceDefinition }) {
  const execution = definition.source?.runtime_execution_contract;
  const scope =
    execution &&
    typeof execution === "object" &&
    "simulation_scope" in execution
      ? execution.simulation_scope
      : undefined;
  return typeof scope === "string" ? (
    <p className="muted-note">{scope}</p>
  ) : null;
}
export function Inspector() {
  const {
    project,
    selectedId,
    selectedSceneDeviceId,
    modelErrors,
    modelNodes,
    sizes,
    inspectorTarget,
    selectedAsset,
    publicEntries,
    catalogDefinitions,
    definitionError,
    selectedInterface,
    documentLocked,
  } = useWorkspace();
  const state = usePreview();
  const [error, setError] = useState("");
  const instance = project?.instances.find((i) => i.instanceId === selectedId);
  const def = project?.definitions.find((d) => d.specId === instance?.specId);
  const locked = isActive(state.status) || documentLocked;
  if (inspectorTarget === "catalog") {
    const entry = publicEntries.find((e) => e.specId === selectedAsset);
    const asset = entry
      ? catalogDefinitions[entry.specId]
      : project?.definitions.find((d) => d.specId === selectedAsset);
    return (
      <aside className="panel inspector">
        <div className="panel-heading">资产定义 · 只读</div>
        <div className="inspector-scroll" key={selectedAsset ?? "none"}>
          {definitionError && entry ? (
            <div className="section-content">
              <p role="alert" className="error-text">
                {definitionError}
              </p>
              <p className="muted-note">请刷新资产目录后重新选择该型号。</p>
            </div>
          ) : asset ? (
            <>
              <div className="model-contract-summary">
                <h3>{asset.name}</h3>
                <code>
                  {asset.specId} · {asset.revision}
                </code>
                <p className="muted-note">{asset.description}</p>
                {entry && "sizeM" in entry && (
                  <SizeDiagram size={entry.sizeM} />
                )}
                <ModelScope definition={asset} />
                {entry && "reference" in entry && (
                  <div className="row space-between">
                    <span>来源 {entry.reference}</span>
                    <a download={entry.id + ".json"} href={entry.schemaUrl}>
                      下载型号契约
                    </a>
                  </div>
                )}
              </div>
              <Section
                title="空间接口"
                badge={String(asset.spatialInterfaces?.length ?? 0)}
                open={(asset.spatialInterfaces?.length ?? 0) <= 8}
              >
                {asset.spatialInterfaces?.map((p) => (
                  <details key={p.interface_id}>
                    <summary>{p.name}</summary>
                    <p className="muted-note">
                      {p.interface_id} · {p.capabilities.snap.role}
                    </p>
                    {p.local_frame && (
                      <p>局部位置 {p.local_frame.position.join(", ")} m</p>
                    )}
                    <p>可连接 {p.capabilities.snap.accepts.join("、")}</p>
                  </details>
                ))}
              </Section>
              <Section
                title="设备参数"
                badge={String(Object.keys(asset.paramsSchema).length)}
              >
                {Object.entries(asset.paramsSchema).map(([key, spec]) => (
                  <div className="parameter-row" key={key}>
                    <label title={spec.description}>
                      {key}
                      <small>{spec.description}</small>
                    </label>
                    <ParameterField
                      name={`定义 ${key}`}
                      spec={spec}
                      value={spec.default}
                      disabled
                      onCommit={() => {}}
                    />
                  </div>
                ))}
              </Section>
              <Section
                title="设备行为"
                badge={String(asset.behaviors.length)}
                open={false}
              >
                {asset.behaviors.map((b) => (
                  <details key={b.id}>
                    <summary>{b.label}</summary>
                    <code>{b.id}</code>
                    <p className="muted-note">{b.completion}</p>
                  </details>
                ))}
              </Section>
              <Section
                title="信号接口"
                badge={String(asset.interfaces.length)}
                open={false}
              >
                {asset.interfaces.map((p) => (
                  <p key={p.id}>
                    <code>{p.id}</code> · {p.direction} · {p.valueType}
                  </p>
                ))}
              </Section>
            </>
          ) : (
            <p>正在读取设备定义…</p>
          )}
        </div>
      </aside>
    );
  }
  const scene = project?.scenePackages?.find((item) => item.id === selectedId);
  const member = scene?.bundle.devices.find(
    (item) => item.instance_id === selectedSceneDeviceId,
  );
  if (member && scene)
    return (
      <SceneDetails key={member.instance_id} device={member} scene={scene} />
    );
  if (!instance || !def) return <SceneSummary />;
  const values = resolveParameters(def, instance.paramOverrides);
  return (
    <aside className="panel inspector">
      <div className="panel-heading">
        <span>
          设备明细 <small>INSPECTOR</small>
        </span>
        <SlidersHorizontal size={14} />
      </div>
      <Sections />
      <div className="inspector-scroll">
        <div className="device-heading">
          <div className={`device-heading-icon art-${def.deviceType}`}>
            <DeviceIcon type={def.deviceType} size={24} />
          </div>
          <div>
            <strong>{instance.name}</strong>
            <small>
              {typeLabels[def.deviceType]} / {def.revision}
            </small>
          </div>
        </div>
        <div className="device-chips">
          <span className="pill">
            {def.asset.assetId ? "GLB" : "待关联 GLB"}
          </span>
          <span className="pill warning">
            {def.template ? "待配置模板" : "定义已加载"}
          </span>
        </div>
        <ModelScope definition={def} />
        {def.template && def.specId.startsWith("model.") && (
          <Section title="旧版资产">
            <p className="muted-note">
              本场景仍使用旧的类型模板。可为本型号的全部实例加载契约，保留位姿和兼容的参数覆盖。
            </p>
            <button
              disabled={locked}
              onClick={() =>
                void upgradeModelContract(def.specId).catch(reportError)
              }
            >
              加载本型号契约
            </button>
          </Section>
        )}
        {def.deviceType === "linear_rail" && !def.template && (
          <Section title="挂载定位">
            <MountedAxisPanel rail={instance.instanceId} />
          </Section>
        )}
        {def.deviceType === "conveyor" &&
          !def.template &&
          ["1.2", "1.3"].includes(String(def.source?.contract_version)) && (
            <Section title="接触式运行">
              <SimulationPanel />
              <RuntimeSignalsPanel />
            </Section>
          )}
        {def.deviceType === "robot_arm" &&
          def.source?.contract_version === "1.4" && (
            <Section title="机械臂运行">
              <RobotSimulationPanel />
            </Section>
          )}
        <Section sectionId="inspector-base" title="基本信息">
          <label className="field-row">
            <span>名称</span>
            <input
              aria-label="设备名称"
              value={instance.name}
              onChange={(e) =>
                useWorkspace
                  .getState()
                  .updateInstance(instance.instanceId, { name: e.target.value })
              }
            />
          </label>
          <div className="id-line">
            <span>实例 ID</span>
            <code title={instance.instanceId}>{instance.instanceId}</code>
          </div>
          <label className="field-row">
            <span>可见</span>
            <input
              type="checkbox"
              checked={instance.visible}
              onChange={(e) =>
                useWorkspace.getState().updateInstance(instance.instanceId, {
                  visible: e.target.checked,
                })
              }
            />
          </label>
        </Section>
        <Section title="变换" badge="本地坐标">
          <div className="axis-head">
            <span />
            <span className="axis-x">X</span>
            <span className="axis-y">Y</span>
            <span className="axis-z">Z</span>
          </div>
          {(["position", "rotation", "scale"] as const).map((field) => (
            <div className="vector-row" key={field}>
              <span>
                {field === "position"
                  ? "位置 m"
                  : field === "rotation"
                    ? "旋转 °"
                    : "缩放"}
              </span>
              {instance.transform[field].map((v, index) => (
                <ParameterField
                  key={`${instance.instanceId}-${field}-${index}`}
                  name={`${field}-${"XYZ"[index]}`}
                  spec={{ type: "number" }}
                  disabled={locked}
                  value={Number(
                    (field === "rotation" ? (v * 180) / Math.PI : v).toFixed(3),
                  )}
                  onCommit={(value) => {
                    const n = Number(value);
                    if (!Number.isFinite(n) || (field === "scale" && n <= 0)) {
                      setError("变换需要有限数值，缩放必须大于零");
                      return;
                    }
                    const vector = [...instance.transform[field]] as Vec3;
                    vector[index] =
                      field === "rotation" ? (n * Math.PI) / 180 : n;
                    useWorkspace
                      .getState()
                      .updateInstance(instance.instanceId, {
                        transform: { ...instance.transform, [field]: vector },
                      });
                    setError("");
                  }}
                />
              ))}
            </div>
          ))}
        </Section>
        <Section
          sectionId="inspector-params"
          title="设备参数"
          badge={`${Object.keys(values).length} 字段`}
        >
          {locked && (
            <p className="muted-note">
              预览期间参数只读。在线设定值通道尚未接入。
            </p>
          )}
          {Object.entries(def.paramsSchema).map(([key, spec]) => (
            <div className="parameter-row" key={key}>
              <label
                title={
                  instance.paramOverrides[key] !== undefined
                    ? "默认 " +
                      (spec.default ?? "未设置") +
                      " → 实例 " +
                      values[key] +
                      " " +
                      (spec.unit ?? "")
                    : spec.description
                }
              >
                {instance.paramOverrides[key] !== undefined && (
                  <i
                    className="led"
                    style={{ background: "var(--accent)", marginRight: 5 }}
                  />
                )}
                {key}
                {spec.required && <span className="required">*</span>}
                <small>
                  {instance.paramOverrides[key] !== undefined
                    ? "实例覆盖"
                    : "定义默认"}
                  {spec.mutability === "runtime_setpoint" ? " · 设定值" : ""}
                </small>
              </label>
              <ParameterField
                name={key}
                spec={spec}
                value={values[key]}
                disabled={
                  locked || (spec.min !== undefined && spec.min === spec.max)
                }
                onCommit={(value) => {
                  const overrides = {
                    ...instance.paramOverrides,
                    [key]: value,
                  };
                  const errors = semanticIssues(
                    def,
                    overrides,
                    ["1.3", "1.4"].includes(
                      String(def.source?.contract_version),
                    ),
                  );
                  if (errors.length) {
                    setError(errors.join("；"));
                    return;
                  }
                  useWorkspace.getState().updateInstance(instance.instanceId, {
                    paramOverrides: overrides,
                  });
                  setError("");
                }}
              />
            </div>
          ))}
          {error && (
            <div className="error-banner" role="alert">
              {error}
            </div>
          )}
        </Section>
        <Section sectionId="inspector-behavior" title="行为与动作预览">
          <BehaviorPanel
            key={`${instance.instanceId}:${def.revision}`}
            definition={def}
            instance={instance}
          />
        </Section>
        <Section
          sectionId="inspector-spatial"
          title="空间接口"
          badge={`${def.spatialInterfaces?.length ?? 0}`}
          open={Boolean(selectedInterface)}
        >
          {(def.spatialInterfaces ?? []).map((port) => (
            <details
              id={`interface-${port.interface_id}`}
              key={port.interface_id}
              open={selectedInterface === port.interface_id}
            >
              <summary>
                {port.name} · {port.capabilities.snap ? "吸附 " : ""}
              </summary>
              {project?.connections
                ?.filter((c) =>
                  [c.a, c.b].some(
                    (e) =>
                      e.instanceId === instance.instanceId &&
                      e.interfaceId === port.interface_id,
                  ),
                )
                .map((c) => {
                  const other =
                    c.a.instanceId === instance.instanceId ? c.b : c.a;
                  return (
                    <div className="row space-between" key={c.id}>
                      <code>
                        {other.instanceId}.{other.interfaceId}
                      </code>
                      <button
                        disabled={locked}
                        onClick={() =>
                          useWorkspace.getState().updateProject((p) => ({
                            ...p,
                            connections: p.connections?.filter(
                              (v) => v.id !== c.id,
                            ),
                          }))
                        }
                      >
                        断开
                      </button>
                    </div>
                  );
                })}
              <p className="muted-note">
                {port.interface_id} ·{" "}
                {port.local_frame
                  ? `局部位置 ${port.local_frame.position.join(", ")}`
                  : port.local_frame_pending
                    ? "坐标待提供，暂不可吸附"
                    : (() => {
                        try {
                          return `派生位置 ${resolveInterfaceFrame(port, def, values)?.position.join(", ")}`;
                        } catch (e) {
                          return `接口无法求解：${e instanceof Error ? e.message : String(e)}`;
                        }
                      })()}
              </p>
              <p className="muted-note">
                可连接 {port.capabilities.snap.accepts.join("、")}
              </p>
            </details>
          ))}
          {!def.spatialInterfaces?.length && (
            <small>尚未声明统一空间接口；旧定义可从原始数据迁移。</small>
          )}
        </Section>
        <Section
          sectionId="inspector-interfaces"
          title="信号接口"
          badge={`${def.interfaces.length}`}
          open={false}
        >
          <p className="muted-note">
            设备级信号独立于空间接口；PLC 映射保存在实例上，运行值待引擎接入。
          </p>
          {def.interfaces.map((port) => (
            <div className="binding-row" key={port.id}>
              <span className={`direction ${port.direction}`}>
                {port.direction === "input" ? "IN" : "OUT"}
              </span>
              <div>
                <code>{port.id}</code>
                <small>
                  {port.valueType} · {port.description}
                </small>
                <input
                  aria-label={`绑定 ${port.id}`}
                  placeholder="未绑定 PLC 变量"
                  value={instance.bindings[port.id] ?? ""}
                  disabled={locked}
                  onChange={(e) =>
                    useWorkspace
                      .getState()
                      .updateInstance(instance.instanceId, {
                        bindings: {
                          ...instance.bindings,
                          [port.id]: e.target.value,
                        },
                      })
                  }
                />
              </div>
            </div>
          ))}
          {!def.interfaces.length && <small>未声明控制信号接口</small>}
        </Section>
        <Section
          sectionId="inspector-geometry"
          title="模型节点与类型结构"
          open={false}
        >
          <SizeDiagram
            size={sizes[instance.instanceId]?.map(
              (n, i) => n * instance.transform.scale[i],
            )}
          />
          {modelErrors[instance.instanceId] && (
            <p className="error-text">{modelErrors[instance.instanceId]}</p>
          )}
          <p className="muted-note">
            {modelNodes[instance.instanceId]?.length ?? 0} 个已命名 GLB
            节点。节点映射及 TCP 配置由设备定义导入。
          </p>
          <div className="node-list">
            {modelNodes[instance.instanceId]?.map((name, i) => (
              <code key={`${i}-${name}`}>{name}</code>
            ))}
          </div>
          <pre className="contract-json">
            {JSON.stringify(def.typeSpecificContract, null, 2)}
          </pre>
        </Section>
        <Section title="定义诊断" open={false}>
          {def.diagnostics.map((message, i) => (
            <p className="muted-note" key={i}>
              <Info size={12} /> {message}
            </p>
          ))}
        </Section>
      </div>
    </aside>
  );
}
