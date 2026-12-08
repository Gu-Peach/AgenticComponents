"""核验主路线图的证据范围：所画点必须属于引用段的世界系点表，分度与出货弯道按登记几何绘制。"""
import copy
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from stage2.main_route_views import automatic_flows, belt_bend, check_flows, flow_selection, segment_geometry
from stage1.prepare_scene import read_json
from project_paths import RESULTS, SOURCE


class MainRouteViewTests(unittest.TestCase):
    def test_catalog_flows_use_world_points_from_their_cited_segments(self):
        """逐场核对图示选点的输入指纹及其与路线段的绑定。"""
        for i in range(2, 19):
            scene = f"S{i:02}"
            with self.subTest(scene=scene):
                folder = RESULTS / scene
                plan = read_json(folder / "stage1" / f"{scene}-route.json")
                result = read_json(folder / "stage2/result.json")
                spec = flow_selection(folder / "stage2", result, plan)
                self.assertEqual(spec, read_json(folder / "stage2/main-route.json"))
                self.assertTrue(check_flows(spec, result, plan))

    def test_rejects_local_grip_and_keeps_independent_infeeds_separate(self):
        """验证局部抓点不能直接画到世界系图上，独立供料支路也不会被自动串接。"""
        folder = RESULTS / "S12"
        plan = read_json(folder / "stage1/S12-route.json")
        result = read_json(folder / "stage2/result.json")
        spec = read_json(folder / "stage2/main-route.json")
        bad = copy.deepcopy(spec)
        bad["flows"][0]["paths"][0].append(next(p["id"] for p in result["points"] if p["frame"] == "material_local_m"))
        with self.assertRaisesRegex(ValueError, "outside the cited segments"):
            check_flows(bad, result, plan)
        auto = automatic_flows(result, plan)
        self.assertTrue(check_flows(auto, result, plan))
        self.assertFalse(any({"F1.out", "F2.out"} <= set(path) for f in auto["flows"] for path in f["paths"]))

    def test_return_index_continues_around_rotor_and_outlet_follows_bend(self):
        """核对正向分度来回两段的中途位置，以及出货弯道的起止点和半径。"""
        points = {p["id"]: p for p in read_json(RESULTS / "S08/stage2/result.json")["points"]}
        bundle = read_json(SOURCE.parent / "S08/.generated/scene.bundle.json")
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
