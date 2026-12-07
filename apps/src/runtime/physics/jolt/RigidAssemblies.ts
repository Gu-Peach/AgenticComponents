import { Quaternion, Vector3 } from "three";
import type Jolt from "jolt-physics";
import type initJolt from "jolt-physics";
import type { AssemblyDefinition, BodyPose } from "@/contracts/physics";
import type { BodyRegistry } from "./BodyRegistry";
type Module = Awaited<ReturnType<typeof initJolt>>;

/** The assembly root retains its Jolt body ID and model origin. Child bodies
 * leave the world; rendering and identity queries follow their root-local frames. */
export class RigidAssemblies {
  private readonly definitions = new Map<string, AssemblyDefinition>();
  private readonly owners = new Map<string, string>();
  private readonly automatic = new Set<string>();
  private readonly poses = new Map<
    string,
    AssemblyDefinition["members"][number]
  >();

  constructor(
    private J: Module,
    private bi: Jolt.BodyInterface,
    private registry: BodyRegistry,
    definitions: AssemblyDefinition[],
    private pose: (id: string) => BodyPose,
    private constrained: (id: string) => boolean,
  ) {
    const claimed = new Set<string>();
    for (const d of definitions) {
      if (
        !d.members.length ||
        !(d.positionTolerance > 0) ||
        !(d.angleTolerance > 0) ||
        !Number.isFinite(d.positionTolerance + d.angleTolerance)
      )
        throw new Error("Invalid assembly fit tolerance");
      for (const member of d.members) {
        if (
          !member.position.every(Number.isFinite) ||
          Math.abs(Math.hypot(...member.rotation) - 1) > 1e-5 ||
          !member.rotation.every(Number.isFinite)
        )
          throw new Error("Invalid assembly mating pose");
      }
      for (const id of [d.root, ...d.members.map((m) => m.body)]) {
        const body = registry.get(id).definition;
        if (
          claimed.has(id) ||
          body.role !== "material" ||
          body.motionType !== "dynamic"
        )
          throw new Error("Invalid assembly member: " + id);
        claimed.add(id);
      }
      this.definitions.set(d.root, d);
      if (d.trigger === "on_alignment") this.automatic.add(d.root);
    }
  }
  root(id: string) {
    return this.owners.get(id);
  }
  afterStep() {
    for (const id of this.automatic) this.snap(id, true);
  }
  mass(id: string) {
    const root = this.root(id) ?? id;
    const entry = this.registry.get(root);
    return entry.definition.motionType === "dynamic"
      ? 1 / entry.body.GetMotionProperties().GetInverseMass()
      : 0;
  }
  memberPose(id: string, rootPose: BodyPose): BodyPose {
    const part = this.poses.get(id)!;
    const rotation = new Quaternion(...rootPose.rotation);
    const position = new Vector3(...part.position)
      .applyQuaternion(rotation)
      .add(new Vector3(...rootPose.position));
    const native = this.registry.get(this.root(id)!).body;
    const point = new this.J.RVec3(...position.toArray());
    try {
      const velocity = this.bi.GetPointVelocity(native.GetID(), point);
      try {
        return {
          position: position.toArray(),
          rotation: rotation
            .multiply(new Quaternion(...part.rotation))
            .toArray(),
          velocity: [velocity.GetX(), velocity.GetY(), velocity.GetZ()],
          angularVelocity: rootPose.angularVelocity,
        };
      } finally {
        this.J.destroy(velocity);
      }
    } finally {
      this.J.destroy(point);
    }
  }
  snap(id: string, ifReady = false, memberId?: string) {
    const d = this.definitions.get(id);
    if (!d) throw new Error("物料未声明装配属性：" + id);
    if (memberId && !d.members.some((m) => m.body === memberId))
      throw new Error("物料不属于此总成：" + memberId);
    const additions = d.members.filter(
      (m) => !this.owners.has(m.body) && (!memberId || m.body === memberId),
    );
    if (!additions.length) return;
    const root = this.registry.get(id),
      ids = [id, ...additions.map((m) => m.body)];
    for (const name of ids) {
      const p = this.registry.get(name).active ? this.pose(name) : undefined;
      if (
        !p ||
        this.constrained(name) ||
        Math.hypot(...p.velocity) > 0.035 ||
        Math.hypot(...(p.angularVelocity ?? [0, 0, 0])) > 0.12
      ) {
        if (ifReady) return;
        throw new Error("装配前物料须释放且停稳：" + name);
      }
    }
    const p = this.pose(id),
      inv = new Quaternion(...p.rotation).invert();
    for (const member of additions) {
      const q = this.pose(member.body);
      const rel = new Vector3(...q.position)
        .sub(new Vector3(...p.position))
        .applyQuaternion(inv);
      if (
        rel.distanceTo(new Vector3(...member.position)) > d.positionTolerance ||
        inv
          .clone()
          .multiply(new Quaternion(...q.rotation))
          .angleTo(new Quaternion(...member.rotation)) > d.angleTolerance
      ) {
        if (ifReady) return;
        throw new Error("装配接口尚未对齐：" + member.body);
      }
    }
    const compound = new this.J.StaticCompoundShapeSettings();
    try {
      const frames = [
        {
          body: id,
          position: [0, 0, 0] as const,
          rotation: [0, 0, 0, 1] as const,
        },
        ...additions,
      ];
      for (const [i, frame] of frames.entries()) {
        const [x, y, z] = frame.position,
          [qx, qy, qz, qw] = frame.rotation;
        const pos = new this.J.Vec3(x, y, z),
          rot = new this.J.Quat(qx, qy, qz, qw);
        try {
          compound.AddShapeShape(
            pos,
            rot,
            this.registry.get(frame.body).body.GetShape(),
            i,
          );
        } finally {
          this.J.destroy(rot);
          this.J.destroy(pos);
        }
      }
      const result = compound.Create();
      try {
        if (result.HasError())
          throw new Error("装配碰撞形状无效：" + result.GetError().c_str());
        // Each constituent shape has its declared mass density. Jolt derives
        // the mass, centre of mass and inertia tensor from the compound shape.
        this.bi.SetShape(
          root.body.GetID(),
          result.Get(),
          true,
          this.J.EActivation_Activate,
        );
        for (const m of additions) {
          const child = this.registry.get(m.body);
          this.bi.RemoveBody(child.body.GetID());
          child.active = false;
          this.owners.set(m.body, id);
          this.poses.set(m.body, m);
        }
        this.owners.set(id, id);
        if (d.members.every((m) => this.owners.has(m.body)))
          this.automatic.delete(id);
      } finally {
        this.J.destroy(result);
      }
    } finally {
      this.J.destroy(compound);
    }
  }
}
