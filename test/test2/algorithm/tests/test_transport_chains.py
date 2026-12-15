"""验证链路口径、历史首答兼容、原图册的离线重评，以及真实的主支线错误。"""
import copy
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ALGORITHM=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ALGORITHM))
from main import main
from project_paths import DATASET, SOURCE
from dataset_versions import source_dataset
from entity_labels import dataset_labels
from stage1.experiment import EXAMPLES
from stage1.planner import CHAIN_METHOD, make_request, read_json, system_text
from stage1.transport import EXACT_MAIN_VERSION, inspect_transport


def line(n,*devices):
    return {"id":f"l{n}","name":f"线{n}","role":"branch" if n else "main","devices":list(devices)}


def link(n,parent,child,a,b=None,flow="out"):
    return {"id":f"j{n}","from":f"l{parent}","to":f"l{child}","via":[a,b] if b else [a],"flow":flow}


def s02_plan():
    """重现问题中的原始输出，三条供应支线在父线上的挂点与明确预期一致。"""
    p={"selected_devices":["R1","R2","R3"],"transport_chains":[line(0,"C1","C2","C3","C4","C5")],
       "links":[],"routes":[{"id":"r","subject":"六个托盘","devices":["C1"],"after":[]}],"unresolved":[]}
    for i in (1,2,3):
        p["transport_chains"].append(line(i,f"F{i}",f"S{i}A",f"S{i}B"))
        p["links"].append(link(i,0,i,f"C{i+1}",f"S{i}B","out"))
    return p


class TransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scenes={s:read_json(source_dataset(s)/"scene.json") for s in ("S01","S02")}
        cls.expected=read_json(EXAMPLES)

    def test_s02_grades_only_declared_chain_and_parent_anchors(self):
        expected=copy.deepcopy(self.expected["S02"])
        for b in expected["bindings"]:
            b["flow"]="in"  # 旧协议含此附注，几何与方向都不参与链路评分。
        p=s02_plan()
        scene={"instances":self.scenes["S02"]["instances"]}
        check=inspect_transport(p,scene,expected)
        self.assertIs(check["passed"],True)
        self.assertEqual(check["errors"],[])
        self.assertEqual([j["anchor"] for j in check["links"]],["C2","C3","C4"])
        # 改变方向、子端以及补充工艺字段，主线和挂点没有变化。
        p["links"][0]={"from":"l0","to":"l1","at":"C2"}
        p["routes"]=[{"id":"r","subject":"载荷","devices":["Pallet"],"after":[]}]
        self.assertTrue(inspect_transport(p,scene,expected)["passed"])
        self.assertFalse(inspect_transport(p,scene,expected)["route_valid"])
        p["transport_chains"][0]["devices"].reverse()
        self.assertTrue(inspect_transport(p,scene,expected)["passed"])

    def test_real_path_errors_and_unknown_reference(self):
        p=s02_plan()
        scene=self.scenes["S02"]
        self.assertIsNone(inspect_transport(p,scene)["passed"])
        for mutation in ("anchor","skip","duplicate","unknown","orphan","extra","cycle"):
            q=copy.deepcopy(p)
            if mutation=="anchor":q["links"][1]["via"][0]="C5"
            if mutation=="skip":q["transport_chains"][0]["devices"].remove("C2")
            if mutation=="duplicate":q["transport_chains"][2]["devices"].append("S1A")
            if mutation=="unknown":q["transport_chains"][1]["devices"].append("Pallet")
            if mutation=="orphan":q["links"].pop()
            if mutation=="extra":q["links"].append(link(4,0,3,"C1"))
            if mutation=="cycle":q["links"].append(link(4,1,2,"S1A","S2A"))
            result=inspect_transport(q,scene,self.expected["S02"])
            self.assertIs(result["passed"],False,mutation)
            self.assertTrue(result["errors"],mutation)
        wrong=copy.deepcopy(p)
        wrong["transport_chains"][1]["devices"].append("missing")
        self.assertIs(inspect_transport(wrong,scene)["passed"],False)

    def test_s01_pairings_agree_with_published_deliveries(self):
        scene=self.scenes["S01"]
        spec=read_json(SOURCE.parent/"S01/task-spec.json")
        deliveries=next(g["items"] for g in spec["all"] if g["kind"]=="category_deliveries")
        published={(item["handler"],item["target"].split(".")[0]) for item in deliveries}
        self.assertEqual({tuple(b["devices"]) for b in self.expected["S01"]["bindings"]},published)
        p={"transport_chains":[line(0,"C1","C2"),line(1,"R1","C4"),line(2,"R2","C3")],
           "links":[link(1,0,1,"C2"),link(2,0,2,"C2")]}
        self.assertTrue(inspect_transport(p,scene,self.expected["S01"])["passed"])
        p["transport_chains"][0]["devices"].insert(0,"F1")
        result=inspect_transport(p,scene,self.expected["S01"])
        self.assertTrue(result["passed"])
        self.assertEqual(result["expected_check"]["checks"][0]["supply_endpoint"]["target"],"C1.entry")
        self.assertFalse(inspect_transport(p,scene,self.expected["S01"],evaluation_version=EXACT_MAIN_VERSION)["passed"])
        p["transport_chains"][1]["devices"]=["R1","C3"]
        p["transport_chains"][2]["devices"]=["R2","C4"]
        self.assertFalse(inspect_transport(p,scene,self.expected["S01"])["passed"])

    def test_only_one_registered_supply_can_extend_its_receiving_end(self):
        entities={d:{"asset_kind":"device","device_type":"conveyor"} for d in ("beltA","beltB","beltC")}
        entities.update({d:{"asset_kind":"device","device_type":"material_source_station"} for d in ("sourceX","sourceY")})
        scene={"instances":entities,"environment":[{"kind":"finite_material_supply","source_device":"sourceX","target":"beltA.entry"}]}
        def matches(actual,expected=("beltA","beltB")):
            plan={"transport_chains":[line(0,*actual)],"links":[]}
            return inspect_transport(plan,scene,{"main":list(expected),"bindings":[]})["passed"]
        self.assertTrue(matches(["beltB","beltA","sourceX"]))
        self.assertTrue(matches(["beltA","beltB"],["sourceX","beltA","beltB"]))
        for bad in (["sourceX","beltB"], ["beltA","sourceX","beltB"], ["beltA","beltB","sourceX"],
                    ["sourceY","beltA","beltB"], ["sourceX","beltC","beltA","beltB"]):
            with self.subTest(bad=bad):
                self.assertFalse(matches(bad))

    def test_nested_links_are_matched_one_to_one(self):
        p=s02_plan()
        p["transport_chains"].append(line(4,"R1"))
        p["links"].append(link(4,4,1,"R1","S1B","in"))
        expected=copy.deepcopy(self.expected["S02"])
        expected["bindings"].append({"parent":"l1","at":"S1B","line":"l4"})
        result=inspect_transport(p,self.scenes["S02"],expected)
        self.assertTrue(result["passed"])
        self.assertEqual(result["transport_chains"][-1]["depth"],2)

    def test_necessary_paths_find_a_gap_without_promoting_a_partial_match(self):
        # 跨支线只使用绑定的父线设备。错过中间设备仍可作为确凿反例。
        p=s02_plan()
        expected={"required_paths":[["F1","S1A","S1B","C2"],["C3","C4"]]}
        check=inspect_transport(p,self.scenes["S02"],expected)
        self.assertIsNone(check["passed"])
        self.assertEqual(check["errors"],[])
        expected["required_paths"].append(["C1","C4"])
        check=inspect_transport(p,self.scenes["S02"],expected)
        self.assertIs(check["passed"],False)
        self.assertEqual(check["expected_check"]["checks"][-1]["missing"],[["C1","C4"]])

    def test_two_line_loading_accepts_core_belts_and_registered_representation(self):
        scene=read_json(source_dataset("S07")/"scene.json")
        expected=self.expected["S07"]
        for branch in (["C1","C2"],["F1","C1","C2"],["F1","C1","C2","R1"]):
            p={"transport_chains":[line(0,"F2","C5","C4","C3"),line(1,*branch)],
               "links":[link(1,0,1,"C4")]}
            self.assertIs(inspect_transport(p,scene,expected)["passed"],True)
            p["links"][0]["via"]=["C3"]
            self.assertIs(inspect_transport(p,scene,expected)["passed"],False)

    def test_all_authored_original_order_references_use_published_equipment(self):
        self.assertEqual(set(self.expected),{f"S{i:02}" for i in range(1,19)})
        for sid,spec in self.expected.items():
            scene=read_json(DATASET.parent/sid/"scene.json")
            spec=dataset_labels(DATASET.parent/sid,scene).reference(spec)
            devices={k for k,v in scene["instances"].items() if v["asset_kind"]=="fixture"
                     or (v["asset_kind"]=="device" and v["device_type"]!="workpiece")}
            cited=set(spec.get("main",[]))
            for path in spec.get("required_paths",[]):cited.update(path)
            for b in spec.get("bindings",[]):
                cited.add(b["at"])
                cited.update(b.get("devices",[]))
                for path in b.get("also_devices",[]):cited.update(path)
            self.assertLessEqual(cited,devices,sid)
            for ref in spec["basis"]["sources"]:
                name,_,number=ref.rpartition(":")
                lines=(SOURCE.parent/sid/name).read_text(encoding="utf-8-sig").splitlines()
                self.assertTrue(lines[int(number)-1].strip(),f"{sid}/{ref}")

    def test_offline_regrade_uses_same_receipts_and_updates_downstream(self):
        def sampled(endpoint,payload,timeout,*,capture):
            data=dataset_labels(DATASET.parent/"S02").record_refs(s02_plan())
            capture.update(content=json.dumps(data,ensure_ascii=False),request_id="offline-test")
            return data
        with TemporaryDirectory() as tmp, patch.dict(os.environ,VLM_MODEL="offline",VLM_ENDPOINT="https://offline.invalid"), \
                patch("paired_experiment.send_request",side_effect=sampled) as client:
            root=Path(tmp)/"run";stage=root/"S02/deterministic/stage1"
            main(["stage1","--method","transport-chains","--scenes","S02","--out",str(root)])
            method = read_json(root/"protocol.json")["methods"][CHAIN_METHOD]
            self.assertEqual(method["skill_file"], "docs/skills/plan-transport-chains/SKILL-guided.md")
            with ZipFile(root/"planner-source.zip") as archive:
                self.assertEqual(archive.read(method["skill_file"]), (ALGORITHM/method["skill_file"]).read_bytes())
            self.assertTrue(read_json(stage/"result.json")["passed"])
            self.assertFalse((root/"layout-evidence.json").exists())
            body=stage/"attempt-1/response.txt"
            original=(body.read_bytes(),(stage/"attempt-1/receipt.json").read_bytes(),(root/"protocol.json").read_bytes())
            # 历史的订单覆盖表可以含待核条件，链路对照不读取该评分。
            (root/"order-review.json").write_text('{"cases":{}}',encoding="utf-8")
            expected=copy.deepcopy(self.expected)
            expected["S02"]["bindings"][0]["at"]="C1"
            table=Path(tmp)/"expected.json"
            table.write_text(json.dumps(expected),encoding="utf-8")
            main(["report","--out",str(root),"--expected",str(table)])
            self.assertFalse(read_json(stage/"result.json")["passed"])
            self.assertFalse((stage/"S02-route.json").exists())
            self.assertTrue((stage/"candidate-route.json").exists())
            table.write_text("{}",encoding="utf-8")
            main(["report","--out",str(root),"--expected",str(table)])
            result=read_json(stage/"result.json")
            self.assertIsNone(result["passed"])
            self.assertTrue(result["structure_valid"])
            self.assertEqual(result["failure_reasons"],[])
            self.assertTrue((stage/"S02-route.json").exists())
            main(["report","--out",str(root),"--expected",str(EXAMPLES)])
            main(["stage1","--scenes","S02","--out",str(root)])
            main(["verify","--out",str(root)])
            self.assertTrue((stage/"S02-route.json").is_file())
            self.assertFalse((stage/"candidate-route.json").exists())
            self.assertEqual(client.call_count,1)
            self.assertEqual(original,(body.read_bytes(),(stage/"attempt-1/receipt.json").read_bytes(),(root/"protocol.json").read_bytes()))
            body.write_bytes(b"[]")
            with self.assertRaisesRegex(ValueError,"原文哈希"):
                main(["report","--out",str(root)])

    def test_default_uses_anonymous_order_and_same_prompt(self):
        systems=set()
        for sid in self.scenes:
            ds=DATASET.parent/sid
            instruction=read_json(ds/"tasks.json")[0]["instruction"]
            _,request=make_request(ds,instruction,"offline")
            parts=request["messages"][1]["content"]
            self.assertEqual(set(json.loads(parts[0]["text"])),{"instruction","entities","skills","connections","carriers"})
            self.assertEqual([p["text"] for p in parts[1:5] if p["type"]=="text"],["top","oblique"])
            systems.add(request["messages"][0]["content"])
        self.assertEqual(systems,{system_text(CHAIN_METHOD)})
        guided = (ALGORITHM/"docs/skills/plan-transport-chains/SKILL-guided.md").read_text(encoding="utf-8-sig")
        self.assertEqual(next(iter(systems)), guided.split("\n---\n", 1)[1].strip())
        self.assertNotRegex(next(iter(systems)),r"work_areas|S0[12]|\b(?:C[1-5]|R[12])\b")

    def test_original_skill_changes_only_the_system_message_and_freezes_its_source(self):
        """同场原版与分步版共享用户消息，选错已有档案时在模型调用前停止。"""
        ds = DATASET.parent/"S02"
        instruction = read_json(ds/"tasks.json")[0]["instruction"]
        _, guided = make_request(ds,instruction,"offline")
        skill_file = "docs/skills/plan-transport-chains/SKILL.md"
        original = (ALGORITHM/skill_file).read_text(encoding="utf-8-sig").split("\n---\n",1)[1].strip()

        def sampled(endpoint,payload,timeout,*,capture):
            self.assertEqual(payload["messages"][0], {"role":"system","content":original})
            self.assertEqual(payload["messages"][1:], guided["messages"][1:])
            data = dataset_labels(ds).record_refs(s02_plan())
            capture.update(content=json.dumps(data,ensure_ascii=False),request_id="offline-original")
            return data

        with TemporaryDirectory() as tmp, patch.dict(os.environ,VLM_MODEL="offline",VLM_ENDPOINT="https://offline.invalid"), \
                patch("paired_experiment.send_request",side_effect=sampled) as client:
            root = Path(tmp)
            args = ["stage1","--scenes","S02","--out",str(root)]
            main([*args,"--skill","original"])
            method = read_json(root/"protocol.json")["methods"][CHAIN_METHOD]
            self.assertEqual((method["skill_file"], method["system"]), (skill_file, original))
            with ZipFile(root/"planner-source.zip") as archive:
                self.assertEqual(archive.read(skill_file), (ALGORITHM/skill_file).read_bytes())
            main(["verify","--out",str(root)])
            with self.assertRaises(SystemExit), patch("sys.stderr"):
                main([*args,"--skill","guided"])
            self.assertEqual(client.call_count,1)
