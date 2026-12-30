"""The 11 type examples must never substitute for an authored model contract."""
from pathlib import Path
import json
import shutil
import sys
import tempfile
import unittest

APPS = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(APPS / "scripts/lib"))
from device_library import PUBLIC, read_json
from model_contracts import publish


class ModelContracts(unittest.TestCase):
    def test_all_model_contracts_are_current(self):
        root = PUBLIC / "modles"
        entries = read_json(root / "scene-models.json")["entries"]
        self.assertEqual(publish(root, check=True), len(entries))
        self.assertEqual(len({e["schemaUrl"] for e in entries}), len(entries))

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        original = PUBLIC / "modles"
        self.index = self.root / "scene-models.json"
        test = next(e for e in read_json(original / self.index.name)["entries"]
                    if e["id"] == "flat-belt-1500x626")
        self.index.write_text(json.dumps({"version": 1, "entries": [test]}), encoding="utf-8")
        self.file = self.root / "conveyor/contracts/flat-belt-1500x626.json"
        self.file.parent.mkdir(parents=True)
        for key in ["modelUrl", "schemaUrl"]:
            relative = test[key].removeprefix("/modles/")
            shutil.copyfile(original / relative, self.root / relative)

    def test_reindex_preserves_author_changes_and_never_reads_default_templates(self):
        contract = read_json(self.file)
        contract["version"] = "2.0.1"
        contract["params_schema"]["speed_mps"]["default"] = .38
        data = json.dumps(contract).encode()
        self.file.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "stale contract index"):
            publish(self.root, check=True)
        self.assertEqual(publish(self.root), 1)
        self.assertEqual(self.file.read_bytes(), data)
        self.assertEqual(read_json(self.index)["entries"][0]["revision"], "2.0.1")
        self.assertEqual(publish(self.root, check=True), 1)

    def test_rejects_unbound_frames_stale_nodes_and_mismatched_models_before_publishing(self):
        index = self.index.read_bytes()
        contract = self.file.read_bytes()
        for case in ["identity", "hash", "node", "orientation", "duplicate", "unbound", "path"]:
            with self.subTest(case=case):
                spec = json.loads(contract)
                p = spec["interfaces"][-1]
                if case == "identity":
                    spec["device_spec_id"] = "default.conveyor"
                elif case == "hash":
                    spec["asset"]["sha256"] = "0" * 64
                elif case == "node":
                    spec["type_specific_contract"]["node_bindings"][1]["gltf_node_index"] = -1
                elif case == "orientation":
                    p["local_frame"]["up"] = p["local_frame"]["forward"]
                elif case == "duplicate":
                    spec["interfaces"].append(p)
                elif case == "unbound":
                    p.pop("local_frame")
                    p["local_frame_pending"] = True
                else:
                    spec["asset"]["model_key"] = "../../other.glb"
                self.file.write_bytes(json.dumps(spec).encode())
                with self.assertRaises(ValueError):
                    publish(self.root)
                self.assertEqual(self.index.read_bytes(), index)
