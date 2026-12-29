import { expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { Quaternion, Vector3 } from "three";
import { scenePorts } from "@/domain/spatial/scenePorts";
import type { ScenePackageInstance } from "@/contracts/scene-package";

it("attaches the S01 C1 port to its calibrated endpoint in the GLB frame", () => {
  const bundle: ScenePackageInstance["bundle"] = JSON.parse(
    readFileSync("public/scene/S01/.generated/scene.bundle.json", "utf8"),
  );
  const conveyor = bundle.devices.find((row) => row.instance_id === "C1")!;
  const ports = scenePorts(conveyor);
  expect(ports.map((p) => p.id)).toEqual([
    "end_negative_x",
    "end_positive_x",
    "mount_base",
  ]);
  const geo = conveyor.geometry as {
    world_position: number[];
    world_rotation: number[];
  };
  const xyz = new Vector3(...ports[1].position)
    .applyQuaternion(new Quaternion().fromArray(geo.world_rotation))
    .add(new Vector3().fromArray(geo.world_position));
  expect(
    xyz.distanceTo(new Vector3(0.6680775, 0.19988948, -1.19671127)),
  ).toBeLessThan(1e-6);
  expect(scenePorts({ ...conveyor, locations: {} }).map((p) => p.id)).toEqual([
    "mount_base",
  ]);
  expect(
    scenePorts({
      ...conveyor,
      node_binding: { ...conveyor.node_binding, status: "prototype" },
    }),
  ).toEqual([]);
});
