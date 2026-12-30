"""Read the public, finite ac-declarative subset without executing process.py."""

from __future__ import annotations

import ast
import json
import math
from collections import Counter
from dataclasses import dataclass, field
from graphlib import TopologicalSorter
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
SCENES = BASE.parent / "apps/public/scene"


class Refused(Exception):
    def __init__(self, code, reason):
        super().__init__(code, reason)
        self.code = code

    def __str__(self):
        return str(self.args[1])


def require(test, message, code="INVARIANT"):
    if not test:
        raise Refused(code, message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


@dataclass
class Step:
    key: str
    device: str
    op: str
    args: dict
    after: set[str]
    service: bool = False
    tags: dict = field(default_factory=dict)

    @property
    def subject(self):
        a = self.args
        return a.get("material") or a.get("subject_id") or a.get("group") or self.tags.get("subject")

    def signature(self):
        return self.device, self.op, json.dumps(self.args, ensure_ascii=False, sort_keys=True)


class Plan(dict):
    def add(self, key, device, op, args, after=(), *, service=False, **tags):
        require(key not in self, f"重复工步 {key}")
        self[key] = Step(key, device, op, args, set(after), service, tags)
        return key

    def check(self, scene):
        for s in self.values():
            require(s.after <= self.keys(), f"{s.key} 的前序不存在 {s.after - self.keys()}")
            require(s.device in scene.devices, f"{s.key} 未知设备 {s.device}")
            if not s.service:
                scene.check_binding(s)
        list(TopologicalSorter({s.key: s.after for s in self.values()}).static_order())
        require(self, "工艺为空")


class Scene:
    def __init__(self, sid, root=SCENES):
        self.id = sid
        self.folder = Path(root) / sid
        self.spec = read(self.folder / "scene.json")
        require(self.spec["id"] == sid, "场景编号错误")
        self.env = self.spec.get("environment", [])
        self.devices, self.types, self.contracts, self.params = {}, {}, {}, {}
        self.locations = {}
        for path in self.spec["devices"]:
            device = read(self.folder / path)
            contract = read((self.folder / path).parent / device["contract_ref"])
            name = device["instance_id"]
            require(name not in self.devices, f"设备重名 {name}")
            kind = contract["device_type"]
            self.devices[name] = device
            self.types[name] = "workpiece" if kind == "workpiece_carrier" else kind
            self.contracts[name] = contract
            defaults = {
                k: v["default"] for k, v in contract.get("params_schema", {}).items() if "default" in v
            }
            self.params[name] = defaults | device.get("parameters", {})
            self.locations.update(device.get("locations", {}))

        text = (self.folder / self.spec["process"]).read_text(encoding="utf-8-sig")
        tree = ast.parse(text)
        require(len(tree.body) == 1 and isinstance(tree.body[0], ast.With), "需要唯一 process")
        header = tree.body[0].items[0].context_expr
        fields = {k.arg: k.value for k in header.keywords}
        require(
            header.func.id == "process"
            and ast.literal_eval(header.args[0]) == sid
            and ast.literal_eval(fields["version"]) == "ac-declarative/0.4",
            "不支持的工艺声明",
        )
        production = fields["task"]
        require(production.func.id == "production", "只支持有限生产任务")
        self.body = tree.body[0].body
        spec = {k.arg: ast.literal_eval(k.value) for k in production.keywords}
        self.task = self._production(spec)
        self.pallets = {p["id"]: p["items"] for p in self.task["pallets"]}
        self.jobs = {j["material"]: j for j in self.task["jobs"]}
        self.items = {i["material"]: i for p in self.pallets.values() for i in p}
        self.materials = list(self.jobs) + list(self.items)
        require(len(set(self.materials)) == self.task["material_count"], "物料身份重复")
        self.subjects = {name: i + 1 for i, name in enumerate([*self.pallets, *self.materials])}

    def inputs(self):
        """Fingerprint all consulted scene descriptors including in-memory variant parameters."""
        return {
            "scene": self.spec,
            "devices": self.devices,
            "effective": self.params,
            "contracts": self.contracts,
            "production": self.task,
        }

    def _production(self, spec):
        jobs, pallets = spec.get("jobs", []), spec.get("pallets", [])
        self.template = spec.get("carrier_template")
        if self.template:
            prefab = self.devices[self.template]["prefab"]
            require(1 <= spec["count"] <= 10000, "托盘数量越界")
            limit = spec.get("per_carrier")
            counts, slots = Counter(), []
            for slot in prefab["slots"]:
                cat = slot["category"]
                if limit is None or counts[cat] < limit.get(cat, 0):
                    counts[cat] += 1
                    slots.append(slot)
            require(limit is None or counts == Counter(limit), "槽位容量不足")
            endpoint = "source" if prefab["kind"] == "loaded_carrier" else "target"
            for i in range(1, spec["count"] + 1):
                pid = f"P{i:02}"
                items = [
                    {
                        "material": f"M{i:02}_{n:02}",
                        "category": x["category"],
                        endpoint: f"{pid}.{x['id']}",
                    }
                    for n, x in enumerate(slots, 1)
                ]
                pallets.append({"id": pid, "items": items})
        return dict(
            jobs=jobs,
            pallets=pallets,
            job_count=len(jobs),
            pallet_count=len(pallets),
            material_count=len(jobs) + sum(len(p["items"]) for p in pallets),
            max_items_per_pallet=max((len(p["items"]) for p in pallets), default=0),
        )

    def check_binding(self, s):
        c = self.contracts[s.device]
        behavior = next(
            (b for b in c["transport_behaviors"] if b["behavior_id"] == s.op and b.get("schedulable")),
            None,
        )
        require(behavior, f"{s.device} 契约未开放 {s.op}", "CONTRACT")
        args = behavior["arguments_schema"]
        payload = c.get("runtime_execution_contract", {}).get("payload_templates", {}).get(s.op, {})
        mandatory = {k for k, v in args.items() if v.get("required")} | set(payload.get("fields", {}))
        allowed = set(args) | set(payload.get("fields", {})) | set(payload.get("optional_fields", {}))
        require(
            mandatory <= s.args.keys() <= allowed,
            f"{s.key} 参数不匹配 {s.args}，期望 {mandatory} 至 {allowed}",
            "CONTRACT",
        )
        for name, desc in args.items():
            if name not in s.args:
                continue
            x = s.args[name]
            # Keep the business ID in traces. Only the numeric contract check needs a registration number.
            if name == "subject_id":
                require(x in self.subjects, f"{s.key} 主体未登记 {x}", "CONTRACT")
                x = self.subjects[x]
            if desc.get("type") in ("number", "integer"):
                require(
                    type(x) in (float, int)
                    and math.isfinite(x)
                    and (desc["type"] != "integer" or type(x) is int)
                    and desc.get("min", -math.inf) <= x <= desc.get("max", math.inf),
                    f"{s.key} {name} 越界 {x}",
                    "CONTRACT",
                )
            if desc.get("type") == "string":
                require(isinstance(x, str), f"{s.key} {name} 需字符串", "CONTRACT")
        if s.op == "rotate_to_station":
            stations = (
                self.devices[s.device].get("model", {}).get("indexing_policy", {}).get("stations_deg")
            )
            require(not stations or s.args["angleTag"] in stations, f"{s.key} 非法工位角", "CONTRACT")

    def reference(self):
        """Lower seq/par/repeat to prerequisites, without a timing or dispatch order."""
        plan = Plan()
        counts = Counter()

        def value(node, ctx):
            if isinstance(node, ast.Constant):
                return node.value
            if isinstance(node, ast.Name):
                if node.id in ctx:
                    return ctx[node.id]
                require(node.id in self.devices or node.id in self.subjects, f"未登记符号 {node.id}")
                return node.id
            if isinstance(node, ast.Attribute):
                obj = value(node.value, ctx)
                return obj[node.attr] if isinstance(obj, dict) else f"{obj}.{node.attr}"
            if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
                return -value(node.operand, ctx)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                name = node.func.id
                args = [value(x, ctx) for x in node.args]
                fields = {k.arg: value(k.value, ctx) for k in node.keywords}
                if name == "select":
                    return [r for r in args[0] if all(r[k] == v for k, v in fields.items())]
                if name == "subject_id":
                    require(args[0] in self.subjects, f"主体未登记 {args[0]}")
                    return args[0]
                if name == "quantity":
                    require(len(args) == 2, "需要量值与单位")
                    return tuple(args)
                if name == "payload":
                    return args[0], fields
            raise Refused("DSL", f"暂不支持第 {node.lineno} 行表达式")

        def lower(node, ctx, before):
            block = isinstance(node, ast.With)
            require(block or isinstance(node, ast.Expr), f"不支持的工步 {node.lineno}")
            call = node.items[0].context_expr if block else node.value
            kind = call.func.id
            label = ast.literal_eval(call.args[0])
            kw = {k.arg: value(k.value, ctx) for k in call.keywords}
            if kind == "invoke" and not block:
                dev, op = (value(x, ctx) for x in call.args[1:])
                if "payload" in kw:
                    binding, payload = kw.pop("payload")
                    require(
                        binding == f"{dev}.{op}" and not (payload.keys() & kw.keys()),
                        f"{label} 载荷绑定错误 {binding}",
                        "CONTRACT",
                    )
                    kw.update(payload)
                for k, x in list(kw.items()):
                    if isinstance(x, tuple):
                        b = next(
                            b
                            for b in self.contracts[dev]["transport_behaviors"]
                            if b["behavior_id"] == op
                        )
                        require(x[1] == b["arguments_schema"][k].get("unit"), f"{label} 单位不匹配")
                        kw[k] = x[0]
                counts[label] += 1
                uid = label if counts[label] == 1 else f"{label}#{counts[label]}"
                subject = next(
                    (
                        row.get("material", row.get("id"))
                        for row in reversed(list(ctx.values()))
                        if isinstance(row, dict) and row is not self.task
                    ),
                    None,
                )
                return {plan.add(uid, dev, op, kw, before, subject=subject, line=node.lineno)}
            require(block, f"不支持 {kind}")
            if kind == "seq":
                for child in node.body:
                    before = lower(child, ctx, before)
                return before
            if kind == "par" and kw.get("join") == "all":
                return set().union(*(lower(child, ctx, before) for child in node.body))
            if kind == "repeat":
                rows = kw.get("over", range(kw.get("count", 0)))
                require(len(node.body) == 1 and len(rows) <= kw.get("limit", 10000), f"{label} 循环越界")
                for row in rows:
                    before = lower(node.body[0], ctx | {kw.get("bind", "_"): row}, before)
                return before
            raise Refused("DSL", f"不支持控制节点 {kind}")

        require(len(self.body) == 1, "需要一棵控制树")
        lower(self.body[0], {"task": self.task}, set())
        plan.check(self)
        return plan
