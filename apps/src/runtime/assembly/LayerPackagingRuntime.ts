import { packagingGate } from "./packagingGate";
import type { CompiledSceneRuntime } from "@/contracts/scene-execution";
import type { Vec3 } from "@/contracts/physics";
import type { ActionRequest } from "@/contracts/scheduler";
import type { ObservationWrite } from "@/contracts/conditions";
import type { DeviceActionPort } from "@/runtime/adapters/scene/DeviceActionPort";
import {
  WarehouseActionAdapter,
  type WarehouseJob,
} from "@/runtime/adapters/scene/WarehouseActionAdapter";
import {
  createTransportDriver,
  type TransportRoute,
} from "@/devices/agv/behavior";
import { FloorNavigation } from "@/devices/agv/planRoute";
import { ObservationRegistry } from "@/runtime/signals";
import { createObservedCellProgram } from "./createObservedCellProgram";
import { requestFields } from "./indexedFixtureBindings";
import {
  PackagingArm,
  PackagingLoads,
  angle,
  apply,
  compose,
  delta,
  frame,
  gap,
  pose,
  sequence,
  sum,
  travel,
  type Frame,
  type Segment,
} from "./packagingMotion";

export async function assembleLayerPackaging(
  sceneId: string,
  runId: string,
  c: CompiledSceneRuntime,
) {
  const cfg = c.layerPackaging!,
    loads = new PackagingLoads(),
    completed = new Set<string>(),
    delivered: string[] = [],
    routes: TransportRoute[] = [];
  const loc = (key: string) =>
    c.devices.get(key.split(".")[0])!.locations[key].position;
  const number = (id: string, param: string) =>
    Number(c.devices.get(id)!.parameters[param]);
  const body = (id: string) => c.bodyMap.get(id + "/body")!;
  const plans = cfg.plans.map((p) => ({
    ...p,
    stage: "stock",
    placed: 0,
    wrap: 0,
  }));
  const byId = new Map(plans.map((p) => [p.id, p])),
    subjects = new Map([...c.subjectIds].map(([k, v]) => [v, k]));
  const groups = new Map(
    plans.flatMap((p) =>
      p.groups.map((g, i) => [g.ids[0], { p, g, i }] as const),
    ),
  );
  const arms = cfg.sides.map((s) => new PackagingArm(c.robots.get(s.robot)!));
  const atBuffer = new Set<string>(),
    picked = new Set<string>();
  const pickReceipts: {
    pallet: string;
    source: string;
    members: string[];
    tick: number;
  }[] = [];
  let tick = 0,
    closing = false,
    stoppedAtGate = false,
    dispensed = 0,
    wrapper: string | undefined,
    turntable: string | undefined,
    shuttle: string | undefined;
  const on = (id: string) => loads.read(id);
  const deck = (p: string, key: string, yaw = 0) =>
    frame(sum(loc(key), [0, body(p).size[1] / 2, 0]), yaw);
  const travelTo = (id: string, to: Frame, speed: number, spin?: number) =>
    travel(loads, id, () => to, speed, spin);
  const assert = (ok: boolean, msg: string) => {
    if (!ok) throw Error(msg);
  };
  const detach = (id: string) => {
    if (loads.parents.has(id)) loads.release(id);
  };
  loads.set("stack", frame([...plans[0].initial]));
  for (const p of plans) {
    loads.set(p.id, frame([...p.initial]));
    loads.bind(p.id, "stack");
  }
  for (const p of plans)
    for (const g of p.groups.filter((g) => g.kind === "pad")) {
      const id = g.ids[0];
      loads.set(id, frame([...body(id).position]));
    }
  loads.set("Fork", frame([...cfg.forkOrigin]));
  loads.set("Wrap", frame(cfg.wrap_pivot));
  loads.set("Turn", frame(cfg.turn_pivot));
  loads.set("Rail", frame(cfg.railOrigin));
  loads.set("Dispenser", frame(cfg.carriageOrigin));
  let forkHeight = 0;
  const tineOffset = delta(cfg.tineOrigin, cfg.forkOrigin);
  const syncTines = () =>
    loads.set(
      "ForkTines",
      compose(on("Fork"), frame(sum(tineOffset, [0, forkHeight, 0]))),
    );
  syncTines();
  cfg.sides.forEach((s, i) => loads.set(s.robot, frame(arms[i].tcp.position)));
  const sources = cfg.sides.map((s, lane) => ({
    s,
    // 按组装载的外部计划可能连续使用同一缓存。只有显式选择该模式才更改入料次序。
    schedule:
      cfg.bufferOrder === "by_group"
        ? plans
            .filter((p) => p.lane === lane)
            .flatMap((p) =>
              p.groups
                .filter((g) => g.kind === "box")
                .flatMap((g) => {
                  const idx = s.buffers.findIndex(
                    (name) => name + ".pick" === g.source,
                  );
                  if (idx < 0) throw new Error("装载计划引用了本侧以外的缓存");
                  return g.ids.map(() => idx);
                }),
            )
        : undefined,
    branches: s.buffers.map((buffer) => ({
      groups: plans
        .filter((p) => p.lane === lane)
        .flatMap((p) => p.groups.filter((g) => g.source === buffer + ".pick")),
      group: 0,
      member: 0,
    })),
    nextBranch: 0,
    admissions: [] as { id: string; buffer: string; tick: number }[],
    next: 0,
    reserved: new Map<string, string>(),
    travellers: new Map<string, { path: Vec3[] }>(),
  }));
  const mean = (points: Vec3[]): Vec3 =>
    points
      .reduce((a, b) => sum(a, b), [0, 0, 0] as Vec3)
      .map((x) => x / points.length) as Vec3;
  function feed(dt: number) {
    for (const source of sources) {
      if (source.schedule) {
        const next = source.schedule[source.admissions.length];
        // 最后一件离开供料器后仍须推进已在输送途中的箱子。
        if (next !== undefined) source.nextBranch = next;
      }
      const { s, reserved, travellers } = source,
        branch = source.branches[source.nextBranch],
        g = branch.groups[branch.group];
      if (
        g &&
        tick >= source.next &&
        (!reserved.has(g.source) || reserved.get(g.source) === g.ids[0])
      ) {
        const from = loc(s.source + ".out"),
          pick = loc(g.source);
        const j = (from[2] < pick[2] ? [2, 3, 0, 1] : [1, 0, 3, 2])[
            branch.member
          ],
          id = g.ids[j];
        const half = body(id).size[1] / 2;
        const pos = sum(from, [0, half, 0]);
        if (![...travellers.keys()].some((k) => gap(on(k).p, pos) < 0.35)) {
          reserved.set(g.source, g.ids[0]);
          const offsets = delta(g.offsets[j], mean(g.offsets)),
            end = sum(pick, [offsets[0], half, offsets[2]]);
          loads.set(id, frame(pos));
          travellers.set(id, { path: [[end[0], pos[1], pos[2]], end] });
          source.next = tick + Math.ceil(60 * number(s.source, "cycle_time_s"));
          source.admissions.push({
            id,
            buffer: s.buffers[source.nextBranch],
            tick,
          });
          source.nextBranch = 1 - source.nextBranch;
          if (++branch.member === 4) {
            branch.member = 0;
            branch.group++;
          }
        }
      }
      for (const [id, trip] of travellers) {
        const start = on(id).p,
          to = trip.path[0],
          d = delta(to, start),
          len = Math.hypot(...d),
          t = Math.min(
            1,
            (dt * number("In" + s.robot.slice(-1), "speed_mps")) /
              Math.max(len, 1e-12),
          );
        loads.set(id, frame(sum(start, d.map((v) => v * t) as Vec3)));
        if (t === 1) {
          trip.path.shift();
          if (!trip.path.length) {
            travellers.delete(id);
            atBuffer.add(id);
          }
        }
      }
    }
  }
  function place(r: ActionRequest): WarehouseJob {
    const f = requestFields(r),
      { p, g, i } = groups.get(f.material)!,
      side = cfg.sides[p.lane],
      arm = arms[p.lane],
      armId = side.robot;
    const slots = p.groups.slice(0, i).reduce((s, g) => s + g.ids.length, 0),
      item = c.task.pallets.find((v) => v.id === p.id)!.items[slots];
    assert(
      p.stage === "loading" &&
        p.placed === i &&
        r.device === armId &&
        f.source === g.source &&
        "target" in item &&
        item.target === f.target,
      "装载顺序、来源或槽位错误",
    );
    const height = body(g.ids[0]).size[1] / 2;
    const grip = () => sum(mean(g.ids.map((id) => on(id).p)), [0, height, 0]);
    const target = () =>
      sum(compose(on(p.id), frame(mean(g.offsets))).p, [0, height, 0]);
    const hold = (pos: Vec3) => loads.set(armId, frame(pos));
    const up = (at: Vec3) => sum(at, [0, 0.17, 0]);
    const first = grip(),
      last = target();
    return sequence([
      arm.move(() => up(first), hold),
      arm.move(() => first, hold),
      apply(() => {
        assert(
          gap(arm.tcp.position, grip()) < 0.004 &&
            g.ids.every((id) => !picked.has(id)),
          "抓取位或物料身份错误",
        );
        if (g.kind === "box") {
          assert(
            g.ids.every((id) => atBuffer.has(id)),
            "箱组没有集齐",
          );
          sources[p.lane].reserved.delete(g.source);
        }
        for (const id of g.ids) {
          loads.bind(id, armId);
          picked.add(id);
        }
      }),
      arm.move(() => up(first), hold),
      arm.move(() => up(last), hold),
      arm.move(() => last, hold),
      apply(() => {
        g.ids.forEach((id, j) => {
          assert(
            loads.parents.get(id) === armId &&
              gap(on(id).p, compose(on(p.id), frame(g.offsets[j])).p) < 0.008,
            "物料没有落入槽位 " + id,
          );
          loads.release(id);
          loads.bind(id, p.id);
        });
        p.placed++;
        pickReceipts.push({
          pallet: p.id,
          source: g.source,
          members: [...g.ids],
          tick,
        });
      }),
      arm.move(() => up(last), hold),
    ]);
  }
  const intact = (p: (typeof plans)[number]) =>
    p.placed === p.groups.length &&
    p.groups.every((g) =>
      g.ids.every(
        (id, i) =>
          loads.parents.get(id) === p.id &&
          gap(on(id).p, compose(on(p.id), frame(g.offsets[i])).p) < 0.008,
      ),
    );
  function transport(r: ActionRequest): WarehouseJob {
    const id = subjects.get(Number(r.arguments.subject_id))!,
      p = byId.get(id),
      target = String(r.arguments.target),
      d = r.device;
    if (d.startsWith("Buffer")) {
      const { g } = groups.get(id)!;
      assert(
        g.kind === "box" && g.source === target && g.source.split(".")[0] === d,
        "错误的四箱缓存",
      );
      return {
        begin() {},
        before() {},
        after() {},
        complete: () => g.ids.every((k) => atBuffer.has(k)),
        stopped: () => true,
        cancel() {},
      };
    }
    if (!p) throw Error("未知托盘 " + id);
    const speed = number(d, "speed_mps"),
      center = on(p.id);
    if (d === "Supply") {
      assert(p === plans[0] && p.stage === "stock", "托盘集未就绪");
      return sequence([travelTo("stack", deck(id, target), speed)], () =>
        plans.forEach((p) => (p.stage = "supply")),
      );
    }
    if (d === "Gate") {
      assert(
        plans.every((p) => p.stage === "main"),
        "叉车尚未交付整垛",
      );
      return gate.job(
        center.p,
        (pos) => loads.set("stack", frame(pos)),
        () => {
          stoppedAtGate = true;
          plans.forEach((p) => (p.stage = "gated"));
        },
      );
    }
    if (d === p.bay) {
      assert(
        stoppedAtGate &&
          plans[dispensed] === p &&
          p.stage === "gated" &&
          !plans.some((o) => o.bay === p.bay && o.stage === "loading"),
        "分盘限位或装载位未就绪",
      );
      const stop = on("stack").p,
        finish = deck(id, target);
      const next = plans[dispensed + 1],
        liftSpeed = number("Dispenser", "lift_speed_mps");
      const shift = (dy: number): Segment => {
        const slide = travelTo(
          "stack",
          frame(sum(stop, [0, dy, 0])),
          liftSpeed,
        );
        return {
          start: () => slide.start(),
          step(dt) {
            const arrived = slide.step(dt);
            loads.set(
              "Dispenser",
              frame(
                sum(cfg.carriageOrigin, [0, on("stack").p[1] - stop[1], 0]),
              ),
            );
            return arrived;
          },
        };
      };
      return sequence(
        [
          apply(() => detach(id)),
          ...(next ? [shift(0.06)] : []),
          travelTo(id, frame([finish.p[0], center.p[1], stop[2]]), speed),
          ...(next
            ? [
                shift(p.initial[1] - next.initial[1]),
                travelTo("Dispenser", frame(cfg.carriageOrigin), liftSpeed),
              ]
            : []),
          travelTo(id, finish, speed),
        ],
        () => {
          p.stage = "loading";
          dispensed++;
        },
      );
    }
    if (d === "WrapDeck") {
      assert(
        !wrapper && p.stage === "loading" && intact(p),
        "缠膜前装载不完整",
      );
      return sequence(
        [
          travelTo(
            id,
            frame([center.p[0], center.p[1], cfg.wrap_pivot[2]]),
            speed,
          ),
          travelTo(id, deck(id, target), speed),
        ],
        () => {
          p.stage = "wrapping";
          wrapper = id;
        },
      );
    }
    if (d === "TurnDeck") {
      assert(
        wrapper === id && p.wrap === 360 && !turntable,
        "尚未缠膜或转台占用",
      );
      return sequence([travelTo(id, deck(id, target), speed)], () => {
        wrapper = undefined;
        turntable = id;
        loads.bind(id, "Turn");
        p.stage = "turn";
      });
    }
    if (d === "RailDeck") {
      assert(
        turntable === id &&
          Math.abs(angle(on("Turn").yaw - Math.PI / 2)) < 0.001 &&
          !shuttle &&
          gap(on("Rail").p, cfg.railOrigin) < 0.003,
        "转向与滑轨尚未对接",
      );
      return sequence(
        [
          apply(() => detach(id)),
          travelTo(id, deck(id, target, Math.PI / 2), speed),
        ],
        () => {
          turntable = undefined;
          loads.bind(id, "Rail");
          shuttle = id;
          p.stage = "shuttle";
        },
      );
    }
    if (d === "Pickup") {
      assert(
        shuttle === id && gap(on("Rail").p, loc("Rail.send")) < 0.003,
        "横移辊台未到出料线",
      );
      return sequence(
        [
          apply(() => detach(id)),
          travelTo(id, deck(id, target, center.yaw), speed),
        ],
        () => {
          shuttle = undefined;
          p.stage = "pickup";
        },
      );
    }
    if (d === "End" && r.behavior === "release_material") {
      assert(p.stage === "delivered" && intact(p), "末端尚未确认");
      return sequence([
        apply(() => {
          for (const g of p.groups) for (const k of g.ids) loads.remove(k);
          loads.remove(id + "Film");
          loads.remove(id);
          p.stage = "discharged";
        }),
      ]);
    }
    if (d === "End") {
      assert(
        p.stage === "received" &&
          intact(p) &&
          !plans.some((o) => o.stage === "delivered"),
        "末端未完成交接或未清空",
      );
      const end = deck(id, target, center.yaw);
      return sequence([travelTo(id, end, speed)], () => {
        assert(gap(on(id).p, end.p) < 0.002, "末端未到位");
        p.stage = "delivered";
        delivered.push(id);
      });
    }
    throw Error("未知输送段 " + d);
  }
  function rotation(r: ActionRequest) {
    const d = r.device,
      deg = (r.arguments.angleTag as { value: number }).value,
      f = on(d);
    if (d === "Wrap") {
      const p = byId.get(wrapper!)!;
      assert(
        !!p &&
          intact(p) &&
          ((deg === 180 && p.wrap === 0) || (deg === 0 && p.wrap === 180)),
        "缠膜行程异常",
      );
      return sequence(
        [travelTo(d, frame(f.p, f.yaw + Math.PI), 1, Math.PI)],
        () => {
          p.wrap += 180;
          if (p.wrap === 360) {
            const film = p.id + "Film";
            loads.set(
              film,
              compose(
                on(p.id),
                frame([0, (body(p.id).size[1] + cfg.filmHeight) / 2, 0]),
              ),
            );
            loads.bind(film, p.id);
          }
        },
      );
    }
    assert(
      (deg === 90 && !!turntable) || (deg === 0 && !turntable),
      "转向辊台交接未完成",
    );
    return sequence([travelTo(d, frame(f.p, (deg * Math.PI) / 180), 1)]);
  }
  const drives: DeviceActionPort[] = [];
  const nav = new FloorNavigation(cfg.nav);
  let forkHolding: string | undefined,
    forkMoving = false;
  function liftFork(target: number): Segment {
    return {
      start() {},
      step(dt) {
        forkHeight +=
          Math.sign(target - forkHeight) *
          Math.min(0.65 * dt, Math.abs(target - forkHeight));
        syncTines();
        return Math.abs(forkHeight - target) < 1e-8;
      },
    };
  }
  const forklift = createTransportDriver(
    sceneId,
    runId,
    "Fork",
    nav,
    {
      position: () => {
        const [x, , z] = on("Fork").p;
        return [x, z];
      },
      moveTo: ([x, z], dt) => {
        const prev = on("Fork"),
          dx = x - prev.p[0],
          dz = z - prev.p[2];
        forkMoving = Math.hypot(dx, dz) > 0.00001;
        const diff = angle(Math.atan2(dz, -dx) - prev.yaw);
        loads.set(
          "Fork",
          frame(
            [x, prev.p[1], z],
            prev.yaw + Math.max(-3 * dt, Math.min(3 * dt, diff)),
          ),
        );
        syncTines();
      },
      hold: () => {
        forkMoving = false;
      },
      stopped: () => !forkMoving,
    },
    number("Fork", "speed_mps"),
    (r) => {
      const group = String(r.arguments.group),
        stack = group === "stack",
        id = stack ? "stack" : group;
      const p = byId.get(group),
        owner = stack ? plans[0] : p!;
      const start = String(r.arguments.source),
        end = String(r.arguments.target);
      assert(
        !forkHolding &&
          (stack
            ? plans.every((p) => p.stage === "supply")
            : p?.stage === "pickup" && intact(p)) &&
          start === (stack ? "Fork.stack" : "Fork.full") &&
          end === (stack ? "Fork.main" : "Fork.end"),
        "叉车取货前置状态错误",
      );
      const stop = loc(start),
        out = loc(end),
        dest = deck(owner.id, stack ? "Main.entry" : "End.receive");
      const facing = (from: Vec3, to: Vec3) =>
        Math.atan2(to[2] - from[2], from[0] - to[0]);
      return {
        group,
        source: [stop[0], stop[2]],
        target: [out[0], out[2]],
        emptyRadius: 1.04,
        loadedRadius: 1.22,
        pickup: () => {
          const cargo = on(id);
          return sequence([
            travelTo("Fork", frame(on("Fork").p, facing(stop, cargo.p)), 1),
            liftFork(0.37),
            apply(() => {
              loads.bind(id, "ForkTines");
              forkHolding = id;
            }),
            liftFork(0.53),
          ]);
        },
        holdsGroup: () =>
          forkHolding === id &&
          loads.parents.get(id) === "ForkTines" &&
          (stack
            ? plans.every((p) => loads.parents.get(p.id) === "stack")
            : intact(owner)),
        dropoff: () =>
          sequence(
            [
              travelTo("Fork", frame(on("Fork").p, facing(out, dest.p)), 1),
              liftFork(0.37),
              apply(() => detach(id)),
              travelTo(id, dest, 0.9),
              liftFork(0),
            ],
            () => {
              forkHolding = undefined;
              if (stack) plans.forEach((p) => (p.stage = "main"));
              else owner.stage = "received";
            },
          ),
        delivered: () => !forkHolding && gap(on(id).p, dest.p) < 0.002,
      };
    },
    (_r, route) => routes.push(route),
    (r) => completed.add(r.requestId),
  );
  // Keep the planner's independently checked empty and loaded paths in the replay.
  drives.push(forklift);
  for (const d of new Set(c.bundle.calls.map((c) => c.device))) {
    if (d === "Fork") continue;
    const calls = [
        ...new Set(
          c.bundle.calls.filter((c) => c.device === d).map((c) => c.behavior),
        ),
      ],
      type = c.devices.get(d)!.contract.device_type;
    const plan = (r: ActionRequest) => {
      if (type === "robot_arm") return place(r);
      if (type === "rotary_table") return rotation(r);
      if (d === "Rail") {
        const to = loc(String(r.arguments.target));
        assert(
          (shuttle !== undefined) === (r.arguments.target === "Rail.send"),
          "滑轨载荷错误",
        );
        return sequence([
          travelTo(d, frame(to), number(d, "travel_speed_mps")),
        ]);
      }
      return transport(r);
    };
    drives.push(
      new WarehouseActionAdapter(
        d,
        sceneId,
        runId,
        calls,
        plan,
        () => true,
        () => ({}),
        type === "robot_arm"
          ? "start_pick"
          : type === "rotary_table"
            ? "rotate_to_station"
            : "execute",
        (r) => completed.add(r.requestId),
      ),
    );
  }
  const obs = new ObservationRegistry(
    runId,
    ["world/state", ...cfg.sides.map((s) => s.robot + "/robot_state")].map(
      (key) => ({
        key,
        provider: "physics",
        maxAgeTicks: 1,
        validate: (v) => !!v && typeof v === "object",
      }),
    ),
  );
  let updates: ObservationWrite[] = [];
  const visible = new Set(c.visualBodies.map((v) => v.instanceId));
  const goalReached = () =>
    stoppedAtGate &&
    delivered.length === plans.length &&
    new Set(delivered).size === plans.length &&
    plans.every(
      (p) =>
        p.wrap === 360 && (p.stage === "delivered" || p.stage === "discharged"),
    ) &&
    pickReceipts.flatMap((r) => r.members).length ===
      cfg.rule.box_count + cfg.rule.sheet_count &&
    !forkHolding;
  drives.unshift({
    id: "@packaging",
    supports: () => false,
    prepare() {
      throw Error("环境不接受设备请求");
    },
    submit() {},
    cancel() {},
    prepareStop: () => [],
    prepareCancel: () => [],
    drainFeedback: () => [],
    drainSignals: () => [],
    dispose() {},
    requestStop() {
      closing = true;
    },
    isStopped: () => true,
    beforePhysics(dt, t) {
      tick = t;
      if (!closing) feed(dt);
    },
    afterPhysics() {
      syncTines();
      const bodies: Record<
        string,
        { active: boolean; pose: ReturnType<typeof pose> }
      > = Object.create(null);
      for (const id of loads.frames.keys())
        if (visible.has(id))
          bodies[id + "/body"] = { active: true, pose: pose(on(id)) };
      updates = [
        {
          key: "world/state",
          provider: "physics",
          runId,
          value: {
            bodies,
            delivered: [...delivered],
            dispensed,
            stoppedAtGate,
            groupCount: pickReceipts.length,
            held: forkHolding,
            stages: plans.map((p) => p.stage),
          },
        },
        ...arms.map((arm, i) => ({
          key: cfg.sides[i].robot + "/robot_state",
          provider: "physics",
          runId,
          value: { q: [...arm.q], tcp: arm.tcp },
        })),
      ];
    },
    drainObservations: () => updates.splice(0),
  });
  const gate = await packagingGate(c);
  try {
    const cell = createObservedCellProgram({
      sceneId,
      runId,
      compiled: c,
      drives,
      observations: obs,
      ready: () => !closing,
      completed,
      sustaining: () => !closing,
      goalKey: "packaging/delivered",
      goalReached,
      physics: {
        step: (dt) => gate.step(dt),
        dispose: () => gate.physics.dispose(),
        isMotionStopped: () => gate.physics.isMotionStopped?.() ?? false,
      },
      deadlines: { preconditions: 18000, execution: 36000 },
      signalDevices: new Set(c.bundle.calls.map((v) => v.device)),
    });
    return {
      ...cell,
      packagingEvidence: () => ({
        feeds: Object.fromEntries(
          sources.map((s) => [s.s.source, s.admissions]),
        ),
        delivered: [...delivered],
        groups: pickReceipts,
        routes,
        stopContact: stoppedAtGate,
        wrapDegrees: plans.map((p) => p.wrap),
      }),
    };
  } catch (e) {
    gate.physics.dispose();
    throw e;
  }
}
