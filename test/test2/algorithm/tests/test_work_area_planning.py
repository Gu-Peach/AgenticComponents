"""用变形输入、人工格式样例和历史正反例核对共同观测、证据与阶段交接，不访问模型服务。"""
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from project_paths import ALGORITHM, DATASET, SOURCE
from dataset_versions import source_dataset
from entity_labels import dataset_labels
from stage1.experiment import REGISTRY, SCENES, load_order
from stage1.planner import make_request, project_scene, read_json
from stage1.validation import inspect_plan, route_projection
from stage1.route_schema import validate_device_route
from stage2.intent import check_intent, instruction_request, instruction_task
from stage2.rules.motion.shared_pallet_stop import SortingCell


def example(sid):
    obj=read_json(ALGORITHM/f"docs/examples/stage1/{sid}/plan.json")
    return {k:v for k,v in obj.items() if k not in ("provenance","scene_id","task_id")}


class WorkAreaTests(unittest.TestCase):
    def test_fixture_and_workpiece_roles(self):
        """固定台面能承接工件，普通工件与工具仍只作载荷。"""
        scene=read_json(DATASET.parent/"S09/scene.json")
        ref=dataset_labels(DATASET.parent/"S09",scene).ref
        route={"id":"support","subject":"工件在支承面交接","devices":[ref("Bench"),ref("Stand")],"after":[]}
        validate_device_route({"routes":[route]},scene)
        for material in ("Wheel","Fastener"):
            with self.assertRaises(ValueError):
                validate_device_route({"routes":[{**route,"devices":[ref(material)]}]},scene)

    def test_identical_scene_projection_for_every_pair_and_methods(self):
        """逐场比较实际消息、图像字节与评测元信息的隔离。"""
        registry=read_json(REGISTRY)
        systems=set()
        for sid in SCENES:
            ds=DATASET.parent/sid
            orders=[load_order(ds,v,registry) for v in ("deterministic","vague")]
            requests=[make_request(ds,o["instruction"],"offline")[1]["messages"] for o in orders]
            systems.update(m[0]["content"] for m in requests)
            a,b=(m[1]["content"] for m in requests)
            self.assertEqual(a[1:],b[1:])
            texts=[json.loads(parts[0]["text"]) for parts in (a,b)]
            for text,order in zip(texts,orders):
                self.assertEqual(text.pop("instruction"),order["instruction"])
                self.assertNotIn(order["task_id"],str(text))
            self.assertEqual(*texts)
            _,baseline=make_request(ds,orders[0]["instruction"],"offline",method="route-only")
            self.assertEqual(requests[0][1],baseline["messages"][1])
        self.assertEqual(len(systems),1)
        ds=DATASET.parent/"S12"
        src=read_json(ds/"tasks.json")[0]
        changed={**src,"task_id":"renamed","requirements":{"all":["sentinel"]}}
        with patch("stage1.experiment.read_json",return_value=[changed]):
            variant=load_order(ds,"deterministic",registry)
        self.assertEqual(make_request(ds,src["instruction"],"offline")[1],
                         make_request(ds,variant["instruction"],"offline")[1])

    def test_carrier_capacity_and_mutant_occupancy(self):
        """空盘容量与当前装载分开，重复绑定即报错。"""
        scene=read_json(DATASET.parent/"S16/scene.json")
        observed=project_scene(scene)
        ref=dataset_labels(DATASET.parent/"S16",scene).ref
        self.assertEqual(observed["entities"][ref("Pallet")]["capacity"],{"total":50,"by_material_template":{ref("Box"):48,ref("Pad"):2}})
        self.assertEqual(observed["carriers"]["P01"]["bindings"],[])
        scene=read_json(DATASET/"scene.json")
        bindings=scene["carriers"]["P01"]["bindings"]
        self.assertEqual(len(bindings),12)
        bindings[1]["material"]=bindings[0]["material"]
        with self.assertRaises(ValueError):
            project_scene(scene)

    def test_graphs_and_evidence(self):
        """拒绝伪造接缝、不可见的视觉依据、虚构能力和无效前序。"""
        for sid in ("S01","S16"):
            self.assertEqual(inspect_plan(example(sid),read_json(source_dataset(sid)/"scene.json"),"work-areas")["errors"],[])
        source=example("S01")
        scene=read_json(source_dataset("S01")/"scene.json")
        for kind in ("edge","hidden","capability","cycle","shared"):
            plan=copy.deepcopy(source)
            if kind=="edge":
                plan["transport_chains"][0]["evidence"][0]["connection"]="C1-C2"
            elif kind=="hidden":
                plan["transport_chains"][0]["evidence"][0]["views"]=["top"]
            elif kind=="capability":
                plan["work_areas"][0]["device_skills"]["R1"]=["未知能力"]
            elif kind=="cycle":
                plan["routes"][0]["after"]=["empty"]
            else:
                plan["links"][0]["via"]=["R1"]
            self.assertTrue(inspect_plan(plan,scene,"work-areas")["errors"],kind)

    def test_old_and_split_handoff_and_mutants(self):
        """共享停位接受两种合法分段、保留交付点来源；换名保持有效，错接和漏段被拒。"""
        folder=ALGORITHM/"results/S01"
        ds=source_dataset("S01")
        scene=read_json(ds/"scene.json")
        task,=read_json(ds/"tasks.json")
        intent=read_json(folder/"stage2/intent.json")["intent"]
        check_intent(intent,scene,task,read_json(folder/"stage1/S01-route.json"))
        route=route_projection(example("S01"))
        intent["inbound"]["route"]="in"
        intent["empty"]["route"]="empty"
        for b in intent["branches"]:
            suffix=b["category"].lower()
            b["route"]="sort-"+suffix
            b["delivery_route"]="out-"+suffix
        check_intent(intent,scene,task,route)
        cell=SortingCell(SOURCE,intent,task)
        points=cell.process_points(.8)
        self.assertTrue(all(p["route"].startswith("out-") for p in points if p["id"].endswith(".exit_stop")))
        self.assertTrue(all(p["route"].startswith("sort-") for p in points if p["id"].endswith(".pick_tcp")))
        for old in route["routes"]:
            old["id"]="renamed-"+old["id"]
            old["after"]=["renamed-"+x for x in old["after"]]
        for entry in [intent["inbound"],intent["empty"],*intent["branches"]]:
            for k in ("route","delivery_route"):
                if k in entry: entry[k]="renamed-"+entry[k]
        check_intent(intent,scene,task,route)
        for mutation in ("out","after","device","inbound"):
            bad=copy.deepcopy(route)
            if mutation=="out": bad["routes"][3]["devices"]=["C3"]
            if mutation=="after": bad["routes"][3]["after"]=["renamed-sort-b"]
            if mutation=="device": bad["routes"][1]["devices"]=["R1","C3"]
            if mutation=="inbound": bad["routes"][0]["devices"].pop()
            with self.assertRaises(ValueError):
                check_intent(intent,scene,task,bad)
        raw=instruction_request(scene,task["instruction"],route,"offline")
        self.assertNotIn("requirements",raw["messages"][1]["content"])
        vague,=read_json(ds/"tasks.vague.json")
        choices={"pallet_count":3,"sorting_stops_per_pallet":1,"deliveries_per_item":1,
                 "evidence":{"pallet_count":"分拣三盘来料","sorting_stops_per_pallet":"每盘只停一次",
                             "deliveries_per_item":"每件只交付一次"}}
        new=instruction_task(scene,{**vague,"requirements":{"wrong":"ignored"}},{"order_constraints":choices})
        self.assertEqual(new["requirements"]["items_per_pallet"],{"A":6,"B":6})
