/** 直接使用工作台的可行域、A* 和折线简化。只读标准输入，无场景分派。 */
import { readFileSync } from "node:fs";
import { FloorNavigation } from "../../../../../../apps/src/devices/agv/planRoute.ts";

const { map, requests, limit } = JSON.parse(readFileSync(0, "utf8"));
const planner = new FloorNavigation(map);
let remaining = limit;
const results = [];
for (const { from, to, radius, verifyRadius } of requests) {
  let expansions = 0;
  try {
    const path = planner.plan(from, to, radius, () => {
      if (remaining <= 0) throw new Error("BUDGET");
      remaining--;
      expansions++;
    });
    // 直接复查连续线段至障碍和可行域外边界的最小距离。上界由地图包围范围给出。
    let clearance = Infinity;
    let length = 0;
    for (let i = 0; i < path.length; i++) {
      const a = path[Math.max(0, i - 1)];
      const b = path[i];
      length += Math.hypot(b[0] - a[0], b[1] - a[1]);
      let lo = 0,
        hi = Math.max(
          ...map.regions.map((r) => Math.hypot(r[2] - r[0], r[3] - r[1])),
        );
      for (let j = 0; j < 35; j++) {
        const mid = (lo + hi) / 2;
        if (planner.clear(a, b, mid)) lo = mid;
        else hi = mid;
      }
      clearance = Math.min(clearance, lo - verifyRadius);
    }
    results.push({ path, expansions, length, clearance });
  } catch (err) {
    if (
      !["AGV_ENDPOINT_BLOCKED", "AGV_NO_ROUTE", "BUDGET"].includes(err.message)
    )
      throw err;
    results.push({ expansions, error: err.message });
  }
}
process.stdout.write(JSON.stringify(results));
