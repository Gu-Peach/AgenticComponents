import { describe, expect, it } from "vitest";
import { FloorNavigation, type FloorPoint } from "@/devices/agv/planRoute";
import {
  createTransportJob,
  type TransportRoute,
} from "@/devices/agv/behavior";
import type { WarehouseJob } from "@/runtime/adapters/scene/WarehouseActionAdapter";

describe("AGV transport", () => {
  const floor = {
    regions: [[0, 0, 12, 8] as [number, number, number, number]],
    obstacles: [[5, 2, 7, 6] as [number, number, number, number]],
    grid: 0.2,
  };
  it("changes the route with the obstacle map, preserves the exact endpoints and gives the complete footprint clearance", () => {
    const map = new FloorNavigation(floor),
      from: FloorPoint = [1.13, 4.05],
      to: FloorPoint = [10.68, 4.02];
    expect(map.clear(from, to, 0.5)).toBe(false);
    const path = map.plan(from, to, 0.5);
    expect(path[0]).toEqual(from);
    expect(path.at(-1)).toEqual(to);
    expect(path.length).toBeGreaterThan(2);
    for (let i = 1; i < path.length; i++) {
      for (let t = 0; t <= 100; t++) {
        const x = path[i - 1][0] + ((path[i][0] - path[i - 1][0]) * t) / 100,
          z = path[i - 1][1] + ((path[i][1] - path[i - 1][1]) * t) / 100;
        expect(
          Math.hypot(Math.max(5 - x, 0, x - 7), Math.max(2 - z, 0, z - 6)),
        ).toBeGreaterThanOrEqual(0.49999);
      }
    }
    const open = new FloorNavigation({ ...floor, obstacles: [] });
    expect(open.plan(from, to, 0.5)).toEqual([from, to]);
    const alternate = map.plan(to, [8.94, 4.5], 0.5);
    expect(alternate.at(-1)).toEqual([8.94, 4.5]);
  });
  it("crosses shared area edges and rejects a disconnected or too-narrow corridor before pickup", () => {
    const nav = new FloorNavigation({
      regions: [
        [0, 0, 4, 5],
        [4, 2, 8, 3],
        [8, 0, 12, 5],
      ],
      obstacles: [],
      grid: 0.1,
    });
    expect(nav.plan([2, 2.5], [10, 2.5], 0.3)).toEqual([
      [2, 2.5],
      [10, 2.5],
    ]);
    let pickups = 0;
    const source: FloorPoint = [2, 2.5],
      target: FloorPoint = [10, 2.5];
    const noTransfer = () => {
      pickups++;
      throw new Error("unexpected pickup");
    };
    expect(() =>
      createTransportJob(
        nav,
        { position: () => [1, 1], hold() {}, stopped: () => true, moveTo() {} },
        1,
        {
          group: "G",
          source,
          target,
          emptyRadius: 0.3,
          loadedRadius: 0.6,
          pickup: noTransfer,
          dropoff: noTransfer,
          holdsGroup: () => false,
          delivered: () => false,
        },
        () => {},
      ),
    ).toThrow("AGV_NO_ROUTE");
    expect(pickups).toBe(0);
    expect(() => nav.plan([-0.1, 1], source, 0.3)).toThrow(
      "AGV_ENDPOINT_BLOCKED",
    );
  });
  it.each([false, true])(
    "confirms the full delivery or retains custody on a loaded stop (stop=%s)",
    (cancel) => {
      let p: FloorPoint = [1, 1],
        holding = false,
        delivered = false,
        pickups = 0,
        drops = 0,
        stopped = true;
      const source: FloorPoint = [2, 4],
        target: FloorPoint = [10, 4],
        routes: TransportRoute[] = [];
      const at = (q: FloorPoint) => Math.hypot(p[0] - q[0], p[1] - q[1]) < 1e-5;
      const exchange = (pick: boolean): WarehouseJob => {
        let done = false;
        return {
          begin() {
            expect(at(pick ? source : target)).toBe(true);
            expect(stopped).toBe(true);
          },
          before() {},
          after() {
            if (pick) {
              pickups++;
              holding = true;
            } else {
              drops++;
              holding = false;
              delivered = true;
            }
            done = true;
          },
          cancel() {},
          stopped: () => true,
          complete: () => done,
        };
      };
      const job = createTransportJob(
        new FloorNavigation(floor),
        {
          position: () => p,
          moveTo(next) {
            p = next;
            stopped = false;
          },
          hold() {
            stopped = true;
          },
          stopped: () => stopped,
        },
        1,
        {
          group: "G",
          source,
          target,
          emptyRadius: 0.35,
          loadedRadius: 0.55,
          pickup: () => exchange(true),
          dropoff: () => exchange(false),
          holdsGroup: () => holding,
          delivered: () => delivered,
        },
        (r) => routes.push(r),
      );
      job.begin();
      for (let t = 1; t < 3000 && !job.complete(); t++) {
        job.before(1 / 60);
        job.after(t);
        if (cancel && holding && p[0] > 3) {
          job.cancel();
          break;
        }
      }
      expect(routes).toHaveLength(1);
      expect(pickups).toBe(1);
      if (cancel) {
        const here = [...p];
        job.before(1 / 60);
        job.after(4000);
        expect(p).toEqual(here);
        expect(holding).toBe(true);
        expect(drops).toBe(0);
        expect(job.stopped()).toBe(true);
        expect(job.complete()).toBe(false);
      } else {
        expect(job.complete()).toBe(true);
        expect(drops).toBe(1);
        expect(delivered).toBe(true);
      }
    },
  );
});
