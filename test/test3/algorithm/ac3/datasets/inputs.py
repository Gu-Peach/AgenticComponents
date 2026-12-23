"""Resolve a v10 order and v3 geometry submission. Reference programs and scores
are never part of the synthesizer's input, even in the rule baseline.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from functools import lru_cache
from pathlib import Path
from typing import Any
from ac3.core import SCENES, V3, V10, IDS, one, read, sha, require

POSITIVES = tuple(s if s != "S06" else "S06-low" for s in IDS)
BASE_CASES = (*IDS, "S06-low")


@dataclass
class Inputs:
    id: str
    scene: str
    instruction: str
    profile: str
    batches: dict
    identities: dict
    groups: dict
    services: list
    initial: dict
    devices: dict
    steps: list
    operations: list
    points: list
    locations: list
    axes: list
    push: list
    slots: list
    stock: list
    change: dict | None
    blocked: list
    hashes: dict

    @property
    def env(self):
        return self.services[0]

    @property
    def materials(self):
        return self.identities["material_ids"]

    @property
    def pallets(self):
        return self.identities["pallet_ids"]

    @property
    def count(self):
        return self.batches["count"]

    def ops(self, kind=None, step=None):
        return [v for v in self.operations if (not kind or v["op"] == kind)
                and (not step or v["step"] == step)]

    def op(self, kind, step=None):
        return one(self.ops(kind, step), f"{kind}/{step}")

    def endpoint(self, location):
        return location.split(".")[0]

    def interfaces(self, dev, role):
        return [key for key, v in self.devices[dev]["interfaces"].items() if v == role]

    def raw(self):
        return asdict(self)


@dataclass
class Fixture:
    inputs: Inputs
    goal: dict
    directory: Path
    layout: str
    # Overlay created by transfer experiments. Never includes any code.
    overlay: dict


@lru_cache(maxsize=64)
def file_digest(filename, mtime, size):
    return sha(filename)


def cached_sha(filename):
    stat = filename.stat()
    return file_digest(filename, stat.st_mtime_ns, stat.st_size)


def contracts(path, scene):
    devices, sources = {}, {}
    for rel in scene["devices"]:
        loc = path / rel
        d = read(loc)
        cpath = (loc.parent / d["contract_ref"]).resolve()
        require(cpath.is_relative_to(path.resolve()), "Invalid device reference")
        c = read(cpath)
        sources[rel] = cached_sha(loc)
        sources[cpath.relative_to(path.resolve()).as_posix()] = cached_sha(cpath)
        payloads = c.get("runtime_execution_contract", {}).get("payload_templates", {})
        skills = {}
        for b in c["transport_behaviors"]:
            if not b["schedulable"] or b["completion_contract"]["mode"] != "observed":
                continue
            name = b["behavior_id"]
            schema = payloads.get(name, {})
            skills[name] = {
                "args": b.get("arguments_schema", {}),
                "fields": schema.get("fields", {}),
                "optional": schema.get("optional_fields", {}),
                "requires": [x.get("key") for x in b["condition_contract"]["preconditions"]],
                "completion": [x.get("key") for x in b["completion_contract"]["checks"]],
            }
        spec = c.get("type_specific_contract", {})
        devices[d["instance_id"]] = {
            "type": c["device_type"], "skills": skills,
            "interfaces": {v["interface_id"]: v["capabilities"]["snap"]["role"]
                           for v in c.get("interfaces", [])},
            "grasping": d.get("model", {}).get("grasping", spec.get("grasping", {})),
            "processing": spec.get("processing", {}),
            "params": d.get("parameters", {}),
            "locations": d.get("locations", {}),
            "prefab": d.get("prefab", {}),
            "model": {k: v for k, v in d.get("model", {}).items()
                      if k in ("indexing_policy", "processing", "transport_pose", "process_points")},
        }
    return devices, sources


def project(plan, q, aliases):
    """Retain v10 step/transition links. Reject mismatched readback projections."""
    reverse = {v: k for k, v in aliases.items()}
    require(len(reverse) == len(aliases), "Non-injective entity map")

    def ref(name):
        base, sep, suffix = name.partition(".")
        return reverse.get(base, base) + sep + suffix

    mapped = {x["transition"]: x for x in q["operations"]}
    steps, ops, done = [], [], set()
    for step in plan["steps"]:
        sid = step["id"]
        require(sid not in done and set(step["after"]) <= done, f"Invalid DAG order {sid}")
        done.add(sid)
        steps.append({k: step[k] for k in ("id", "name", "repeat", "after", "transition_ids")})
        for raw in step["transitions"]:
            t = raw["id"]
            obj, _, cat = raw["subject"].partition("#")
            action = dict(transition=t, step=sid, op=raw["op"], device=ref(raw["actor"]),
                          subject=ref(obj), behavior=raw["behavior_id"], units=raw["units"],
                          source=ref(raw["from_loc"]), target=ref(raw["to_loc"]))
            require(all(mapped[t][k] == v for k, v in action.items() if k != "step"),
                    f"{t} v10 and v3 disagree")
            action.update(category=cat, batches=mapped[t]["batches"])
            for key in ("angle_deg", "row", "columns", "grips", "grip_size", "tool_role",
                        "grasp_regions", "process_kinds", "positioning_only"):
                if key in raw:
                    action[key] = raw[key]
            if raw.get("partner"):
                action["partner"] = ref(raw["partner"])
            ops.append(action)
    require(len(ops) == len(mapped) == len(q["operations"]) == len({t["transition"] for t in ops}),
            "Transition count mismatch")
    return steps, ops, ref


def source(case):
    if case not in BASE_CASES:
        from .transfer import variant
        return variant(case)
    sid = case.split("-")[0]
    layout = "variation-01" if case.endswith("-low") else "original"
    path = SCENES / sid
    u = V3 / sid / "upstream"
    v = V10 / sid / "deterministic"
    p = V3 / sid / layout / "Ours"
    order, plan, execution, imap = [read(u / (n + ".json"))
                                    for n in ("input", "steps", "execution", "id-map")]
    q = read(p / "request.json")
    selection = read(p / "points.json")
    scene = read(path / "scene.json")
    goal = read(path / "task-spec.json")
    hashes = q["input_hashes"]
    require(all(k == sid for k in (plan["scene_id"], q["scene"], scene["id"], order["scene_id"],
                                   imap["scene_id"], goal["scene_id"])), "Scene name mismatch")
    require(plan["order_complete"] and plan["valid"], "Incomplete upstream plan")
    if (v / "stage1/status.json").exists():
        require(read(v / "stage1/status.json")["steps_sha256"] == hashes["steps"] and
                read(v / "input.json") == order, "v10 input changed")
    require(sha(plan) == hashes["steps"] and sha(execution) == hashes["execution"],
            "Plan or per-batch record changed")
    require(cached_sha(u / "id-map.json") == hashes["id_map"], "ID map changed")
    require(cached_sha(path / scene["model"]) == scene["model_sha256"] == hashes["model"], "GLB changed")
    require(all(cached_sha(p / k) == h for k, h in q["frozen_files"].items()), "Geometry files changed")
    require(selection["candidate_sha256"] == q["candidate_sha256"]
            and selection["geometry_feasible"] == q["geometry_feasible"], "Candidate changed")
    devices, files = contracts(path, scene)
    steps, ops, ref = project(plan, q, imap["entities"])
    pts = []
    for pt in selection["points"]:
        item = {k: pt[k] for k in ("id", "step", "transition", "role", "frame", "origin",
                                    "position_m", "orientation_xyzw", "angle_deg", "axis_position_m",
                                    "stroke_m", "tool", "slot", "batches") if k in pt}
        item.update({k: ref(pt[k]) for k in ("actor", "reference", "source", "target")
                     if isinstance(pt.get(k), str)})
        pts.append(item)
    require({v["transition"] for v in ops} <= {pt["transition"] for pt in pts}, "Missing point evidence")
    require(all(v["behavior"] in devices[v["device"]]["skills"] for v in ops),
            "Upstream skill not published by the bound device")
    # The only fields projected from the goal are the ordered identity lists.
    identities = {k: goal["expected"][k] for k in ("material_ids", "pallet_ids")}
    # Remove the upstream response-format clause. Preserve the complete input digest.
    instruction = order["instruction"].split("请给出满盘")[0]
    inputs = Inputs(case, sid, instruction, scene.get("runtime_profile", "conveyor-cell"),
                    plan["batches"], identities, scene.get("drive_groups", {}), scene["environment"],
                    scene.get("initial", {}), devices, steps, ops, pts, q["bindings"], q["axis"],
                    q["push"], q["slot_ids"], q["stock"], q["change"],
                    [] if q["geometry_feasible"] else selection["errors"] or [{"check": "geometry"}],
                    dict(hashes, scene=cached_sha(path / "scene.json"), order=sha(order),
                         candidate=q["candidate_sha256"], contracts=sha(files), request=sha(q)))
    return Fixture(inputs, goal, path, layout, {})
