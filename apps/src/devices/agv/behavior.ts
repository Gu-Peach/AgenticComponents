import type { ActionRequest } from "@/contracts/scheduler";
import {
  WarehouseActionAdapter,
  type WarehouseJob,
} from "@/runtime/adapters/scene/WarehouseActionAdapter";
import { FloorNavigation, type FloorPoint } from "./planRoute";
export interface GroupTransport {
  group: string;
  source: FloorPoint;
  target: FloorPoint;
  emptyRadius: number;
  loadedRadius: number;
  pickup(): WarehouseJob;
  dropoff(): WarehouseJob;
  holdsGroup(): boolean;
  receiverReady?(): boolean;
  delivered(): boolean;
}
export interface MobileBase {
  position(): FloorPoint;
  moveTo(p: FloorPoint, dt: number): void;
  hold(): void;
  stopped(): boolean;
}
export type TransportRoute = {
  group: string;
  emptyRadius: number;
  loadedRadius: number;
  approach: FloorPoint[];
  loaded: FloorPoint[];
};
export function createTransportDriver(
  scene: string,
  run: string,
  id: string,
  nav: FloorNavigation,
  base: MobileBase,
  speed: number,
  resolve: (request: ActionRequest) => GroupTransport,
  onPlanned: (r: ActionRequest, route: TransportRoute) => void,
  onDone: (r: ActionRequest) => void,
) {
  return new WarehouseActionAdapter(
    id,
    scene,
    run,
    ["transport_group"],
    (r) => {
      const plan = resolve(r);
      if (plan.group !== r.arguments.group)
        throw new Error("AGV_GROUP_MISMATCH");
      return createTransportJob(nav, base, speed, plan, (route) =>
        onPlanned(r, route),
      );
    },
    () => base.stopped(),
    () => ({}),
    "execute",
    onDone,
  );
}

/** Plan both legs before acquiring inventory. A stopped job never reports a handoff. */
export function createTransportJob(
  nav: FloorNavigation,
  base: MobileBase,
  speed: number,
  request: GroupTransport,
  onPlanned: (route: TransportRoute) => void,
): WarehouseJob {
  const plan = {
    ...request,
    source: [...request.source] as FloorPoint,
    target: [...request.target] as FloorPoint,
  };
  if (!Number.isFinite(speed) || speed <= 0)
    throw new Error("Invalid AGV speed");
  const approach = nav.plan(base.position(), plan.source, plan.emptyRadius),
    loaded = nav.plan(plan.source, plan.target, plan.loadedRadius);
  let phase: "approach" | "pickup" | "loaded" | "dropoff" | "complete" =
      "approach",
    waypoint = 1,
    transfer: WarehouseJob | undefined,
    cancelled = false;
  const route = () => (phase === "loaded" ? loaded : approach);
  return {
    begin() {
      onPlanned(
        structuredClone({
          group: plan.group,
          emptyRadius: plan.emptyRadius,
          loadedRadius: plan.loadedRadius,
          approach,
          loaded,
        }),
      );
    },
    before(dt) {
      if (cancelled) {
        base.hold();
        transfer?.before(dt);
        return;
      }
      if (phase === "loaded" && !plan.holdsGroup())
        throw new Error("AGV_LOAD_LOST");
      if (phase === "approach" || phase === "loaded") {
        const p = base.position(),
          end = route()[waypoint];
        if (!end) {
          base.hold();
          return;
        }
        const dx = end[0] - p[0],
          dz = end[1] - p[1],
          remaining = Math.hypot(dx, dz),
          t = Math.min(1, (speed * dt) / (remaining || 1));
        const next: FloorPoint = [p[0] + dx * t, p[1] + dz * t];
        if (
          !nav.clear(
            p,
            next,
            phase === "loaded" ? plan.loadedRadius : plan.emptyRadius,
          )
        )
          throw new Error("AGV_PATH_BLOCKED");
        base.moveTo(next, dt);
      } else {
        base.hold();
        transfer?.before(dt);
      }
    },
    after(tick) {
      if (cancelled) return;
      if (phase === "approach" || phase === "loaded") {
        const end = route()[waypoint],
          p = base.position();
        if (end) {
          if (Math.hypot(p[0] - end[0], p[1] - end[1]) < 0.0001) waypoint++;
          return;
        }
        if (!base.stopped()) return;
        const dock = phase === "approach" ? plan.source : plan.target;
        if (Math.hypot(p[0] - dock[0], p[1] - dock[1]) > 0.001)
          throw new Error("AGV_DOCK_LOST");
        if (phase === "loaded" && plan.receiverReady && !plan.receiverReady())
          return;
        transfer = phase === "approach" ? plan.pickup() : plan.dropoff();
        phase = phase === "approach" ? "pickup" : "dropoff";
        transfer.begin();
      } else if (transfer) {
        transfer.after(tick);
        if (!transfer.complete()) return;
        if (phase === "pickup") {
          if (!plan.holdsGroup()) throw new Error("AGV_PICKUP_UNCONFIRMED");
          phase = "loaded";
          waypoint = 1;
        } else {
          if (!plan.delivered()) throw new Error("AGV_HANDOFF_UNCONFIRMED");
          phase = "complete";
        }
        transfer = undefined;
      }
    },
    cancel() {
      cancelled = true;
      transfer?.cancel();
      base.hold();
    },
    stopped: () => base.stopped() && (!transfer || transfer.stopped()),
    complete: () => phase === "complete" && !cancelled,
  };
}
