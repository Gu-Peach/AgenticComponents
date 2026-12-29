import type {
  DeviceInstance,
  ProjectDocument,
  SpatialConnection,
} from "@/contracts/device";
import { Quaternion, Vector3 } from "three";
import { projectMountParents } from "./mounts";
import { interfaceWorld, type SnapCandidate } from "./snap";
import { identityTransform, uniformScale } from "./transforms";

type End = SpatialConnection["a"];
const opposed = new Quaternion().setFromAxisAngle(
  new Vector3(0, 1, 0),
  Math.PI,
);
const endpoint = (end: End) =>
  JSON.stringify([end.instanceId, end.interfaceId]);

function world(project: ProjectDocument, end: End) {
  const instance = project.instances.find(
    (i) => i.instanceId === end.instanceId,
  );
  const def =
    instance && project.definitions.find((d) => d.specId === instance.specId);
  if (
    !instance ||
    !def ||
    !uniformScale(instance.transform) ||
    !uniformScale(def.asset.importTransform ?? identityTransform)
  )
    return null;
  return interfaceWorld(instance, def, end.interfaceId);
}

export function connectionIssue(
  project: ProjectDocument,
  link: SpatialConnection,
) {
  const a = world(project, link.a),
    b = world(project, link.b);
  if (!a || !b) return "接口未标定或缩放不一致";
  const p = a.port.capabilities.snap,
    q = b.port.capabilities.snap;
  if (
    link.a.instanceId === link.b.instanceId ||
    !p.accepts.includes(q.role) ||
    !q.accepts.includes(p.role)
  )
    return "接口角色不兼容";
  if (
    a.position.distanceTo(b.position) > 0.005 ||
    a.rotation.angleTo(b.rotation.clone().multiply(opposed)) > Math.acos(0.999)
  )
    return "接口位置或方向不再对齐";
}

export function validateConnections(project: ProjectDocument) {
  const used = new Set<string>();
  for (const link of project.connections ?? []) {
    const issue = connectionIssue(project, link);
    if (issue) throw new Error(link.id + " · " + issue);
    for (const key of [endpoint(link.a), endpoint(link.b)]) {
      if (used.has(key)) throw new Error("接口已被占用");
      used.add(key);
    }
  }
  projectMountParents(project);
}

/** A movement can detach one end of a conveyor without invalidating its other end. */
export function reconcileConnections(
  project: ProjectDocument,
  instance: DeviceInstance,
  snap?: SnapCandidate | null,
) {
  const id = instance.instanceId;
  const next = {
    ...project,
    instances: project.instances.map((i) =>
      i.instanceId === id ? instance : i,
    ),
  };
  const detached: SpatialConnection[] = [];
  const connections = (project.connections ?? []).filter((link) => {
    if (link.a.instanceId !== id && link.b.instanceId !== id) return true;
    if (!connectionIssue(next, link)) return true;
    detached.push(link);
    return false;
  });
  if (snap) {
    const a = { instanceId: id, interfaceId: snap.sourceInterface };
    const b = {
      instanceId: snap.targetInstance,
      interfaceId: snap.targetInterface,
    };
    if (
      !connections.some(
        (c) =>
          [c.a, c.b].some((e) => endpoint(e) === endpoint(a)) &&
          [c.a, c.b].some((e) => endpoint(e) === endpoint(b)),
      )
    )
      connections.push({ id: crypto.randomUUID(), a, b });
  }
  if (project.connections || snap) next.connections = connections;
  validateConnections(next);
  return { project: next, detached };
}

export function describeDetach(links: SpatialConnection[]) {
  return links
    .map(
      ({ a, b }) =>
        a.instanceId +
        "." +
        a.interfaceId +
        " ↔ " +
        b.instanceId +
        "." +
        b.interfaceId,
    )
    .join("、");
}
