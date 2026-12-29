import { expect, it } from "vitest";
import { overlayData } from "@/domain/spatial/processOverlay";
import type { PointRecord, ProcessPlan, PathSegment } from "@/contracts/jobs";
function point(id: string, x: number, branch = "a"): PointRecord {
  return {
    id,
    step: "s" + branch,
    transition: "t" + branch,
    actor: "belt",
    label: "C1",
    subject: "tray",
    position_m: [x, 0.1, 0.4],
    reference: id,
    frame: "scene_world_m",
    origin: "port",
    role: "source",
  };
}
const edge: PathSegment = {
  id: "link",
  step: "sa",
  transition: "ta",
  subject: "tray",
  from: "p1",
  to: "p2",
  kind: "loaded",
  path_m: [
    [0, 0.1, 0.4],
    [0.3, 0.4, 0.6],
    [1, 0.1, 0.4],
  ],
};
function plan(): ProcessPlan {
  return {
    geometry_feasible: true,
    candidate_sha256: "",
    bindings: {},
    checks: [],
    points: [point("p1", 0), point("p2", 1), point("p3", 1, "b")],
    segments: [edge],
  };
}

it("retains every logical point at coincident coordinates, including the branch identity and the bend", () => {
  const data = overlayData(plan());
  expect(data.groups.map((group) => group.map((p) => p.id))).toEqual([
    ["p1"],
    ["p2", "p3"],
  ]);
  expect(data.paths).toEqual([{ record: edge, path: edge.path_m }]);
});
it("refuses a cross-branch segment, a different load, duplicate IDs and stale coordinates beyond 1 mm", () => {
  for (const substitute of [
    { to: "p3" },
    { from: "p3" },
    { step: "sb" },
    { subject: "wrong" },
    {
      path_m: [
        [0, 0.1, 0.4],
        [1.002, 0.1, 0.4],
      ] as PathSegment["path_m"],
    },
  ]) {
    expect(() =>
      overlayData({ ...plan(), segments: [{ ...edge, ...substitute }] }),
    ).toThrow();
  }
  expect(() => overlayData({ ...plan(), segments: [edge, edge] })).toThrow();
  expect(() =>
    overlayData({ ...plan(), points: [point("p1", 0), point("p1", 1)] }),
  ).toThrow();
});
