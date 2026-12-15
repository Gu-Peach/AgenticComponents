/** XZ floor coordinates in metres. Regions form a union; obstacles are closed. */
export type FloorPoint = [number, number];
export type FloorRect = [number, number, number, number]; // minX,minZ,maxX,maxZ
export interface NavigationMap {
  regions: FloorRect[];
  obstacles: FloorRect[];
  grid: number;
}
type Segment = [FloorPoint, FloorPoint];
const distance = (a: FloorPoint, b: FloorPoint) =>
  Math.hypot(b[0] - a[0], b[1] - a[1]);
const contains = (r: FloorRect, p: FloorPoint) =>
  r[0] <= p[0] && p[0] <= r[2] && r[1] <= p[1] && p[1] <= r[3];
function edges([x, z, X, Z]: FloorRect): Segment[] {
  return [
    [
      [x, z],
      [X, z],
    ],
    [
      [X, z],
      [X, Z],
    ],
    [
      [X, Z],
      [x, Z],
    ],
    [
      [x, Z],
      [x, z],
    ],
  ];
}
function pointDistance(p: FloorPoint, a: FloorPoint, b: FloorPoint) {
  const x = b[0] - a[0],
    z = b[1] - a[1],
    t = Math.max(
      0,
      Math.min(
        1,
        ((p[0] - a[0]) * x + (p[1] - a[1]) * z) / (x * x + z * z || 1),
      ),
    );
  return Math.hypot(p[0] - a[0] - t * x, p[1] - a[1] - t * z);
}
function segmentDistance(
  a: FloorPoint,
  b: FloorPoint,
  c: FloorPoint,
  d: FloorPoint,
) {
  const cross = (p: FloorPoint, q: FloorPoint, r: FloorPoint) =>
    (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]);
  if (
    cross(a, b, c) * cross(a, b, d) < 0 &&
    cross(c, d, a) * cross(c, d, b) < 0
  )
    return 0;
  return Math.min(
    pointDistance(a, c, d),
    pointDistance(b, c, d),
    pointDistance(c, a, b),
    pointDistance(d, a, b),
  );
}

/** Keep shared edges between adjoining navigation regions traversable. The footprint
 * must clear the exterior of their union, including the inside corner of an L. */
