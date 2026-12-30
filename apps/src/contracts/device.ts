import type { SpatialInterface } from "./spatial";
export const deviceTypes = [
  "agv",
  "conveyor",
  "lift_table",
  "linear_rail",
  "material_source_station",
  "robot_arm",
  "rotary_table",
  "storage_rack",
  "machine_tool",
  "human_operator",
  "workpiece",
  "workpiece_carrier",
] as const;
export type DeviceType = (typeof deviceTypes)[number];
export type ParamValue = string | number | boolean;
export type Vec3 = [number, number, number];
export interface Transform {
  position: Vec3;
  rotation: Vec3;
  scale: Vec3;
}
export interface ParameterSpec {
  type: "number" | "integer" | "boolean" | "string" | "enum";
  default?: ParamValue;
  required?: boolean;
  min?: number;
  max?: number;
  unit?: string;
  options?: ParamValue[];
  legacy_aliases?: string[];
  description?: string;
  required_when?: { parameter: string; equals: ParamValue };
  mutability?: "stopped_only" | "runtime_setpoint";
}
export interface SignalPort {
  id: string;
  direction: "input" | "output" | "inout";
  valueType: string;
  description: string;
}
export interface Condition {
  id: string;
  label: string;
  source: "parameter" | "observation" | "authorization";
  key: string;
  equals: ParamValue;
}
export interface BehaviorContract {
  id: string;
  label: string;
  kind:
    "action" | "composite" | "service" | "passive" | "observer" | "internal";
  schedulable?: boolean;
  implementationStatus?: "pending_adapter" | "implemented";
  sustainingConditions?: Condition[];
  completionMode?: "continuous" | "observed";
  executorRef: string;
  arguments: Record<string, ParameterSpec>;
  requiredInterfaces: string[];
  preconditions: Condition[];
  completion: string;
  completionChecks: Condition[];
}
export interface DeviceDefinition {
  specId: string;
  revision: string;
  name: string;
  deviceType: DeviceType;
  description: string;
  template: boolean;
  asset: {
    assetId?: string;
    sourceKey?: string;
    rootNode?: string;
    sourceUrl?: string;
    sha256?: string;
    schemaSha256?: string;
    importTransform?: Transform;
  };
  paramsSchema: Record<string, ParameterSpec>;
  typeSpecificContract: Record<string, unknown>;
  /** Historical internal name for signal ports. */
  interfaces: SignalPort[];
  spatialInterfaces?: SpatialInterface[];
  behaviors: BehaviorContract[];
  source?: Record<string, unknown>;
  diagnostics: string[];
}
export interface DeviceInstance {
  instanceId: string;
  specId: string;
  specRevision: string;
  name: string;
  visible: boolean;
  transform: Transform;
  paramOverrides: Record<string, ParamValue>;
  bindings: Record<string, string>;
}
export interface AssetRecord {
  id: string;
  name: string;
  kind: "glb";
  size: number;
}
export interface SpatialConnection {
  id: string;
  a: { instanceId: string; interfaceId: string };
  b: { instanceId: string; interfaceId: string };
}
export interface ProjectDocument {
  scenePackages?: import("./scene-package").ScenePackageInstance[];
  connections?: SpatialConnection[];
  format: "agentic-workbench";
  version: 1;
  id: string;
  name: string;
  revision: number;
  definitions: DeviceDefinition[];
  instances: DeviceInstance[];
  assets: AssetRecord[];
  plc: string;
}
export const typeLabels: Record<DeviceType, string> = {
  agv: "AGV 运输车",
  conveyor: "传送带",
  lift_table: "升降台",
  linear_rail: "直线滑轨",
  material_source_station: "出料口",
  robot_arm: "机械臂",
  rotary_table: "旋转台",
  storage_rack: "仓储柜",
  machine_tool: "加工机床",
  human_operator: "搬运人员",
  workpiece: "物料",
  workpiece_carrier: "物料托盘",
};
