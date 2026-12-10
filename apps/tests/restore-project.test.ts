import { expect, it } from "vitest";
import { instantiate } from "../src/domain/catalog";
import { restoreProject } from "../src/domain/restoreProject";
import { parseProject } from "../src/validation/contracts";
import { legacyWorkcell } from "./fixtures/projects";
import earlyProfiles from "./fixtures/legacy-workcell-early-profiles.json";

it("retires the untouched legacy layout and PLC once, including unused seed definitions", async () => {
  const old = legacyWorkcell();
  old.instances.pop();
  const restored = await restoreProject(old);
  expect(restored).toMatchObject({
    id: old.id,
    name: "未命名项目",
    revision: old.revision + 1,
    instances: [],
    definitions: [],
    assets: [],
    plc: "",
  });
  expect(await restoreProject(restored)).toEqual(restored);
  const renamed = { ...restored, name: old.name };
  expect(await restoreProject(renamed)).toEqual(renamed);
});

it("preserves edits, reused definitions, real models and a PLC-referenced device", async () => {
  const old = legacyWorkcell();
  old.name = "自定义搬运线";
  const [belt, lift, source, arm, table, rack] = old.instances;
  belt.paramOverrides = { capacity: 6 };
  lift.transform.position[0] += 1;
  source.bindings = { execute: "Feed" };
  const armDef = old.definitions.find((d) => d.specId === arm.specId)!;
  armDef.asset = { assetId: "custom-arm" };
  old.assets.push({
    id: "custom-arm",
    name: "arm.glb",
    kind: "glb",
    size: 128,
  });
  const extraRack = instantiate(
    old.definitions.find((d) => d.specId === rack.specId)!,
    8,
  );
  old.plc = `PROGRAM Main\n(* ${table.instanceId} *)\nEND_PROGRAM`;
  // Even an unused definition with a custom contract is authored content.
  const custom = old.definitions.at(-1)!;
  custom.description += " 用于备用工位";
  old.instances = old.instances.filter((i) => i.specId !== custom.specId);
  old.instances.push(extraRack);

  const result = await restoreProject(old);
  expect(result.name).toBe(old.name);
  expect(result.plc).toBe(old.plc);
  expect(result.assets).toEqual(old.assets);
  expect(result.instances).toEqual([belt, lift, source, arm, table, extraRack]);
  expect(result.definitions.map((d) => d.specId)).toEqual([
    belt.specId,
    lift.specId,
    source.specId,
    arm.specId,
    table.specId,
    rack.specId,
    custom.specId,
  ]);
  expect(parseProject(result)).toEqual(result);
});

it("leaves another project with the same display name intact", async () => {
  const project = legacyWorkcell();
  project.id = "user-project";
  expect(await restoreProject(project)).toEqual(project);
});

it("cleans the original belt and arm profiles as well as a previously migrated arm-only save", async () => {
  // Profiles from 4b3e383; the same arm also shipped in 5e6044b and e480683.
  const old = legacyWorkcell();
  for (const [id, fields] of Object.entries(earlyProfiles))
    Object.assign(
      old.definitions.find((d) => d.specId === id)!,
      fields,
    );
  expect((await restoreProject(old)).instances).toEqual([]);
  old.name = "未命名项目";
  old.plc = "";
  old.definitions = old.definitions.filter(
    (d) => d.specId === "template.robot_arm",
  );
  old.instances = old.instances.filter(
    (i) => i.instanceId === "demo-robot_arm",
  );
  const cleaned = await restoreProject(old);
  expect(cleaned).toMatchObject({ instances: [], definitions: [] });
  expect(await restoreProject(cleaned)).toEqual(cleaned);
  old.definitions[0].asset = { assetId: "my-arm" };
  old.assets.push({ id: "my-arm", name: "my-arm.glb", kind: "glb", size: 128 });
  expect((await restoreProject(old)).instances).toEqual(old.instances);
});
