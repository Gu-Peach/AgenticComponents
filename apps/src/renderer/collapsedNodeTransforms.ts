import { Matrix4, Quaternion, Vector3 } from "three";

type GltfNode = {
  matrix?: number[];
  translation?: number[];
  rotation?: number[];
  scale?: number[];
};

/** Preserve zero scale (used for hidden lamps and effects) without asking
 * Matrix4.decompose to normalize a zero-length basis vector. */
export function normalizeCollapsedNodes(nodes: GltfNode[]) {
  for (const node of nodes) {
    const m = node.matrix;
    if (!m || m.length !== 16 || !m.every(Number.isFinite)) continue;
    const axes = [0, 4, 8].map((i) => new Vector3(m[i], m[i + 1], m[i + 2]));
    const scales = axes.map((axis) => axis.length());
    if (!scales.includes(0)) continue;
    const surviving = [0, 1, 2].filter((i) => scales[i] > 0);
    for (const i of surviving) axes[i].divideScalar(scales[i]);
    if (
      surviving.length === 2 &&
      Math.abs(axes[surviving[0]].dot(axes[surviving[1]])) > 1e-6
    ) {
      throw new Error("GLB 节点包含无法分解的剪切与零缩放变换");
    }
    if (surviving.length === 0) {
      axes[0].set(1, 0, 0);
      axes[1].set(0, 1, 0);
      axes[2].set(0, 0, 1);
    } else {
      if (surviving.length === 1) {
        const i = surviving[0],
          next = (i + 1) % 3;
        const helper =
          Math.abs(axes[i].y) < 0.8
            ? new Vector3(0, 1, 0)
            : new Vector3(1, 0, 0);
        axes[next]
          .copy(helper)
          .addScaledVector(axes[i], -helper.dot(axes[i]))
          .normalize();
      }
      const missing = axes.findIndex((axis) => axis.lengthSq() === 0);
      axes[missing]
        .crossVectors(axes[(missing + 1) % 3], axes[(missing + 2) % 3])
        .normalize();
    }
    node.translation = m.slice(12, 15);
    node.rotation = new Quaternion()
      .setFromRotationMatrix(new Matrix4().makeBasis(axes[0], axes[1], axes[2]))
      .normalize()
      .toArray();
    node.scale = scales;
    delete node.matrix;
  }
}
