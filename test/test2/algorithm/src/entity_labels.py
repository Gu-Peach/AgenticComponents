"""研究数据集的类型编号。场景文件、双图、订单和评测引用共用一个双射，映射表只在本地使用。"""

from collections import defaultdict
from hashlib import sha256
import json
import re

from artifact_io import fingerprint
from project_paths import DATASET, ROOT


SCHEME = "type-index/1"
MAP_FILE = "id-map.json"
MATERIAL_TERMS = DATASET.parent / "material-names.json"
MODEL_CATALOG = ROOT / "apps/public/modles/scene-models.json"
PREFIX = {
    "conveyor": "C",
    "robot_arm": "R",
    "material_source_station": "F",
    "machine_tool": "M",
    "linear_rail": "G",
    "lift_table": "L",
    "storage_rack": "K",
    "human_operator": "H",
    "rotary_table": "T",
    "agv": "A",
    "workpiece_carrier": "P",
    "workpiece": "W",
    "workbench": "J",
}

# 这些文本标识的是种类、接口、程序段或库存批号等。不能因为恰好同名就改写其含义。
LITERALS = {
    "kind",
    "device_type",
    "display_name",
    "material_name",
    "asset_kind",
    "skill_ref",
    "interfaceId",
    "role",
    "mode",
    "task_id",
    "scene_id",
    "id",
    "slot_id",
    "category",
    "category_order",
    "variant",
    "support_layer",
    "contact_frame",
    "interface",
    "grasp",
    "evidence",
    "placement",
    "node_name",
    "binding_name",
    "prototype_kind",
    "load_state",
    "frame",
    "reference",
    "route",
    "delivery_route",
    "after",
    "consumers",
}
ID_KEY_TABLES = {"stock", "angles", "material_origins"}


def label_sort(key):
    return key[0], int(key[1:])


def numbered(scene_id, prefix, identities, reserved=()):
    """稳定打散同类型内的源身份顺序。散列与主支线、空间坐标、订单和原列表顺序无关。"""

    def rank(key):
        return sha256(f"{SCHEME}\0{scene_id}\0{prefix}\0{key}".encode()).digest(), key

    result = {}
    number = 1
    for key in sorted(identities, key=rank):
        while f"{prefix}{number}" in reserved:
            number += 1
        result[key] = f"{prefix}{number}"
        number += 1
    return result


def published_names(scene):
    """从对应 GLB 的模型目录取物料和载具名称。术语表只记录产品称呼，不包含路线或工序。"""
    catalog = json.loads(MODEL_CATALOG.read_bytes())
    terms = json.loads(MATERIAL_TERMS.read_bytes())
    sid = scene["scene_id"]
    assets = {}
    if catalog["scenes"].get(sid) == scene["model_sha256"]:
        for entry in catalog["entries"]:
            for source in entry["sources"].get(sid, []):
                if source in assets:
                    raise ValueError(f"模型目录重复登记 {sid}/{source}")
                assets[source] = entry

    names = {}
    for key, entity in scene["instances"].items():
        is_bench = entity["asset_kind"] == "fixture"
        if not is_bench and entity["device_type"] not in ("workpiece", "workpiece_carrier"):
            continue
        asset = assets.get(key)
        if entity.get("display_name"):
            name = entity["display_name"]
        elif asset:
            aliases = terms.get(asset["id"], {})
            # 略去尺寸规格，保留型号词（例如“1 型”）。
            short_name = re.split(r"\s*·\s*(?=\d.*(?:mm|cm|英寸)\s*$)", asset["name"])[0].strip()
            name = aliases.get(key) or aliases.get("*") or short_name
        elif is_bench:
            name = "工作台"
        else:
            raise ValueError(f"{sid}/{key} 缺少匹配当前 GLB 的物料名称，请登记模型或提供 display_name")
        names[key] = name
    return names


def make_label_map(scene):
    """给所有静态设备、夹具、工件及模板分配类型编号，保留工作台节点绑定作反查。"""
    by_type = defaultdict(list)
    nodes = {}
    for key, entity in scene["instances"].items():
        prefix = "J" if entity["asset_kind"] == "fixture" else PREFIX[entity["device_type"]]
        by_type[prefix].append(key)
        source_fields = ["node_name", "binding_name", "display_name"]
        if entity["asset_kind"] == "fixture":
            # 工作台观测使用 workbench。原契约只保存在本地映射中，供几何还原。
            source_fields.extend(("device_type", "skill_ref"))
        nodes[key] = {f: entity[f] for f in source_fields if f in entity}
    carriers = scene.get("carriers", {})
    reserved = set(carriers) | set(scene.get("initial", {}).get("material_origins", {}))
    reserved.update(item["material"] for carrier in carriers.values() for item in carrier["bindings"])
    reserved.difference_update(scene["instances"])
    sid = scene["scene_id"]
    entities = {}
    for prefix, keys in sorted(by_type.items()):
        entities.update(numbered(sid, prefix, keys, reserved))
    slots = {
        s["carrier"] + "." + s["slot_id"]: {k: s[k] for k in ("node_name", "binding_name") if k in s}
        for s in scene["slots"]
        if "node_name" in s or "binding_name" in s
    }
    edges = [e["id"] for e in scene["connections"]]
    edge_labels = numbered(sid, "E", edges)
    return {
        "schema_version": SCHEME,
        "scene_id": sid,
        "model_sha256": scene["model_sha256"],
        "entities": entities,
        "display_names": published_names(scene),
        "connections": {key: edge_labels[key] for key in edges},
        "drive_groups": numbered(sid, "D", scene["drive_groups"]),
        "source_nodes": nodes,
        "slot_nodes": slots,
    }


