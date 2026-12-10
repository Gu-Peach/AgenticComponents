"""检查设备照片、任务与工作台模型的编号一致性，以及编号转换前后的物理结果。"""

import base64
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from entity_labels import PREFIX, dataset_labels, make_label_map
from project_paths import DATASET, SOURCE
from artifact_io import save
from stage1.capture_views import annotated_image, material_examples
from stage1.planner import make_request
from stage1.route_schema import validate_device_route
from stage1.prepare_scene import collect_scene, read_json
from stage2.catalog_points import geometry_catalog, make_experiment
from stage2.intent import check_intent, instruction_request
from stage2.rules.motion.shared_pallet_stop import SortingCell
from stage2.rules.motion.warehouse_axes import warehouse_targets


class EntityLabelTests(unittest.TestCase):
    def test_all_published_entities_and_actual_image_bytes(self):
        for index in range(1, 19):
            sid = f"S{index:02}"
            with self.subTest(scene=sid):
                ds = DATASET.parent / sid
                scene = read_json(ds / "scene.json")
                labels = dataset_labels(ds, scene)
                original, *_ = collect_scene(SOURCE.parent / sid)
                self.assertEqual(make_label_map(original), labels.record)
                restored = labels.reversed().scene(scene)
                restored.pop("views")
                self.assertEqual(restored, original)
                numbers = defaultdict(list)
                for identity, entity in scene["instances"].items():
                    prefix = "J" if entity["asset_kind"] == "fixture" else PREFIX[entity["device_type"]]
                    self.assertRegex(identity, f"^{prefix}[1-9][0-9]*$")
                    self.assertEqual(entity["instance_id"], identity)
                    numbers[prefix].append(int(identity[1:]))
                for values in numbers.values():
                    self.assertEqual(sorted(values), list(range(1, len(values) + 1)))
                for name in ("tasks.json", "tasks.vague.json"):
                    (order,) = read_json(ds / name)
                    _, request = make_request(ds, order["instruction"], "offline")
                    parts = request["messages"][1]["content"]
                    observation = json.loads(parts[0]["text"])
                    self.assertEqual(
                        set(observation), {"instruction", "entities", "skills", "connections", "carriers"}
                    )
                    self.assertEqual(set(observation["entities"]), set(scene["instances"]))
                    for key, item in observation["entities"].items():
                        if key.startswith(("W", "J", "P")):
                            name = item["display_name"]
                            self.assertEqual(name, scene["instances"][key]["display_name"])
                            self.assertRegex(name, r"[\u4e00-\u9fff]")
                        if key.startswith("J"):
                            self.assertEqual(item["device_type"], "workbench")
                            self.assertNotIn("skill_ref", item)
                    for carrier in observation["carriers"].values():
                        for binding in carrier["bindings"]:
                            material = observation["entities"][binding["prototype_ref"]]
                            self.assertEqual(binding["material_name"], material["display_name"])
                    for i, view in enumerate(scene["views"]):
                        png = base64.b64decode(parts[2 + i * 2]["image_url"]["url"].split(",")[1])
                        self.assertEqual(png, (ds / view["image"]).read_bytes())
                        self.assertEqual(sha256(png).hexdigest(), view["sha256"])
                        self.assertLessEqual(
                            {v["instance_id"] for v in view["visible"]}, set(scene["instances"])
                        )
                        materials = [row for row in view["visible"]
                                     if scene["instances"][row["instance_id"]]["device_type"] == "workpiece"]
                        marked = [r["instance_id"] for r in materials if r["material_representative"]]
                        visible_kinds = {scene["instances"][r["instance_id"]]["display_name"] for r in materials}
                        self.assertCountEqual([scene["instances"][k]["display_name"] for k in marked], visible_kinds)
                        self.assertEqual(set(marked), {k for k, v in observation["entities"].items()
                                                       if view["view"] in v.get("marked_views", [])})
                        if sid == "S11":
                            self.assertEqual(len(marked), 3)

    def test_assembly_materials_and_workbenches_reach_both_model_inputs(self):
        """核对实际两阶段请求，尤其是支架、紧固工具与五种物料的对应关系。"""
        ds = DATASET.parent / "S09"
        task, = read_json(ds / "tasks.json")
        scene, request = make_request(ds, task["instruction"], "offline")
        first = json.loads(request["messages"][1]["content"][0]["text"])["entities"]
        expected = {"W1":"轮毂隔套", "W2":"摩托车轮毂", "W3":"摩托车制动盘", "W4":"摩托车驱动齿轮",
                    "W5":"轮毂紧固工具", "J1":"工作台", "J2":"紧固工具支架"}
        self.assertEqual({key:first[key]["display_name"] for key in expected}, expected)
        route = {"routes":[{"id":"transfer", "subject":"取用工具", "devices":["J2","R1","J1"], "after":[]}]}
        validate_device_route(route, scene)
        with self.assertRaises(ValueError):
            validate_device_route({"routes":[{**route["routes"][0], "devices":["W5"]}]}, scene)
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            save(folder/"stage1/S09-route.json", route)
            *_, observation, _ = make_experiment(ds, SOURCE.parent/"S09", task, folder, None)
        for key, name in expected.items():
            self.assertEqual(observation["named_entities"][key],
                             {"device_type":first[key]["device_type"], "display_name":name})
        sorter = read_json(DATASET/"scene.json")
        payload = instruction_request(sorter, "分拣一盘来料", {"routes":[]}, "offline")
        self.assertEqual(json.loads(payload["messages"][1]["content"])["instances"]["W1"]["display_name"],
                         sorter["instances"]["W1"]["display_name"])

    def test_legend_names_hidden_material_without_creating_a_visible_anchor(self):
        """固定支架显示工作台类型；隐藏模板只进清单，不参与网格可见性。"""
        entities = {"J2":{"device_type":"workbench","asset_kind":"fixture","display_name":"紧固工具支架"},
                    "W1":{"device_type":"workpiece","asset_kind":"device","display_name":"轮毂隔套"},
                    "W2":{"device_type":"workpiece","asset_kind":"material_prefab","display_name":"摩托车轮毂"},
                    "W3":{"device_type":"workpiece","asset_kind":"device","display_name":"轮毂隔套"},
                    "W4":{"device_type":"workpiece","asset_kind":"material_prefab","display_name":"摩托车轮毂"}}
        ids = np.zeros((100,120), dtype=int)
        ids[60:70,40:50] = 1
        ids[65:75,75:85] = 2
        ids[85:87,80:82] = 3
        with patch.object(ImageDraw.ImageDraw, "text", autospec=True) as draw_text:
            _, visible = annotated_image("top", np.zeros((100,120,3),dtype=np.uint8), ids,
                                         ["J2","W1","W3"], entities, "S09", source_names=False)
        words = [call.args[2] for call in draw_text.call_args_list]
        self.assertIn("J2   工作台（紧固工具支架）", words)
        self.assertIn("W1   轮毂隔套", words)
        self.assertLess(words.index("其他物料（本视图未标点）"), words.index("W2   摩托车轮毂"))
        self.assertFalse(any("W3" in word or "W4" in word for word in words))
        self.assertEqual([row["instance_id"] for row in visible], ["J2", "W1", "W3"])
        self.assertEqual([row.get("material_representative") for row in visible], [None, True, False])

    def test_same_piece_across_views_and_occlusion(self):
        """两图优先用同一件，互相遮挡时允许选不同实物，完全不可见时只保留一个编号。"""
        kinds = {"W1":"门板", "W2":"门板", "W3":"门板", "W4":"左支架", "W5":"左支架", "W6":"齿轮", "W7":"齿轮"}
        instances = {k:{"display_name":kind,"device_type":"workpiece","asset_kind":"device"} for k,kind in kinds.items()}
        views = {"top":{"W1":500,"W2":3,"W3":40,"W4":50}, "oblique":{"W2":400,"W3":40,"W5":12}}
        chosen = material_examples(instances, {}, views)
        self.assertEqual(chosen["top"], {"门板":"W3","左支架":"W4","齿轮":"W6"})
        self.assertEqual(chosen["oblique"], {"门板":"W3","左支架":"W5","齿轮":"W6"})

    def test_loaded_material_anchor_is_on_one_physical_piece(self):
        """同模板的两件实物占用不同网格，图上只画 W 编号并保存被选实物的身份。"""
        instances = {"W1":{"display_name":"活塞","device_type":"workpiece","asset_kind":"material_prefab"}}
        samples = {"M01_01":"W1","M01_02":"W1"}
        top_pixels = {"M01_01":400,"M01_02":100}
        choices = material_examples(instances,samples,{"top":top_pixels,"oblique":{"M01_02":10}})
        self.assertEqual(choices["top"], choices["oblique"])
        ids = np.zeros((100,120), dtype=int)
        ids[60:80,20:40] = 1
        ids[75:85,90:100] = 2
        with patch.object(ImageDraw.ImageDraw, "text", autospec=True) as draw_text:
            _, visible = annotated_image("top",np.zeros((100,120,3),dtype=np.uint8),ids,
                                         list(samples),instances,"test",source_names=False,
                                         sample_entities=samples,examples=choices["top"])
        item, = visible
        self.assertEqual((item["instance_id"],item["sample_id"],item["visible_pixels"]), ("W1","M01_02",100))
        x,y = item["anchor_px"]
        self.assertEqual(ids[y,x],2)
        words = [call.args[2] for call in draw_text.call_args_list]
        self.assertEqual(words.count("W1"),1)
        self.assertEqual(words.count("W1   活塞"),1)

    def test_distinct_namespaces_and_mismatched_images(self):
        ds = DATASET.parent / "S02"
        labels = dataset_labels(ds)
        self.assertEqual(
            labels.text("从S1A到S1B，再到C1.exit"),
            f"从{labels.ref('S1A')}到{labels.ref('S1B')}，再到{labels.ref('C1')}.exit",
        )
        cut = dataset_labels(DATASET.parent / "S17")
        self.assertEqual(cut.text("A、B、C 三种切件"), "A、B、C 三种切件")
        self.assertEqual(
            cut.record_refs({"category": "A", "material_template": "A"}),
            {"category": "A", "material_template": cut.entities["A"]},
        )
        with TemporaryDirectory() as scratch:
            folder = Path(scratch)
            (folder / "scene.json").write_bytes((ds / "scene.json").read_bytes())
            (folder / "top.png").write_bytes((ds / "oblique.png").read_bytes())
            with self.assertRaisesRegex(ValueError, "视图与场景编号"):
                make_request(folder, "处理来料", "offline")

    def test_sorting_points_and_warehouse_axes_retain_their_physical_owners(self):
        scene = read_json(DATASET / "scene.json")
        labels = dataset_labels(DATASET, scene)
        (task,) = read_json(DATASET / "tasks.json")
        native_intent = {
            "inbound": {
                "route": "in",
                "origin": "F1.work",
                "entry": "C1.entry",
                "pass": ["C1.exit", "C2.entry"],
                "stop_on": "C2",
                "mode": "search",
            },
            "branches": [
                {"route": "gray", "category": "A", "robot": "R1", "place": "C4.entry", "deliver": "C4.exit"},
                {"route": "brown", "category": "B", "robot": "R2", "place": "C3.entry", "deliver": "C3.exit"},
            ],
            "empty": {"route": "empty", "deliver": "C2.exit"},
        }
        route = labels.routes(
            {
                "routes": [
                    {"id": "in", "subject": "满盘", "devices": ["F1", "C1", "C2"], "after": []},
                    {"id": "gray", "subject": "灰件", "devices": ["R1", "C4"], "after": ["in"]},
                    {"id": "brown", "subject": "棕件", "devices": ["R2", "C3"], "after": ["in"]},
                    {"id": "empty", "subject": "空盘", "devices": ["C2"], "after": ["gray", "brown"]},
                ]
            }
        )
        intent = labels.record_refs(native_intent)
        check_intent(intent, scene, task, route)
        cell = SortingCell(SOURCE, intent, task, labels)
        native_cell = SortingCell(SOURCE, native_intent, labels.reversed().record_refs(task))
        self.assertEqual(
            cell.process_points(0.8),
            [{**labels.record_refs(p), "id": labels.ref(p["id"])} for p in native_cell.process_points(0.8)],
        )

        source = SOURCE.parent / "S06"
        ds = DATASET.parent / "S06"
        labels = dataset_labels(ds)
        typed = read_json(ds / "scene.json")
        native, *_ = collect_scene(source)
        plan = {"routes": [{"id": "in", "subject": "入库", "devices": ["T1", "L1"], "after": []}]}
        uses = [{"route": "in", "uses": [{"point_ids": ["STORE.slot1"]}]}]
        points, _, bundle = geometry_catalog(native, source)
        original = warehouse_targets(native, bundle, plan, uses, points)
        self.assertEqual(len(original), 1)
        catalog, _, bundle = geometry_catalog(typed, source, labels)
        actual = warehouse_targets(
            typed, bundle, labels.routes(plan), labels.record_refs(uses), catalog, labels
        )
        self.assertEqual(actual, labels.record_refs(original))
