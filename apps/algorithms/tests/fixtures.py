"""Construct the workcell from the same catalogue identities as the browser."""

from algorithms.contracts import PUBLIC, read
from algorithms.scene.assembly import catalog, COORD


def workcell():
    models = catalog()
    defs, rows = [], []
    for key, alias, pos, rot in [
        ("robot_UR10", "arm-1", [0, 0, 0], [0, 0, 0]),
        ("Conveyor_aankws", "in-1", [-0.160371, 0, -0.647548], [0, 0, 0]),
        ("engine_block", "part-1", [-0.310371, 0.7, -0.647548], [0, 1.5707963267948966, 0]),
    ]:
        e = models[key]
        defs.append(
            {
                "specId": key,
                "revision": e["revision"],
                "deviceType": e["deviceType"],
                "asset": {"assetId": "sha256-" + e["modelSha256"], "sha256": e["modelSha256"]},
            }
        )
        rows.append(
            {
                "instanceId": alias,
                "specId": key,
                "specRevision": e["revision"],
                "transform": {"position": pos, "rotation": rot, "scale": [1, 1, 1]},
                "paramOverrides": {"mass_kg": 1} if alias == "part-1" else {},
            }
        )
    return {
        "sceneId": "casting-demo",
        "name": "缸体输送抓放",
        "coordinate_system": COORD,
        "revision": 1,
        "definitions": defs,
        "instances": rows,
        "connections": [],
    }
