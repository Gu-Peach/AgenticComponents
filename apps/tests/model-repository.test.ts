import { it, expect, vi } from "vitest";
import { readFileSync } from "node:fs";
import {
  Box3,
  Matrix4,
  Mesh,
  MeshStandardMaterial,
  Quaternion,
  Vector3,
} from "three";
import { normalizeCollapsedNodes } from "../src/renderer/collapsedNodeTransforms";
import { projectRepository } from "../src/services/BrowserProjectRepository";
import { acquireModel } from "../src/services/ModelRepository";
it("shares parsed geometry while isolating instance materials and releasing ownership", async () => {
  const spy = vi
    .spyOn(projectRepository, "getAsset")
    .mockResolvedValue(
      new Blob([
        readFileSync("public/modles/Conveyor_aankws/Conveyor_aankws.glb"),
      ]),
    );
  const [a, b] = await Promise.all([
    acquireModel("isolation-test"),
    acquireModel("isolation-test"),
  ]);
  const find = (root: typeof a.root) => {
    let mesh: Mesh | undefined;
    root.traverse((o) => {
      if (!mesh && o instanceof Mesh) mesh = o;
    });
    return mesh!;
  };
  const ma = find(a.root),
    mb = find(b.root);
  expect(ma.geometry).toBe(mb.geometry);
  expect(ma.material).not.toBe(mb.material);
  const matA = ma.material as MeshStandardMaterial,
    matB = mb.material as MeshStandardMaterial;
  const original = matB.emissive.getHex();
  matA.emissive.setHex(0xff8800);
  expect(matB.emissive.getHex()).toBe(original);
  a.release();
  expect(mb.material).toBe(matB);
  b.release();
  expect(spy).toHaveBeenCalledTimes(1);
  spy.mockRestore();
});

it("loads a legacy GLB with a flattened laser node and finite focus bounds", async () => {
  const triangles = new Float32Array([0, 0, 0, 2, 0, 0, 0, 1, 0]);
  const matrix = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 3, 4, 5, 1];
  const doc = {
    asset: { version: "2.0" },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [{ name: "Laser", matrix, mesh: 0 }],
    meshes: [{ primitives: [{ attributes: { POSITION: 0 } }] }],
    accessors: [
      {
        bufferView: 0,
        componentType: 5126,
        count: 3,
        type: "VEC3",
        min: [0, 0, 0],
        max: [2, 1, 0],
      },
    ],
    bufferViews: [{ buffer: 0, byteLength: triangles.byteLength }],
    buffers: [{ byteLength: triangles.byteLength }],
  };
  const json = Buffer.from(JSON.stringify(doc)),
    jsonLength = Math.ceil(json.length / 4) * 4;
  const bytes = Buffer.alloc(28 + jsonLength + triangles.byteLength);
  bytes.write("glTF");
  bytes.writeUInt32LE(2, 4);
  bytes.writeUInt32LE(bytes.length, 8);
  bytes.writeUInt32LE(jsonLength, 12);
  bytes.write("JSON", 16);
  bytes.fill(32, 20, 20 + jsonLength);
  json.copy(bytes, 20);
  bytes.writeUInt32LE(triangles.byteLength, 20 + jsonLength);
  bytes.write("BIN\0", 24 + jsonLength);
  Buffer.from(triangles.buffer).copy(bytes, 28 + jsonLength);
  const spy = vi
    .spyOn(projectRepository, "getAsset")
    .mockResolvedValue(new Blob([bytes]));
  try {
    const loaded = await acquireModel("legacy-collapsed-axis");
    try {
      const bounds = new Box3().setFromObject(loaded.root);
      expect(bounds.min.toArray()).toEqual([3, 4, 5]);
      expect(bounds.max.toArray()).toEqual([5, 5, 5]);
      const laser = loaded.root.getObjectByName("Laser")!;
      expect(laser.userData.sceneNodeIndex).toBe(0);
      expect(laser.matrix.toArray()).toEqual(matrix);
    } finally {
      loaded.release();
    }
  } finally {
    spy.mockRestore();
  }
});

it("round-trips rotated and fully collapsed transforms without changing ordinary matrices", () => {
  for (const scale of [
    [0, 0, 0],
    [0, -2, 0],
    [2, 0, -3],
    [0, 2, 3],
    [2, 3, 0],
  ]) {
    const input = new Matrix4().compose(
      new Vector3(-1, 2, 5),
      new Quaternion().setFromAxisAngle(new Vector3(1, 2, 3).normalize(), 0.7),
      new Vector3(...scale),
    );
    const node: {
      matrix?: number[];
      translation?: number[];
      rotation?: number[];
      scale?: number[];
    } = { matrix: input.toArray() };
    normalizeCollapsedNodes([node]);
    expect(node.matrix).toBeUndefined();
    const output = new Matrix4().compose(
      new Vector3().fromArray(node.translation!),
      new Quaternion().fromArray(node.rotation!),
      new Vector3().fromArray(node.scale!),
    );
    output.elements.forEach((v, i) =>
      expect(v).toBeCloseTo(input.elements[i], 10),
    );
  }
  const identity = { matrix: new Matrix4().toArray() };
  normalizeCollapsedNodes([identity]);
  expect(identity).toEqual({ matrix: new Matrix4().toArray() });
});
