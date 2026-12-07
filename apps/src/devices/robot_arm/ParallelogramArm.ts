import { Quaternion, Vector3 } from "three";
import { HandoffArm } from "./behavior";

/** A four-axis palletizer. J2 and J3 each have a counter-rotating linkage that
 * keeps the load horizontal. Derive the planar arm lengths from the model's FK. */
export class ParallelogramArm extends HandoffArm {
  override solve(
    position: Vector3,
    rotation: Quaternion,
    seed = this.q,
  ): number[] | undefined {
    const rest = this.fk.forward([0, 0, 0, 0, 0, 0]);
    const [base, shoulder, balance, elbow, level] = rest.joints.map(
      (j) => j.pivot,
    );
    const radial = shoulder.clone().sub(base).setY(0).normalize();
    const toTarget = position.clone().sub(base).setY(0),
      direction = toTarget.clone().normalize();
    const lower = balance.clone().sub(shoulder),
      upper = level.clone().sub(elbow);
    const tcp = new Vector3(...rest.tcp.position);
    const reach =
      toTarget.length() -
      shoulder.clone().sub(base).dot(radial) -
      tcp.clone().sub(level).dot(radial);
    const height =
      position.y - shoulder.y - (elbow.y - balance.y) - (tcp.y - level.y);
    const span = Math.hypot(reach, height),
      a = lower.length(),
      b = upper.length();
    if (span < 1e-6 || span > a + b + 1e-6 || span < Math.abs(a - b) - 1e-6)
      return;
    const yaw = Math.atan2(
      radial.z * direction.x - radial.x * direction.z,
      radial.dot(direction),
    );
    const bend = Math.acos(
      Math.max(-1, Math.min(1, (a * a + span * span - b * b) / (2 * a * span))),
    );
    const rotationDelta = rotation
      .clone()
      .multiply(new Quaternion(...rest.tcp.rotation).invert());
    const x = new Vector3(1, 0, 0).applyQuaternion(rotationDelta);
    const wrist = Math.atan2(-x.z, x.x) - yaw;
    let best: number[] | undefined,
      score = Infinity;
    for (const sign of [1, -1]) {
      const first = Math.atan2(height, reach) + sign * bend;
      const second = Math.atan2(
        height - a * Math.sin(first),
        reach - a * Math.cos(first),
      );
      const q2 = Math.atan2(lower.y, lower.dot(radial)) - first;
      const q3 = Math.atan2(upper.y, upper.dot(radial)) - second;
      const q = [yaw, q2, -q2, q3, -q3, wrist];
      for (const j of [0, 5])
        q[j] += 2 * Math.PI * Math.round((seed[j] - q[j]) / (2 * Math.PI));
      if (
        q.some((angle, i) => {
          const limit = this.scene.model.urdf.joints[i].limit;
          return limit && (angle < limit.lower || angle > limit.upper);
        })
      )
        continue;
      const solved = this.fk.forward(q).tcp;
      if (
        new Vector3(...solved.position).distanceTo(position) > 0.004 ||
        new Quaternion(...solved.rotation).angleTo(rotation) > 0.035
      )
        continue;
      const change = q.reduce((sum, v, i) => sum + (v - seed[i]) ** 2, 0);
      if (change < score) {
        best = q;
        score = change;
      }
    }
    return best;
  }
}
