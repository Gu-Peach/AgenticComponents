from scipy.spatial.transform import Rotation
import numpy as np
from algorithms.contracts import require


def industrial_points(p, kind):
    scene = p.scene
    if kind not in ("load", "unload", "empty_bin", "machine", "handoff"):
        from .lines import resolve_line

        resolve_line(p, kind)
    from .lines import special_path

    for t in p.problem["operations"]:
        if special_path(p, t):
            continue
        if not t.get("slots"):
            p.collect(t)
            continue
        cart = p.roles["carrier"]
        machine = scene.devices[cart]
        ref = t["station"]
        origin = np.array(p.resolve(ref))
        rotation = Rotation.from_quat(machine["geometry"]["world_rotation"])
        fill = t.get("fill")
        endpoint = t["from_loc"] if fill else t["to_loc"]
        endpoints = [endpoint]
        if kind == "wrap" and t["subject"] == "box":
            side = next(row for row in p.roles["line"]["sides"] if row["robot"] == t["actor"])
            endpoints = [buffer + ".pick" for buffer in side["buffers"]]
            require(len(endpoints) > 0, "POINT_MISSING", "当前码垛支路未配置缓存带")
            p.bindings.setdefault("slot_sources", {})[ref] = {}
        anchors = [p.add(t, "source" if fill else "target", p.resolve(e), e) for e in endpoints]
        for ordinal, slot in enumerate(t["slots"]):
            # The packaging gripper receives four cartons from a buffer per pick.
            index = (ordinal // 4) % len(anchors)
            static = anchors[index]
            if kind == "wrap" and t["subject"] == "box":
                p.bindings["slot_sources"][ref][slot] = endpoints[index]
            loc = machine["locations"][cart + "." + slot]
            require(loc.get("frame") == "carrier_local_m", "POINT_MISSING", "槽位参考系无效 · " + slot)
            point = origin + rotation.apply(loc["position"])
            pos = p.add(
                t,
                "slot_place" if fill else "slot_pick",
                point,
                cart + "." + slot,
                "carrier_local_m",
                slot=slot,
            )
            p.link(t, static if fill else pos, pos if fill else static)
