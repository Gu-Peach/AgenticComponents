"""Device-independent simulation state. All clocks use integer simulation milliseconds."""

from __future__ import annotations

from .scene import require


class World:
    def __init__(self, scene):
        self.scene = scene
        self.held = {}
        self.positions = {}
        self.angles = {}
        self.delivered = []
        self.audit = []

    def ready(self, s):
        """Return a waiting reason until local business preconditions hold."""
        return ""

    def hazard(self, s):
        """A known persistent constraint is not a temporary missing dependency."""
        return None

    def resources(self, s):
        return {s.device}

    def rank(self, s):
        return (0,)

    def duration(self, step, default):
        p = self.scene.params[step.device]
        args = step.args
        if step.op in ("machine_material", "@feed") and p.get("cycle_time_s"):
            return round(1000 * p["cycle_time_s"])
        if step.op in ("transport_to_position", "transport_to_exit") and p.get("speed_mps"):
            if p.get("length_m"):
                return round(1000 * p["length_m"] / p["speed_mps"])
        if step.op == "rotate_to_station":
            now = self.angles.get(step.device, 0)
            deg = (args["angleTag"] - now) % 360
            return round(1000 * deg / (p.get("rotate_speed_deg_s") or 90)) or default
        if step.op in ("lift_to_level", "move_to_position"):
            h = args.get("move_to_level", args.get("position_m"))
            speed = p.get("lift_speed_mps") or p.get("travel_speed_mps")
            if speed:
                return round(1000 * abs(h - self.positions.get(step.device, 0)) / speed)
        return default

    def hold(self, device, subject):
        require(device not in self.held, f"{device} 仍持有 {self.held.get(device)}")
        self.held[device] = subject

    def drop(self, device, subject):
        require(self.held.get(device) == subject, f"{device} 持件与 {subject} 不符")
        del self.held[device]

    def begin(self, step, now):
        pass

    def commit(self, step, now):
        raise NotImplementedError

    def snapshot(self):
        return dict(
            held=dict(self.held),
            delivered=list(self.delivered),
            positions=dict(self.positions),
            angles=dict(self.angles),
        )
