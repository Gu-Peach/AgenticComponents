"""S01 point geometry in scene_world_m; the published sorting coordinate is not a search input."""
from collections import Counter
import hashlib
from itertools import product

import numpy as np

from prepare_scene import read_json
from reachability import SampledArm


class SortingCell:
    def __init__(self, source, intent, task):
        bundle = read_json(source / ".generated/scene.bundle.json")
        manifest = read_json(source / "scene.json")
        for name, digest in bundle["source_hashes"].items():
            if hashlib.sha256((source / name).read_bytes()).hexdigest() != digest:
                raise ValueError(f"Stale compiled scene: {name}; rebuild the S01 catalog")
        self.model_hash = bundle["model_sha256"]
        self.source_hashes = bundle["source_hashes"]
        self.devices = {d["instance_id"]: d for d in bundle["devices"]}
        self.intent = intent
        carrier_id = manifest["initial"]["carrier_template"]
        self.pallet = self.devices[carrier_id]
        self.slots = self.pallet["prefab"]["slots"]
        self.origin = np.array(self.pallet["geometry"]["world_position"])
        self.support = intent["inbound"]["stop_on"]
        self.start = self.location(self.support + ".entry")
        self.flow = self.surface(self.support)["flow_axis"]
        self.flow = np.array(self.flow, dtype=float)
        if not np.allclose(self.flow, [-1, 0, 0]):
            raise ValueError("The S01 replay adapter requires the negative world X conveyor axis")
        # Require the entire footprint to stay on the sorting conveyor at rest.
        bbox = self.pallet["geometry"]["bounds"]
        offsets = np.array(list(product(*zip(bbox["min"], bbox["max"])))) - self.origin
        extents = offsets @ self.flow
        length = (self.location(self.support + ".exit") - self.start) @ self.flow
        self.domain = (max(0., -extents.min()), min(length, length - extents.max()))
        limits = self.devices[self.support]["geometry"]["bounds"]
        lateral = self.start[2] + offsets[:, 2]
        if (self.domain[1] <= self.domain[0] or lateral.min() < limits["min"][2] - 1e-5
                or lateral.max() > limits["max"][2] + 1e-5):
            raise ValueError("No fully supported sorting interval for this pallet")
        self.branches = {b["category"]: b for b in intent["branches"]}
        counts = Counter(s["appearance"]["semantic_category"] for s in self.slots)
        if counts != task["requirements"]["items_per_pallet"]:
            raise ValueError("Loaded slots do not match the requested batch")
        self.arms = {b["robot"]: SampledArm(self.devices[b["robot"]]) for b in self.branches.values()}
        if len(self.arms) != 2:
            raise ValueError("S01 paired-branch replay requires two distinct assigned arms")
        for slot in self.slots:
            proto = self.devices[slot["material_template"]]
            if proto["contract"]["type_specific_contract"].get("grasping", {}).get("frames"):
                raise ValueError("This S01 adapter supports the configured top-surface grasp")

    def location(self, ref):
        loc = self.devices[ref.split(".")[0]]["locations"][ref]
        if loc["frame"] != "scene_world_m":
            raise ValueError(f"Expected metric world location: {ref}")
        return np.asarray(loc["position"])

    def surface(self, device):
        return self.devices[device]["contract"]["type_specific_contract"]["surface"]

    def slot_positions(self, slot, stop):
        """Apply the same resting body bounds, top grasp and belt offsets as the scene adapter."""
        b = self.branches[slot["appearance"]["semantic_category"]]
        bounds = slot["source_world"]["bounds"]
        size = np.array(bounds["size"])
        center = (np.array(bounds["min"]) + bounds["max"]) / 2 + stop - self.origin
        tcp_offset = np.array([0., size[1]/2 + .025, 0.])
        outfeed = b["place"].split(".")[0]
        surface = self.surface(outfeed)
        place = self.location(b["place"]) + np.array(surface["flow_axis"]) * (np.linalg.norm(size) + .02)
        place[1] = surface["candidate_support_height_m"] + size[1]/2 + .008
        lift = self.arms[b["robot"]].lift
        pick = center + tcp_offset
        raised = pick.copy()
        raised[1] = max(center[1], place[1]) + lift + tcp_offset[1]
        above = place + tcp_offset
        above[1] = raised[1]
        return {"pick_tcp": pick, "approach_tcp": pick + [0, lift, 0],
                "lift_tcp": raised, "above_place_tcp": above,
                "release_tcp": place + tcp_offset, "place_center": place}

    def targets(self, s):
        stop = self.start + s * self.flow
        return [(slot, self.branches[slot["appearance"]["semantic_category"]]["robot"],
                 self.slot_positions(slot, stop)) for slot in self.slots]

    def test_stop(self, s):
        witnesses = {}
        slots = self.targets(s)
        for arm_id, arm in self.arms.items():
            labels, targets = [], []
            for slot, robot, positions in slots:
                if robot == arm_id:
                    for name, position in positions.items():
                        if name.endswith("_tcp"):
                            labels.append((slot["id"], name))
                            targets.append(position)
            errors, angles = arm.solve(np.array(targets))
            for (slot_id, name), error, q in zip(labels, errors, angles):
                witnesses.setdefault(slot_id, {})[name] = {
                    "arm": arm_id, "residual_m": float(error), "q_rad": q.tolist(),
                    "passed": bool(error <= arm.tolerance)}
        return witnesses

    def rank_stop(self, s):
        slots = self.targets(s)
        covered, worst = 0, 0.
        for arm_id, arm in self.arms.items():
            targets = np.array([p for _, robot, positions in slots if robot == arm_id
                                for k, p in positions.items() if k.endswith("_tcp")])
            hits, distance = arm.rank(targets)
            covered += hits
            worst = max(worst, distance)
        return -covered, worst

    def named_points(self):
        inbound = self.intent["inbound"]
        records = [(ref, "01-inbound", inbound["route"]) for ref in
                   [inbound["origin"], inbound["entry"], *inbound["pass"]]]
        for category, branch in self.branches.items():
            records.extend((ref, f"03-{category}-outfeed", branch["route"])
                           for ref in (branch["place"], branch["deliver"]))
        empty = self.intent["empty"]
        records.append((empty["deliver"], "04-empty", empty["route"]))
        return [{"id": ref, "phase": phase, "role": "named", "position_m": self.location(ref).tolist(),
                 "reference": "declared_location", "route": route,
                 "source_status": self.devices[ref.split(".")[0]]["locations"][ref]["status"]}
                for ref, phase, route in records]

    def search(self, reference=None):
        lo, hi = self.domain
        step = .025
        coarse = np.arange(lo, hi + 1e-9, step * 2)
        rough = sorted(coarse, key=self.rank_stop)
        candidates = set(round(float(s), 8) for s in coarse)
        for s in rough[:5]:
            candidates.update(round(float(t), 8) for t in [s-step, s+step] if lo <= t <= hi)
        if reference is not None:
            t = float((reference-self.start) @ self.flow)
            if lo <= t <= hi and np.linalg.norm(self.start + t*self.flow - reference) < 1e-5:
                candidates.add(t)
            else:
                reference = None
        evidence, passed = [], {}
        for s in sorted(candidates, key=self.rank_stop):
            witness = self.test_stop(s)
            failures = {slot: [k for k, v in states.items() if not v["passed"]]
                        for slot, states in witness.items()}
            failures = {slot: v for slot, v in failures.items() if v}
            evidence.append({"s_m": float(s), "failed": failures})
            if not failures:
                passed[s] = witness
        # Empirical two-sided position-IK margin; do not bridge an untested gap.
        ordered = sorted(candidates)
        margins = {}
        for i, s in enumerate(ordered):
            if s not in passed:
                continue
            left = right = i
            while left and ordered[left-1] in passed and ordered[left]-ordered[left-1] <= .05001:
                left -= 1
            while right+1 < len(ordered) and ordered[right+1] in passed and ordered[right+1]-ordered[right] <= .05001:
                right += 1
            margins[s] = min(s-ordered[left], ordered[right]-s)
        ranked = sorted(passed, key=lambda s: (-round(margins[s], 6), self.rank_stop(s), s))
        if reference is not None and t in passed:
            ranked.remove(t)
            ranked.insert(0, t)
        return ranked, passed, margins, evidence

    def process_points(self, s):
        inbound = self.intent["inbound"]
        stop = self.start + self.flow*s
        points = self.named_points()

        def add(id_, phase, role, position, reference, route, **meta):
            points.append({"id": id_, "phase": phase, "role": role, "position_m": list(position),
                           "reference": reference, "route": route, **meta})

        add("SORT", "02-stop", "solved", stop, "carrier_origin", inbound["route"],
            consumers=[b["route"] for b in self.branches.values()])
        max_part_radius = max(np.linalg.norm(slot["source_world"]["bounds"]["size"])/2 for slot in self.slots)
        for category, b in self.branches.items():
            phase = "03-"+category+"-outfeed"
            outfeed_surface = self.surface(b["place"].split(".")[0])
            flow = np.array(outfeed_surface["flow_axis"])
            for slot in self.slots:
                if slot["appearance"]["semantic_category"] != category:
                    continue
                positions = self.slot_positions(slot, stop)
                for role, pos in positions.items():
                    group = ("pick" if role in ("pick_tcp", "approach_tcp") else
                             "clearance" if role in ("lift_tcp", "above_place_tcp") else "outfeed")
                    add(f"{slot['id']}.{role}", f"03-{category}-{group}", "derived", pos,
                        "body_center" if role == "place_center" else "tcp", b["route"],
                        slot=slot["id"], robot=b["robot"])
                # On a single conveyor the adapter preserves lateral position and supported height.
                exit_pos = positions["place_center"].copy()
                boundary = self.location(b["deliver"]) - flow*(max_part_radius+.025)
                exit_pos += flow * ((boundary-exit_pos) @ flow)
                size = slot["source_world"]["bounds"]["size"]
                exit_pos[1] = outfeed_surface["candidate_support_height_m"] + size[1]/2
                add(f"{slot['id']}.exit_stop", phase, "derived", exit_pos, "supported_body_center",
                    b["route"], slot=slot["id"], robot=b["robot"])
        ref, route = self.intent["empty"]["deliver"], self.intent["empty"]["route"]
        radius = np.linalg.norm(self.pallet["geometry"]["bounds"]["size"])/2
        add("EMPTY.stop", "04-empty", "derived", self.location(ref)-self.flow*(radius+.025),
            "carrier_origin", route)
        return points
