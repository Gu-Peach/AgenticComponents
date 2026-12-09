import { readFileSync } from "node:fs";
import { expect, it } from "vitest";
import { normalizeDeviceSpec } from "../src/domain/normalizeDeviceSpec";

const catalog = JSON.parse(
  readFileSync("public/modles/scene-models.json", "utf8"),
);
const defaults: Record<string, string> = catalog.defaultTemplates;
const readDefault = (url: string) =>
  JSON.parse(readFileSync(`public${url}`, "utf8"));

it.each(Object.entries(defaults))(
  "imports the %s logical contract as an unbound type template",
  (kind, url) => {
    const raw = readDefault(url);
    const def = normalizeDeviceSpec(raw);
    expect(def.deviceType).toBe(kind);
    expect(def.template).toBe(true);
    expect(def.spatialInterfaces).toEqual([]);
    expect(def.typeSpecificContract).toEqual({});
    expect(def.paramsSchema).toMatchObject(raw.params_schema);
    expect(def.behaviors).toHaveLength(raw.transport_behaviors.length);
    expect(def.interfaces).toHaveLength(raw.signal_ports.length);
  },
);

it("still requires a conveying surface for a conveyor bound to a real model", () => {
  const raw = readDefault(defaults.conveyor);
  raw.asset.model_key = "flat-belt-1500x626.glb";
  expect(() => normalizeDeviceSpec(raw)).toThrow();
});