export class FloorNavigation {
  private walls: Segment[];
  private readonly map: NavigationMap;
  constructor(source: NavigationMap) {
    const map = (this.map = structuredClone(source));
    if (
      !map.regions.length ||
      !Number.isFinite(map.grid) ||
      map.grid <= 0 ||
      [...map.regions, ...map.obstacles].some(
        (r) => !r.every(Number.isFinite) || r[0] >= r[2] || r[1] >= r[3],
      )
    )
      throw new Error("Invalid AGV navigation geometry");
    const coords = (i: 0 | 1) =>
      [...new Set(map.regions.flatMap((r) => [r[i], r[i + 2]]))].sort(
        (a, b) => a - b,
      );
    const xs = coords(0),
      zs = coords(1);
    const inside = (i: number, j: number) =>
      i >= 0 &&
      j >= 0 &&
      i + 1 < xs.length &&
      j + 1 < zs.length &&
      map.regions.some((r) =>
        contains(r, [(xs[i] + xs[i + 1]) / 2, (zs[j] + zs[j + 1]) / 2]),
      );
    this.walls = map.obstacles.flatMap(edges);
    for (let i = 0; i + 1 < xs.length; i++)
      for (let j = 0; j + 1 < zs.length; j++)
        if (inside(i, j)) {
          const sides = edges([xs[i], zs[j], xs[i + 1], zs[j + 1]]);
          [
            [i, j - 1],
            [i + 1, j],
            [i, j + 1],
            [i - 1, j],
          ].forEach(([k, l], n) => {
            if (!inside(k, l)) this.walls.push(sides[n]);
          });
        }
  }
  clear(a: FloorPoint, b: FloorPoint, radius: number) {
    return (
      Number.isFinite(radius) &&
      radius > 0 &&
      [a, b].every(
        (p) =>
          p.every(Number.isFinite) &&
          this.map.regions.some((r) => contains(r, p)) &&
          !this.map.obstacles.some((r) => contains(r, p)),
      ) &&
      this.walls.every(([c, d]) => segmentDistance(a, b, c, d) >= radius - 1e-9)
    );
  }
  plan(
    from: FloorPoint,
    to: FloorPoint,
    radius: number,
    // 仅统计实际展开的网格节点，允许实验调用方限制预算。常规运行不传回调。
    onExpand?: () => void,
  ): FloorPoint[] {
    if (!this.clear(from, from, radius) || !this.clear(to, to, radius))
      throw new Error("AGV_ENDPOINT_BLOCKED");
    if (this.clear(from, to, radius))
      return distance(from, to) < 1e-9 ? [[...from]] : [[...from], [...to]];
    const { regions, grid } = this.map,
      minX = Math.min(...regions.map((r) => r[0])),
      minZ = Math.min(...regions.map((r) => r[1]));
    const cols = Math.ceil(
        (Math.max(...regions.map((r) => r[2])) - minX) / grid,
      ),
      rows = Math.ceil((Math.max(...regions.map((r) => r[3])) - minZ) / grid);
    if (rows * cols > 250000)
      throw new Error("AGV navigation grid exceeds search budget");
    const point = (i: number): FloorPoint => [
      minX + ((i % cols) + 0.5) * grid,
      minZ + (Math.floor(i / cols) + 0.5) * grid,
    ];
    const previous = new Map<number, number>(),
      cost = new Map<number, number>();
    const queue: { id: number; g: number; f: number }[] = [];
    function add(id: number, g: number, parent: number) {
      if (g >= (cost.get(id) ?? Infinity) - 1e-10) return;
      cost.set(id, g);
      previous.set(id, parent);
      const item = { id, g, f: g + distance(point(id), to) };
      let k = queue.length;
      queue.push(item);
      while (k > 0) {
        const p = (k - 1) >> 1;
        if (queue[p].f <= item.f) break;
        queue[k] = queue[p];
        k = p;
      }
      queue[k] = item;
    }
    function pop() {
      const result = queue[0],
        tail = queue.pop()!;
      if (queue.length) {
        let k = 0;
        while (k * 2 + 1 < queue.length) {
          let j = k * 2 + 1;
          if (j + 1 < queue.length && queue[j + 1].f < queue[j].f) j++;
          if (queue[j].f >= tail.f) break;
          queue[k] = queue[j];
          k = j;
        }
        queue[k] = tail;
      }
      return result;
    }
    const sx = Math.floor((from[0] - minX) / grid),
      sz = Math.floor((from[1] - minZ) / grid);
    for (let z = Math.max(0, sz - 1); z <= Math.min(rows - 1, sz + 1); z++)
      for (let x = Math.max(0, sx - 1); x <= Math.min(cols - 1, sx + 1); x++) {
        const i = z * cols + x;
        if (this.clear(from, point(i), radius))
          add(i, distance(from, point(i)), -1);
      }
    while (queue.length) {
      const best = pop();
      if (best.g !== cost.get(best.id)) continue;
      onExpand?.();
      const p = point(best.id);
      if (distance(p, to) <= 2 * grid && this.clear(p, to, radius)) {
        const raw: FloorPoint[] = [[...to]];
        for (let i = best.id; i >= 0; i = previous.get(i)!) raw.push(point(i));
        raw.push([...from]);
        raw.reverse();
        const path = [raw[0]];
        for (let i = 0; i < raw.length - 1;) {
          let j = raw.length - 1;
          while (j > i + 1 && !this.clear(raw[i], raw[j], radius)) j--;
          path.push(raw[j]);
          i = j;
        }
        return path;
      }
      for (let dz = -1; dz <= 1; dz++)
        for (let dx = -1; dx <= 1; dx++) {
          if (!dx && !dz) continue;
          const x = (best.id % cols) + dx,
            z = Math.floor(best.id / cols) + dz;
          if (x < 0 || x >= cols || z < 0 || z >= rows) continue;
          const i = z * cols + x;
          if (this.clear(p, point(i), radius))
            add(i, best.g + distance(p, point(i)), best.id);
        }
    }
    throw new Error("AGV_NO_ROUTE");
  }
}
