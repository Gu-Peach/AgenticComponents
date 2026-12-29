import { scenePorts, instancePorts } from "@/domain/spatial/scenePorts";
import { useWorkspace } from "@/stores/workspace";
import { useMemo, useState } from "react";
import { Html, Line } from "@react-three/drei";
import { Quaternion, Vector3 } from "three";
import { ChevronUp, Eye, EyeOff, Layers3, X } from "lucide-react";
import { usePalette } from "@/styles/appearance";
import { useJobs, useActiveResult, focusActor } from "@/stores/jobs";
import { overlayData } from "@/domain/spatial/processOverlay";
import type { PathSegment, PointRecord } from "@/contracts/jobs";
import { useDisplay } from "@/stores/display";
import styles from "./ProcessOverlay.module.css";

type V = PointRecord["position_m"];
const layers = {
  points: "工艺点",
  loaded: "带载",
  empty: "空载",
  logical: "示意",
  interfaces: "接口",
} as const;
function Marker({ items }: { items: PointRecord[] }) {
  const [hidden, hide] = useState(false);
  const xray = useJobs((s) => s.xray);
  const current = useJobs((s) => s.pointId);
  const step = useJobs((s) => s.stepId);
  const active = items.some(
    (p) => p.id === current || (step && p.step === step),
  );
  const point = items[0];
  return (
    <Html
      position={point.position_m}
      center
      occlude
      onOcclude={hide}
      zIndexRange={[7, 3]}
      style={{ pointerEvents: hidden && !xray ? "none" : "auto" }}
    >
      <button
        className={styles.dot}
        data-point-ids={items.map((p) => p.id).join(",")}
        data-world={point.position_m.join(",")}
        style={{ opacity: hidden ? (xray ? 0.4 : 0) : 1 }}
        aria-hidden={hidden && !xray}
        tabIndex={hidden && !xray ? -1 : 0}
        aria-pressed={active}
        aria-label={"工艺点 " + point.id + " " + point.actor}
        title={items.map((p) => p.actor + " · " + p.reference).join("\n")}
        onClick={(e) => {
          e.stopPropagation();
          const p =
            items[
              (items.findIndex((p) => p.id === current) + 1) % items.length
            ];
          useJobs.setState({ pointId: p.id, stepId: p.step });
        }}
      >
        {items.length > 1 && <b>{items.length}</b>}
      </button>
    </Html>
  );
}
const inert = () => {};
function Path({ record, path }: { record: PathSegment; path: V[] }) {
  const colors = usePalette();
  const step = useJobs((s) => s.stepId);
  const xray = useJobs((s) => s.xray);
  const active = step === record.step;
  const mid = Math.max(1, Math.floor(path.length / 2));
  const start = new Vector3(...path[mid - 1]),
    end = new Vector3(...path[mid]);
  const delta = end.clone().sub(start);
  if (path.length === 2 && delta.length() < 1e-6) return null;
  const props = {
    dashed: record.kind !== "loaded",
    dashSize: record.kind === "empty" ? 0.11 : 0.025,
    gapSize: 0.047,
    transparent: true,
    opacity: step && !active ? 0.35 : 1,
    depthWrite: false,
    depthTest: !xray,
    raycast: inert,
  };
  return (
    <group name={"process-path/" + record.id}>
      <Line
        points={path}
        {...props}
        color={colors.outline}
        lineWidth={active ? 4.5 : 3}
        renderOrder={9}
      />
      <Line
        points={path}
        {...props}
        color={colors.process}
        lineWidth={active ? 2.5 : 1.5}
        renderOrder={10}
      />
      {delta.length() > 0.045 && (
        <mesh
          position={start.lerp(end, 0.5)}
          quaternion={new Quaternion().setFromUnitVectors(
            new Vector3(0, 1, 0),
            delta.normalize(),
          )}
          raycast={inert}
          renderOrder={11}
        >
          <coneGeometry args={[0.017, 0.06, 8]} />
          <meshBasicMaterial
            color={colors.process}
            depthTest={!xray}
            depthWrite={false}
            transparent
            opacity={props.opacity}
            toneMapped={false}
          />
        </mesh>
      )}
    </group>
  );
}
export function ProcessOverlay() {
  const plan = useActiveResult()?.points;
  const shown = useJobs((s) => s.layers);
  const data = useMemo(() => plan && overlayData(plan), [plan]);
  if (!data) return null;
  return (
    <group name="process-overlay">
      {shown.points &&
        data.groups.map((items) => <Marker key={items[0].id} items={items} />)}
      {data.paths
        .filter((p) => shown[p.record.kind])
        .map((p) => (
          <Path key={p.record.id} {...p} />
        ))}
    </group>
  );
}
function useInterfaceCount() {
  return useWorkspace((s) => {
    const pkg = s.project?.scenePackages?.find((p) => p.id === s.selectedId);
    if (pkg) {
      const d = pkg.bundle.devices.find(
        (d) => d.instance_id === s.selectedSceneDeviceId,
      );
      return d && !pkg.hiddenDeviceIds?.includes(d.instance_id)
        ? scenePorts(d).length
        : 0;
    }
    const instance = s.project?.instances.find(
      (i) => i.instanceId === s.selectedId,
    );
    const def =
      instance &&
      s.project?.definitions.find((d) => d.specId === instance.specId);
    return instance?.visible && def ? instancePorts(def, instance).length : 0;
  });
}
export function ProcessLegend() {
  const count = useInterfaceCount();
  const result = useActiveResult();
  const plan = result?.points;
  const job = useJobs();
  const [min, setMin] = useState(false);
  const full = useDisplay((s) => s.full);
  if (!plan || full || !plan.points.length) return null;
  const p = plan.points.find((p) => p.id === job.pointId);
  return (
    <div className={styles.legend + " workspace-overlay"} aria-label="工艺图例">
      {p && (
        <div className={styles.card}>
          <button
            className="icon-button"
            aria-label="关闭工艺点"
            onClick={() =>
              useJobs.setState({ pointId: undefined, stepId: undefined })
            }
          >
            <X size={13} />
          </button>
          <strong>
            {p.id} · {p.role}
          </strong>
          <p>
            {p.step} / {p.transition} · {p.reference}
          </p>
          <code>{p.position_m.map((n) => n.toFixed(4)).join(", ")} m</code>
          <p>
            {p.subject} · {p.origin}
          </p>
          <button onClick={() => focusActor(p.actor)}>
            {p.actor} ↔ {p.label}
          </button>
        </div>
      )}
      <button
        className={styles.title}
        onClick={() => setMin(!min)}
        aria-expanded={!min}
      >
        <Layers3 size={13} />
        {plan.geometry_feasible ? "规划图层" : "部分落点"} ·{" "}
        {plan.points.length} 点<ChevronUp size={13} />
      </button>
      {!min && (
        <>
          {Object.entries(layers).map(([name, title]) => {
            const key = name as keyof typeof layers;
            return (
              <label key={key}>
                <input
                  type="checkbox"
                  checked={job.layers[key]}
                  onChange={() =>
                    useJobs.setState((s) => ({
                      layers: { ...s.layers, [key]: !s.layers[key] },
                    }))
                  }
                />
                <i data-layer={key} />
                {title}
                <small>
                  {key === "points"
                    ? plan.points.length
                    : key === "interfaces"
                      ? count
                      : plan.segments.filter((s) => s.kind === key).length}
                </small>
              </label>
            );
          })}
          <button
            aria-pressed={job.xray}
            onClick={() => useJobs.setState({ xray: !job.xray })}
          >
            {job.xray ? <Eye size={13} /> : <EyeOff size={13} />}透视
          </button>
          <select
            aria-label="定位工艺点"
            value={p?.id ?? ""}
            onChange={(e) => {
              const point = plan.points.find((p) => p.id === e.target.value);
              useJobs.setState({
                pointId: point?.id,
                stepId: point?.step,
                xray: true,
              });
            }}
          >
            <option value="">查看全部落点</option>
            {plan.points.map((p) => (
              <option key={p.id} value={p.id}>
                {p.id} · {p.reference}
              </option>
            ))}
          </select>
        </>
      )}
    </div>
  );
}
