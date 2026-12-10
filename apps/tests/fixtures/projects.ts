import { readFileSync } from "node:fs";
import { createEmptyProject, instantiate } from "../../src/domain/catalog";
import { normalizeDeviceSpec } from "../../src/domain/normalizeDeviceSpec";
import { parseProject } from "../../src/validation/contracts";

export function legacyWorkcell() {
  return parseProject(
    JSON.parse(readFileSync("tests/fixtures/legacy-workcell.json", "utf8")),
  );
}

export function projectWithConveyor() {
  const project = createEmptyProject();
  const conveyor = normalizeDeviceSpec(
    JSON.parse(
      readFileSync("public/modles/conveyor/default-template.json", "utf8"),
    ),
  );
  project.definitions.push(conveyor);
  project.instances.push(instantiate(conveyor, 0));
  return project;
}
