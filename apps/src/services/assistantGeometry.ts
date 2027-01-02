import { Vector3, Quaternion } from "three";
import { z } from "zod";
import type { SceneBundle } from "@/contracts/scene-package";

const vec = z.tuple([z.number(), z.number(), z.number()]);
const carrier = z.object({
  geometry: z.object({
    world_rotation: z.tuple([z.number(), z.number(), z.number(), z.number()]),
  }),
  prefab: z.object({
    slots: z.array(
      z.object({
        appearance: z.object({ semantic_category: z.string() }),
        carrier_relative_position_m: vec,
      }),
    ),
  }),
});
const locations = z.record(
  z.string(),
  z.object({ position: vec }).passthrough(),
);
/** Project loaded slots onto the measured station frame. Only applies when
 * two interchangeable takeaways are delegated to the assistant. */
export function pairing(bundle: SceneBundle | undefined, exits: string[]) {
  const station = bundle?.sorting_station;
  if (!bundle || !station || exits.length !== 2) return;
  const c = carrier.safeParse(
    bundle.devices.find((d) => d.instance_id === station.carrier_template),
  );
  if (!c.success) return;
  const rotation = new Quaternion(
      ...c.data.geometry.world_rotation,
    ).normalize(),
    center = new Vector3(...station.position_m);
  const targets: Vector3[] = [];
  for (const ref of exits) {
    const id = ref.split(".")[0];
    const loc = locations.safeParse(
      bundle.devices.find((d) => d.instance_id === id)?.locations,
    );
    const entry = loc.success && loc.data[id + ".entry"];
    if (!entry) return;
    targets.push(new Vector3(...entry.position));
  }
  const means = ["A", "B"].map((cat) => {
    const slots = c.data.prefab.slots.filter(
      (s) => s.appearance.semantic_category === cat,
    );
    if (!slots.length) return;
    return slots
      .reduce(
        (v, s) =>
          v.add(
            new Vector3(...s.carrier_relative_position_m).applyQuaternion(
              rotation,
            ),
          ),
        new Vector3(),
      )
      .divideScalar(slots.length)
      .add(center);
  });
  const [a, b] = means;
  if (!a || !b) return;
  const cost = (i: number) =>
    a.distanceTo(targets[i]) + b.distanceTo(targets[1 - i]);
  if (Math.abs(cost(0) - cost(1)) < 0.001) return;
  const index = cost(0) < cost(1) ? 0 : 1;
  return {
    a: exits[index].split(".")[0],
    b: exits[1 - index].split(".")[0],
    nearM: Number(cost(index).toFixed(4)),
    crossM: Number(cost(1 - index).toFixed(4)),
  };
}
