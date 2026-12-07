import { writeFileSync } from "node:fs";
import { expect, it } from "vitest";
import { Box3, Quaternion, Vector3 } from "three";
import type { BodyPose } from "../../src/contracts/physics";
import { SceneGeometryReader } from "../../src/domain/runtime/SceneGeometryReader";
import { RobotKinematics } from "../../src/runtime/kinematics/RobotKinematics";
import { DampedPoseIK } from "../../src/runtime/kinematics/DampedPoseIK";
import {
  sceneGraspFrames,
  worldGraspFrame,
} from "../../src/domain/runtime/materialGraspFrames";
import { compileSceneRuntime } from "../../src/domain/runtime/compileSceneRuntime";
import { assembleSceneRuntime } from "../../src/runtime/assembly/SceneRuntimeAssembler";
import { sceneFixture } from "./fixtures";
it("assembles one wheel into a single rigid body and parks the real tool before outfeed", async () => {
  const { bundle, bytes, goal } = sceneFixture("S09"),
    c = compileSceneRuntime(bundle, bytes, goal, "validation");
  const { program } = await assembleSceneRuntime("cell", "run", c);
  try {
    program.start();
    let s = program.snapshot();
    const world = () =>
      s.observations.samples["world/state"].value as {
        assembled: boolean;
        toolParked: boolean;
        overlapTicks: number;
        assemblyMass: number;
        operations: unknown[];
        records: {
          behavior: string;
          material: string;
          target: string;
          tick: number;
        }[];
        bodies: Record<string, { pose: BodyPose; assemblyRoot?: string }>;
      };
    const markerNode = bundle.nodes.find((n) => n.name === "Mesh_09Zg")!;
    const marker = new Box3()
      .setFromPoints(
        new SceneGeometryReader(bytes)
          .convexParts([markerNode.index], [0, 0, 0])
          .flat()
          .map((v) => new Vector3(...v)),
      )
      .getCenter(new Vector3());
    expect(
      marker.distanceTo(
        new Vector3(...c.devices.get("C1")!.locations["C1.pick"].position),
      ),
    ).toBeLessThan(1e-5);
    const frames = new Map(
      ["Spacer", "Disc", "Wheel", "Gear"].map((id) => {
        const declared = sceneGraspFrames(c.devices.get(id)!, "process_points");
        expect(Object.keys(declared.points).sort()).toEqual(["grip", "mate"]);
        return [id, declared] as const;
      }),
    );
    const point = (id: string, which: "mate" | "grip") =>
      worldGraspFrame(
        frames.get(id)!,
        which,
        world().bodies[id + "/body"].pose,
        0,
      );
    const captures: {
      material: string;
      tick: number;
      error_m: number;
      axis_error_deg: number;
      tcp: BodyPose;
      point_m: number[];
      joints_rad: number[];
    }[] = [];
    const matches: { material: string; tick: number; error_m: number }[] = [];
    let stop:
      | { tick: number; point_m: number[]; error_m: number; speed_mps: number }
      | undefined;
    let previousRecords = 0;
    while (s.tick < 40000 && program.needsStep()) {
      s = program.step(1 / 60);
      const w = world();
      const robot = s.observations.samples["R1/robot_state"].value as {
        q: number[];
        holding: boolean;
      };
      const material = w.assembled ? "Gear" : "Wheel";
      const step = w.assembled ? "unload_assembly" : "place_wheel";
      if (
        robot.holding &&
        !captures.some((e) => e.material === material) &&
        s.process.activations.some(
          (a) => a.node === step && a.state === "running",
        )
      ) {
        const frame = point(material, "grip"),
          tcp = w.bodies["R1/tool"].pose;
        const axis = new Vector3(
          ...c.robots.get("R1")!.model.tooling.approach_axis_local!,
        ).applyQuaternion(new Quaternion(...tcp.rotation));
        captures.push({
          material,
          tick: s.tick,
          error_m: new Vector3(...tcp.position).distanceTo(frame.contact),
          axis_error_deg:
            (axis.angleTo(frame.outward.negate()) * 180) / Math.PI,
          tcp,
          point_m: frame.contact.toArray(),
          joints_rad: [...robot.q],
        });
      }
      for (const row of w.records.slice(previousRecords)) {
        if (row.target === "C1.pick") {
          const contact = point("Wheel", "mate").contact;
          stop = {
            tick: s.tick,
            point_m: contact.toArray(),
            error_m: contact.distanceTo(marker),
            speed_mps: Math.hypot(...w.bodies["Wheel/body"].pose.velocity),
          };
        }
        if (
          row.target?.startsWith("Bench.") &&
          ["carry_material", "pick_and_place"].includes(row.behavior)
        ) {
          const prev = matches.at(-1);
          const receiver = prev
            ? point(prev.material, "grip").contact
            : new Vector3(
                ...c.devices.get("Bench")!.locations["Bench.spacer"].position,
              );
          matches.push({
            material: row.material,
            tick: s.tick,
            error_m: receiver.distanceTo(point(row.material, "mate").contact),
          });
        }
      }
      previousRecords = w.records.length;
    }
    const w = world();
    expect(
      s.status,
      JSON.stringify({
        tick: s.tick,
        error: s.error,
        steps: s.process.activations.slice(-4),
        receipts: w.records,
        poses: Object.fromEntries(
          Object.entries(w.bodies).map(([id, b]) => [id, b.pose.position]),
        ),
      }),
    ).toBe("succeeded");
    expect(w.assembled && w.toolParked).toBe(true);
    expect(w.overlapTicks).toBeGreaterThan(0);
    expect(w.assemblyMass).toBeCloseTo(3.8);
    expect(w.operations).toHaveLength(1);
    expect(stop).toBeDefined();
    expect(stop!.error_m).toBeLessThan(0.001);
    expect(stop!.speed_mps).toBeLessThan(0.002);
    expect(captures.map((e) => e.material)).toEqual(["Wheel", "Gear"]);
    for (const capture of captures) {
      expect(capture.error_m).toBeLessThan(0.005);
      expect(capture.axis_error_deg).toBeLessThan(0.5);
    }
    expect(matches.map((m) => m.material)).toEqual([
      "Spacer",
      "Disc",
      "Wheel",
      "Gear",
    ]);
    for (const match of matches) expect(match.error_m).toBeLessThan(0.012);
    for (const id of ["Wheel", "Spacer", "Disc", "Gear"])
      expect(w.bodies[id + "/body"].assemblyRoot).toBe("Wheel/body");
    expect(
      w.records
        .filter(
          (r) =>
            r.target?.startsWith("Bench.") && r.behavior !== "process_material",
        )
        .map((r) => r.material),
    ).toEqual(["Spacer", "Disc", "Wheel", "Gear"]);
    expect(w.records.at(-1)?.target).toBe("C2.exit");
    expect(s.process.resources).toEqual({});
    if (process.env.AC_S09_REPORT) {
      const robot = c.robots.get("R1")!,
        fk = new RobotKinematics(robot),
        pick = captures[0];
      const ik = new DampedPoseIK(fk, new Quaternion(...pick.tcp.rotation));
      const alternatives = [
        [2, 0, 0, 0, 0, 0],
        [2, 2, 2, 0, 0, 0],
      ].map((seed) => {
        const solution = ik.solve(new Vector3(...pick.point_m), seed);
        return {
          seed_rad: seed,
          converged: solution.converged,
          position_error_m: solution.error,
          orientation_error_rad: solution.orientationError,
          joints_rad: solution.q,
          elbow_world_m: fk.forward(solution.q).joints[2].pivot.toArray(),
        };
      });
      writeFileSync(
        process.env.AC_S09_REPORT,
        JSON.stringify(
          {
            model_sha256: bundle.model_sha256,
            source_hashes: bundle.source_hashes,
            status: s.status,
            ticks: s.tick,
            green_marker: {
              node: markerNode.name,
              world_m: marker.toArray(),
              stop,
            },
            captures,
            matches,
            pickup_ik: {
              joint_limits: robot.model.urdf.joints.map((j) => j.limit),
              alternatives,
            },
            ...w,
          },
          null,
          2,
        ) + "\n",
      );
    }
  } finally {
    program.dispose();
  }
}, 180000);
it("derives the gear offset from mating points and rejects an unknown point", () => {
  const { bundle, bytes, goal } = sceneFixture("S09");
  const offset = () =>
    compileSceneRuntime(
      bundle,
      bytes,
      goal,
      "validation",
    ).physics.assemblies![0].members.find((m) => m.body === "Gear/body")!
      .position[1];
  const before = offset();
  const gear = bundle.devices.find((d) => d.instance_id === "Gear")!;
  const model = gear.contract.type_specific_contract as {
    process_points: { frames: { mate: { position_m: number[] } } };
  };
  model.process_points.frames.mate.position_m[2] += 0.002;
  expect(offset()).toBeCloseTo(before - 0.002, 6);
  const root = bundle.devices.find((d) => d.instance_id === "Wheel")!;
  const design = root.contract.type_specific_contract as {
    assembly: { members: { material: string; match: { point: string } }[] };
  };
  design.assembly.members.find((m) => m.material === "Gear")!.match.point =
    "missing";
  expect(offset).toThrow(/接口/);
});
