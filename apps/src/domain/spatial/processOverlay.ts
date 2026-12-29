import { Vector3 } from "three";
import type { PointRecord, ProcessPlan } from "@/contracts/jobs";
type V = PointRecord["position_m"];
const finite = (v: V) => v?.length === 3 && v.every(Number.isFinite);
export function overlayData(plan: ProcessPlan) {
  const groups = new Map<string, PointRecord[]>(),
    lookup = new Map<string, PointRecord>();
  for (const p of plan.points) {
    if (
      !finite(p.position_m) ||
      p.frame !== "scene_world_m" ||
      lookup.has(p.id)
    )
      throw Error("无效或重复的工艺点 " + p.id);
    lookup.set(p.id, p);
    const key = p.position_m.map((n) => Math.round(n * 1e5)).join(",");
    const same = groups.get(key) ?? [];
    same.push(p);
    groups.set(key, same);
  }
  const segments = new Set<string>();
  const paths = plan.segments.map((s) => {
    const a = lookup.get(s.from),
      b = lookup.get(s.to);
    if (
      segments.has(s.id) ||
      !a ||
      !b ||
      s.step !== a.step ||
      s.step !== b.step ||
      s.transition !== a.transition ||
      s.transition !== b.transition ||
      s.subject !== a.subject ||
      s.subject !== b.subject
    )
      throw Error("路径段缺少有效的同转移端点 " + s.id);
    segments.add(s.id);
    const path = s.path_m ?? [a.position_m, b.position_m];
    if (path.length < 2 || !path.every(finite)) throw Error("轨迹包含非法坐标");
    if (
      new Vector3(...path[0]).distanceTo(new Vector3(...a.position_m)) >
        0.001 ||
      new Vector3(...path.at(-1)!).distanceTo(new Vector3(...b.position_m)) >
        0.001
    )
      throw Error("轨迹端点与工艺点不一致");
    return { record: s, path };
  });
  return { groups: [...groups.values()], paths };
}
