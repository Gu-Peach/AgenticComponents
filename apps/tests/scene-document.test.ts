import { expect, it } from "vitest";
import { createEmptyProject } from "@/domain/catalog";
import {
  readSceneDocument,
  sceneMeta,
  makeSceneDocument,
} from "@/contracts/scene-document";

it("restores an unprogrammed scene and preserves planning metadata and the legacy project", async () => {
  const p = createEmptyProject(),
    doc = makeSceneDocument(p, {
      ...sceneMeta(p),
      slots: [{ id: "slot1" }],
      initial: { carrier: "P1" },
    });
  expect(await readSceneDocument(JSON.parse(JSON.stringify(doc)))).toEqual(doc);
  expect((await readSceneDocument(p)).project).toEqual(p);
  await expect(
    readSceneDocument({
      ...doc,
      coordinate_system: { ...doc.coordinate_system, length_unit: "mm" },
    }),
  ).rejects.toThrow();
  await expect(readSceneDocument({ ...doc, revision: -1 })).rejects.toThrow();
});
