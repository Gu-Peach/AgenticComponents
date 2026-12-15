"""核验主路线图的证据范围：所画点必须属于引用段的世界系点表，分度与出货弯道按登记几何绘制。"""
import copy
from collections import defaultdict
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from artifact_io import fingerprint, save
from stage2.catalog_points import geometry_catalog
from stage2.main_route_views import automatic_flows, belt_bend, check_flows, flow_selection, segment_geometry
from stage1.prepare_scene import read_json
from project_paths import DATASET, SOURCE


def catalog(scene):
    """从现行设备契约生成点表，避免依赖某次实验留下的图和模型答复。"""
    return geometry_catalog(read_json(DATASET.parent / scene / "scene.json"), SOURCE.parent / scene)


def route_inputs(scene, points, paths):
    """每组已知点构成独立段，使用绘图接口所需的最少字段。"""
    routes, segments = [], []
    for key, ids in paths.items():
        devices = list(dict.fromkeys(points[p]["owner"] for p in ids))
        routes.append({"id": key, "devices": devices})
        segments.append({"route": key, "uses": [{"point_ids": ids}]})
    rows = [dict(points[p], id=p) for ids in paths.values() for p in ids]
    return {"routes": routes}, {"scene_id": scene, "points": rows, "segments": segments}


class MainRouteViewTests(unittest.TestCase):
    def test_catalog_flows_use_world_points_from_their_cited_segments(self):
        """逐场核对图示选点的输入指纹及其与路线段的绑定。"""
        with TemporaryDirectory() as tmp, patch("stage2.main_route_views.RESULTS", Path(tmp)):
            for i in range(2, 19):
                scene = f"S{i:02}"
                with self.subTest(scene=scene):
                    points, _, _ = catalog(scene)
                    paths = defaultdict(list)
                    for key, p in points.items():
                        if p["frame"] == "scene_world_m" and p["method"] == "registered" and not key.endswith(".home"):
                            paths[p["owner"]].append(key)
                    plan, result = route_inputs(scene, points, paths)
                    flows = [{"label": k, "routes": [k], "paths": [v]} for k, v in paths.items()]
                    expected = {"scene_id": scene, "route_sha256": fingerprint(plan),
                                "result_sha256": fingerprint(result), "flows": flows, "highlights": []}
                    self.assertTrue(flows)
                    save(Path(tmp) / scene / "stage2/main-route.json", expected)
                    spec = flow_selection(Path(tmp), result, plan)
                    self.assertEqual(spec, expected)
                    self.assertEqual(check_flows(spec, result, plan), {p["id"] for p in result["points"]})
                    # 任一输入指纹变化都必须放弃原选点，重新按当前用途生成流向。
                    for source in (plan, result):
                        source["revision"] = 2
                        self.assertEqual(flow_selection(Path(tmp), result, plan), automatic_flows(result, plan))
                        del source["revision"]

    def test_rejects_local_grip_and_keeps_independent_infeeds_separate(self):
        """验证局部抓点不能直接画到世界系图上，独立供料支路也不会被自动串接。"""
        points, _, _ = catalog("S12")
        grip = next(k for k, p in points.items() if p["frame"] == "material_local_m")
        plan, result = route_inputs("S12", points, {"a": ["F1.out", "C1.entry", grip], "b": ["F2.out", "C4.entry"]})
        auto = automatic_flows(result, plan)
        self.assertEqual(check_flows(auto, result, plan), {"F1.out", "C1.entry", "F2.out", "C4.entry"})
        self.assertFalse(any({"F1.out", "F2.out"} <= set(path) for f in auto["flows"] for path in f["paths"]))
        for invalid in (grip, "F2.out"):
            bad = copy.deepcopy(auto)
            bad["flows"][0]["paths"][0].append(invalid)
            with self.assertRaisesRegex(ValueError, "outside the cited segments"):
                check_flows(bad, result, plan)

    def test_return_index_continues_around_rotor_and_outlet_follows_bend(self):
        """核对正向分度来回两段的中途位置，以及出货弯道的起止点和半径。"""
        points, _, bundle = catalog("S08")
        indexer = {d["instance_id"]: d for d in bundle["devices"] if d["contract"]["device_type"] == "rotary_table"}
        a, b = points["T1.slot1@0deg"], points["T1.slot1@180deg"]
        outbound, inbound = (segment_geometry(p, q, indexer, None) for p, q in ((a,b),(b,a)))
        np.testing.assert_allclose(outbound[[0,-1]], [a["position_m"], b["position_m"]], atol=1e-8)
        np.testing.assert_allclose(inbound[[0,-1]], [b["position_m"], a["position_m"]], atol=1e-8)
        self.assertGreater(np.linalg.norm(outbound[len(outbound)//2] - inbound[len(inbound)//2]), .9)
        env = read_json(SOURCE.parent / "S18/scene.json")["environment"]
        geometry = next(e["exit_geometry"] for e in env if "exit_geometry" in e)
        path = belt_bend(geometry)
        np.testing.assert_allclose(path[[0,1,-1]], [geometry[k] for k in ("ramp_start","bend_start","bend_end")])
        radius = np.linalg.norm(path[1:, [0,2]] - np.asarray(geometry["bend_center"])[[0,2]], axis=1)
        np.testing.assert_allclose(radius, radius[0])
