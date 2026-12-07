import { Vector3 } from "three";
import type { Vec3, BodyPose } from "@/contracts/physics";
import type { CompiledRobotScene } from "@/contracts/robot";
import { RobotKinematics } from "@/runtime/kinematics/RobotKinematics";
import { JointTrajectory } from "@/runtime/mechanisms/JointTrajectory";
import type { WarehouseJob } from "@/runtime/adapters/scene/WarehouseActionAdapter";

export type Frame = { p: Vec3; yaw: number };
export const frame = (p: Vec3, yaw = 0): Frame => ({ p, yaw });
export const sum = (a: Vec3, b: Vec3): Vec3 => [
  a[0] + b[0],
  a[1] + b[1],
  a[2] + b[2],
];
export const delta = (a: Vec3, b: Vec3): Vec3 => [
  a[0] - b[0],
  a[1] - b[1],
  a[2] - b[2],
];
export const gap = (a: Vec3, b: Vec3) => Math.hypot(...delta(a, b));
export const rotate = (p: Vec3, a: number): Vec3 => [
  p[0] * Math.cos(a) + p[2] * Math.sin(a),
  p[1],
  p[2] * Math.cos(a) - p[0] * Math.sin(a),
];
export const angle = (x: number) => Math.atan2(Math.sin(x), Math.cos(x));
export const compose = (a: Frame, b: Frame): Frame =>
  frame(sum(a.p, rotate(b.p, a.yaw)), a.yaw + b.yaw);
export const pose = (f: Frame): BodyPose => ({
  position: f.p,
  rotation: [0, Math.sin(f.yaw / 2), 0, Math.cos(f.yaw / 2)],
  velocity: [0, 0, 0],
});

/** Rigid attachments are specified relative to the measured frame at handoff. */
export class PackagingLoads {
  readonly frames = new Map<string, Frame>();
  readonly parents = new Map<string, string>();
  set(id: string, f: Frame) {
    if (this.parents.has(id)) throw Error("移动前须交接载荷 " + id);
    this.frames.set(id, f);
  }
  read(id: string): Frame {
    const f = this.frames.get(id);
    if (!f) throw Error("未到料 " + id);
    const p = this.parents.get(id);
    return p ? compose(this.read(p), f) : f;
  }
  release(id: string) {
    const f = this.read(id);
    this.parents.delete(id);
    this.set(id, f);
  }
  bind(id: string, parent: string) {
    if (id === parent || this.parents.has(id))
      throw Error("重复载荷绑定 " + id);
    const a = this.read(parent),
      b = this.read(id);
    this.frames.set(id, frame(rotate(delta(b.p, a.p), -a.yaw), b.yaw - a.yaw));
    this.parents.set(id, parent);
  }
  remove(id: string) {
    this.parents.delete(id);
    this.frames.delete(id);
  }
}
export interface Segment {
  start(): void;
  step(dt: number): boolean;
}
export function sequence(
  parts: Segment[],
  finish: () => void = () => {},
): WarehouseJob {
  let i = 0,
    cancelled = false;
  return {
    begin() {
      parts[0]?.start();
    },
    before(dt) {
      if (cancelled || i >= parts.length) return;
      if (parts[i].step(dt)) {
        i++;
        if (i === parts.length) finish();
        else parts[i].start();
      }
    },
    after() {},
    complete: () => !cancelled && i === parts.length,
    cancel() {
      cancelled = true;
    },
    stopped: () => cancelled || i === parts.length,
  };
}
export function apply(fn: () => void): Segment {
  return {
    start() {},
    step() {
      fn();
      return true;
    },
  };
}
export function travel(
  loads: PackagingLoads,
  id: string,
  to: () => Frame,
  speed: number,
  spin?: number,
): Segment {
  let start: Frame,
    end: Frame,
    dy = 0,
    time = 0,
    total = 0;
  return {
    start() {
      start = loads.read(id);
      end = to();
      dy = spin ?? angle(end.yaw - start.yaw);
      time = 0;
      total = Math.max(gap(start.p, end.p) / speed, Math.abs(dy) / 3, 0.016);
    },
    step(dt) {
      time = Math.min(time + dt, total);
      const t = time / total;
      loads.set(
        id,
        frame(
          sum(start.p, delta(end.p, start.p).map((d) => d * t) as Vec3),
          start.yaw + t * dy,
        ),
      );
      return time === total;
    },
  };
}
/** FANUC palletizer: yaw, two planar links, and a levelling wrist. Check every target using the GLB flange FK. */
export class PackagingArm {
  readonly fk: RobotKinematics;
  readonly rest: ReturnType<RobotKinematics["forward"]>;
  q = [0, 0, 0, 0, 0, 0];
  constructor(readonly model: CompiledRobotScene) {
    this.fk = new RobotKinematics(model);
    this.rest = this.fk.forward(this.q);
  }
  get tcp() {
    return this.fk.forward(this.q).tcp;
  }
  private solve(target: Vec3) {
    const [base, shoulder, elbow, wrist] = this.rest.joints.map((j) => j.pivot);
    const radial = shoulder.clone().sub(base).setY(0).normalize(),
      toward = new Vector3(...target).sub(base).setY(0);
    const yaw = Math.atan2(
      radial.z * toward.x - radial.x * toward.z,
      radial.dot(toward),
    );
    const lower = elbow.clone().sub(shoulder),
      upper = wrist.clone().sub(elbow),
      tool = new Vector3(...this.rest.tcp.position).sub(wrist);
    const r =
        toward.length() -
        shoulder.clone().sub(base).dot(radial) -
        tool.dot(radial),
      h = target[1] - shoulder.y - tool.y;
    const span = Math.hypot(r, h),
      a = lower.length(),
      b = upper.length(),
      cos = (a * a + span * span - b * b) / (2 * a * span);
    if (Math.abs(cos) > 1.000001)
      throw Error("装载点超出机械臂工作空间 " + target.join(","));
    const bend = Math.acos(Math.max(-1, Math.min(1, cos)));
    for (const sign of [1, -1]) {
      const first = Math.atan2(h, r) + sign * bend,
        second = Math.atan2(h - a * Math.sin(first), r - a * Math.cos(first));
      const q2 = Math.atan2(lower.y, lower.dot(radial)) - first,
        q3 = Math.atan2(upper.y, upper.dot(radial)) - second - q2;
      const q = [yaw, q2, q3, -q2 - q3, yaw, 0];
      for (const j of [0, 4]) q[j] = this.q[j] + angle(q[j] - this.q[j]);
      if (gap(this.fk.forward(q).tcp.position, target) < 0.004) return q;
    }
    throw Error("装载 TCP 定位失败 " + target.join(","));
  }
  move(target: () => Vec3, update: (p: Vec3) => void): Segment {
    let path: JointTrajectory;
    return {
      start: () => {
        const q = this.solve(target());
        path = new JointTrajectory(
          this.q,
          q,
          this.model.speed,
          this.model.acceleration,
        );
      },
      step: (dt) => {
        this.q = path.step(dt).q;
        update(this.tcp.position);
        return path.done;
      },
    };
  }
}