class LabelMap:
    """单次、非级联替换。正向用于数据发布和请求，反向用于与发布的物理场景对接。"""

    def __init__(self, record, *, inverse=False):
        if record.get("schema_version") != SCHEME:
            raise ValueError("不支持的设备编号映射版本")
        self.record = record
        self.inverse = inverse

        def direction(mapping):
            if len(set(mapping.values())) != len(mapping) or any(
                not re.fullmatch(r"[A-Z][1-9][0-9]*", x) for x in mapping.values()
            ):
                raise ValueError("编号映射必须是一一对应的类型字母和正整数")
            return {v: k for k, v in mapping.items()} if inverse else dict(mapping)

        self.entities = direction(record["entities"])
        self.connections = direction(record["connections"])
        self.groups = direction(record["drive_groups"])
        # 中文可紧贴 ID。保留 A/B/C 这类订单物料类别；单字母带具名点时仍是实体引用。
        words = sorted(self.entities, key=lambda x: (-len(x), x))
        alternatives = [re.escape(k) + (r"(?=\.)" if len(k) == 1 else "") for k in words]
        self.tokens = (
            re.compile(r"(?<![A-Za-z0-9_.])(?:" + "|".join(alternatives) + r")(?![A-Za-z0-9_])")
            if words
            else None
        )

    def reversed(self):
        return LabelMap(self.record, inverse=not self.inverse)

    def text(self, value):
        return self.tokens.sub(lambda m: self.entities[m[0]], value) if self.tokens else value

    def ref(self, value):
        """改写设备、具名点和点组的拥有者，保留局部槽位/接口及类别名称。"""

        def part(segment):
            owner, sep, tail = re.match(r"^([^./:@]*)([./:]?)(.*)$", segment, re.S).groups()
            if sep == "/" and tail.startswith("locations/"):
                tail = "locations/" + part(tail[len("locations/") :])
            return self.entities.get(owner, owner) + sep + tail

        return "@".join(part(segment) for segment in value.split("@"))

    def record_refs(self, value, field=""):
        """递归转换结构化订单/现场事实；类别字典与设备身份字典使用各自的键空间。"""
        if isinstance(value, list):
            return [self.record_refs(v, field) for v in value]
        if isinstance(value, dict):
            return {
                (self.ref(k) if field in ID_KEY_TABLES else k): self.record_refs(v, k)
                for k, v in value.items()
            }
        if not isinstance(value, str) or field in LITERALS:
            return value
        if field in ("instruction", "description", "rule", "purpose"):
            return self.text(value)
        return self.ref(value)

    def scene(self, source):
        """在两个命名空间之间转换完整观测。GLB 原名仅随本地映射归档。"""
        result = {k: v for k, v in source.items() if k != "id_namespace"}
        named = self.record.get("display_names", {})
        instances = {}
        for old, entity in source["instances"].items():
            name = self.entities[old]
            row = self.record_refs(entity)
            if self.inverse:
                if name in named:
                    row.pop("display_name", None)
                row.update(self.record["source_nodes"].get(name, {}))
            else:
                for f in ("node_name", "binding_name"):
                    row.pop(f, None)
                if old in named:
                    row["display_name"] = named[old]
                    if entity["asset_kind"] == "fixture":
                        row["device_type"] = "workbench"
                        row.pop("skill_ref", None)
            instances[name] = row
        result["instances"] = (
            instances if self.inverse else dict(sorted(instances.items(), key=lambda p: label_sort(p[0])))
        )
        result["slots"] = []
        for slot in source["slots"]:
            row = self.record_refs(slot)
            if self.inverse:
                row.update(self.record["slot_nodes"].get(row["carrier"] + "." + row["slot_id"], {}))
            else:
                for f in ("node_name", "binding_name"):
                    row.pop(f, None)
            result["slots"].append(row)
        for key in ("initial", "environment"):
            result[key] = self.record_refs(source[key])
        if "carriers" in source:
            result["carriers"] = {self.ref(k): self.record_refs(v) for k, v in source["carriers"].items()}
            if named:
                for carrier in result["carriers"].values():
                    for item in carrier["bindings"]:
                        if self.inverse:
                            item.pop("material_name", None)
                        else:
                            item["material_name"] = instances[item["prototype_ref"]]["display_name"]
        result["drive_groups"] = {
            self.groups[k]: self.record_refs(v) for k, v in source["drive_groups"].items()
        }
        result["connections"] = [
            {**self.record_refs(e), "id": self.connections[e["id"]]} for e in source["connections"]
        ]
        if "views" in source:
            result["views"] = [
                {
                    **v,
                    "visible": [
                        {**self.record_refs(item), "instance_id": self.entities[item["instance_id"]]}
                        for item in v["visible"]
                    ],
                }
                for v in source["views"]
            ]
        if self.inverse:
            by_id = {e["id"]: e for e in result["connections"]}
            result["connections"] = [by_id[k] for k in self.record["connections"] if k in by_id]
        else:
            result["drive_groups"] = dict(
                sorted(result["drive_groups"].items(), key=lambda p: label_sort(p[0]))
            )
            result["connections"].sort(key=lambda e: label_sort(e["id"]))
            result["id_namespace"] = {"scheme": SCHEME, "map_sha256": fingerprint(self.record)}
        return result

    def reference(self, expected):
        """转换本地评测里的设备和挂点，保留线路编号以及原始参考资料的路径。"""
        if expected is None:
            return None
        out = dict(expected)
        for key in ("main", "required_paths"):
            if key in expected:
                out[key] = self.record_refs(expected[key])
        if "bindings" in expected:
            out["bindings"] = [
                {
                    k: (self.record_refs(v) if k in ("at", "devices", "also_devices") else v)
                    for k, v in b.items()
                }
                for b in expected["bindings"]
            ]
        if "basis" in expected:
            out["basis"] = {**expected["basis"], "description": self.text(expected["basis"]["description"])}
        return out

    def routes(self, plan):
        """只转换路线中的设备/载荷引用，保留模型自选段号和依赖。"""
        rows = []
        for route in plan["routes"]:
            row = {
                **route,
                "devices": [self.ref(d) for d in route["devices"]],
                "subject": self.text(route["subject"]),
            }
            if isinstance(row.get("destination"), str):
                row["destination"] = self.text(row["destination"])
            rows.append(row)
        return {**plan, "routes": rows, "unresolved": [self.text(v) for v in plan.get("unresolved", [])]}


def checked_map(record, scene):
    """校验映射的来源指纹、实例类型、连接与联动组，拒绝跨版本混用。"""
    if (
        record["scene_id"] != scene["scene_id"]
        or record["model_sha256"] != scene["model_sha256"]
        or scene["id_namespace"] != {"scheme": SCHEME, "map_sha256": fingerprint(record)}
        or set(record["entities"].values()) != set(scene["instances"])
        or set(record["connections"].values()) != {edge["id"] for edge in scene["connections"]}
        or set(record["drive_groups"].values()) != set(scene["drive_groups"])
    ):
        raise ValueError("编号映射与场景身份、版本或实体不一致")
    if "display_names" in record:
        names = {record["entities"][key]: name for key, name in record["display_names"].items()}
        observed = {key: row.get("display_name") for key, row in scene["instances"].items()
                    if row["device_type"] in ("workpiece", "workpiece_carrier") or row["asset_kind"] == "fixture"}
        if observed != names or any(not isinstance(name, str) or not name.strip() for name in names.values()):
            raise ValueError("物料、载具或工作台名称与本场映射不一致")
    for key, entity in scene["instances"].items():
        prefix = "J" if entity["asset_kind"] == "fixture" else PREFIX[entity["device_type"]]
        if entity["instance_id"] != key or not key.startswith(prefix):
            raise ValueError(f"实体类型与编号不一致 {key}")
        if "display_names" in record and prefix == "J":
            if entity["device_type"] != "workbench" or entity["asset_kind"] != "fixture" or "skill_ref" in entity:
                raise ValueError(f"固定工作台的观测类型不一致 {key}")
    return LabelMap(record)


def dataset_labels(dataset, scene=None):
    """旧数据集沿用源名。新数据集由 scene.json 的指纹绑定映射文件。"""
    if scene is None:
        scene = json.loads((dataset / "scene.json").read_text(encoding="utf-8-sig"))
    if "id_namespace" not in scene:
        return None
    return checked_map(json.loads((dataset / MAP_FILE).read_text(encoding="utf-8-sig")), scene)


def frozen_labels(archive, sid, scene):
    """复评时只读同一份输入快照内的编号表。"""
    if "id_namespace" not in scene:
        return None
    return checked_map(json.loads(archive.read(f"{sid}/{MAP_FILE}")), scene)
