"""独立评测工艺 IR。调用方向为评测→已完成计划，参考工步不会回传给任何一轮模型。"""

from collections import Counter
from itertools import product

from entity_labels import dataset_labels
from stage1.prepare_scene import read_json


def extract_reference(dataset, source, operators, *, bundle=None):
    scene = read_json(dataset / "scene.json")
    labels = dataset_labels(dataset, scene)
    alias = labels.ref if labels else lambda s: s
    if bundle is None:
        bundle = read_json(source / ".generated/scene.bundle.json")
    if bundle["id"] != scene["scene_id"] or bundle["model_sha256"] != scene["model_sha256"]:
        raise ValueError("参考工艺与场景不匹配")
    task = bundle["process"]["task"]
    native = {r["instance_id"]: r for r in bundle["devices"]}
    operations = {
        b
        for specs in operators["operators"].values()
        for item in specs
        for b in [item["behavior_id"], *item.get("alt_behaviors", [])]
        if b
    }
    signatures = {}
    precedences = set()
    skipped = Counter()

    def evaluate(x, env):
        if not isinstance(x, dict):
            return x
        kind = x.get("kind")
        if kind == "literal":
            return x.get("value")
        if kind == "ref":
            return env.get(x["name"], x["name"])
        if kind == "field":
            base = evaluate(x["base"], env)
            field = x["field"]
            return (
                base.get(field)
                if isinstance(base, dict)
                else f"{base}.{field}" if isinstance(base, str) else None
            )
        if kind in ("subject_id", "quantity") and x.get("args"):
            return evaluate(x["args"][0], env)
        if kind == "select":
            values = evaluate(x["args"][0], env)
            cond = {k: evaluate(v, env) for k, v in x.get("kwargs", {}).items()}
            return (
                [v for v in values if isinstance(v, dict) and all(v.get(k) == a for k, a in cond.items())]
                if isinstance(values, list)
                else []
            )
        return None

    def identity(ref):
        if not isinstance(ref, str):
            return None
        raw = ref.split(".")[0]
        obj = native.get(raw, {})
        return alias(obj.get("prototype_ref") or raw) if raw in native else None

    def walk(node, env):
        if isinstance(node, list):
            group = set()
            for child in node:
                ids = walk(child, env)
                precedences.update((a, b) for a, b in product(group, ids) if a != b)
                group |= ids
            return group
        kind = node["kind"]
        children = node.get("children", node.get("body", []))
        if kind == "par":
            result = set()
            for child in children:
                result.update(walk(child, env))
            return result
        if kind == "repeat":
            values = evaluate(node.get("over"), env)
            if not isinstance(values, list):
                skipped["unresolved_repeat"] += 1
                return set()
            # 重复实例共用同一操作模板，跨批循环的回边不属于单批 DAG。
            result = set()
            for value in values:
                result.update(walk(children, {**env, node["bind"]: value}))
            return result
        if kind != "invoke":
            return walk(children, env) if children else set()
        behavior = node["behavior"]
        if behavior not in operations:
            return set()
        actor = identity(evaluate(node["device"], env))
        kwargs = {**node.get("arguments", {}), **(node.get("payload") or {}).get("kwargs", {})}
        args = {k: evaluate(v, env) for k, v in kwargs.items()}
        subject = identity(args.get("material") or args.get("subject_id") or args.get("group"))
        start = identity(args.get("source"))
        end = identity(args.get("target") or args.get("station"))
        signature = (actor, behavior, subject, start, end)
        if not actor or (not subject and not start and not end):
            skipped["unresolved_arguments"] += 1
            return set()
        if signature not in signatures:
            signatures[signature] = f"r{len(signatures)+1}"
        return {signatures[signature]}

    walk(bundle["process"]["body"], {"task": task})
    return {
        "steps": [
            {"id": sid, "actor": a, "behavior_id": b, "subject": s, "source": x, "target": y}
            for (a, b, s, x, y), sid in signatures.items()
        ],
        "precedence": [list(p) for p in sorted(precedences) if (p[1], p[0]) not in precedences],
        "skipped": dict(skipped),
        "model_sha256": scene["model_sha256"],
    }


def metrics(result, sag, reference, topology=None, *, semantic=False):
    """逐类操作一对一匹配。依赖按偏序比较，允许增加并行，反转参考先后计为冲突。"""
    predicted = {}
    # 原始签名和等义签名两种口径独立保留。后者只归并同类库存、
    # 联动带上的位置输送以及装卸时的载具端点。
    classes = {}
    drives = {}
    if semantic:
        for material, m in sag["materials"].items():
            if m.get("display_name"):
                classes[material] = m["display_name"]
        for group in sag.get("drive_groups", {}).values():
            if group["mode"] == "coupled_motion" and group["members"]:
                drives.update({member: tuple(sorted(group["members"])) for member in group["members"]})

    def signature(actor, behavior, subject, start, end):
        if semantic and behavior in ("transport_to_position", "transport_to_exit", "move_by_distance"):
            return drives.get(actor, actor), "convey", classes.get(subject, subject), None, None
        return actor, behavior, classes.get(subject, subject), start, end

    def comparable(behavior):
        # 相同规则作用于两端。选定物料动作，装置空载对位和内部接缝留在原始指标。
        return behavior not in {"present_material", "produce_material"}

    ancestors = {}
    for step in result.get("steps", []):
        sid = step["id"]
        ancestors[sid] = set(step["after"])
        for p in step["after"]:
            ancestors[sid].update(ancestors.get(p, set()))
        for index, t in enumerate(step["transitions"]):
            if semantic and (
                t["op"] == "seam_transfer" or t.get("positioning_only") or not comparable(t["behavior_id"])
            ):
                continue
            start = sag["locations"][t["from_loc"]]["owner"]
            end = sag["locations"][t["to_loc"]]["owner"]
            if semantic:
                if t["op"] == "unload_slot":
                    start = t["carrier"]
                if t["op"] == "load_slot":
                    end = t["carrier"]
                if t["op"] == "agv_group" and t.get("navigation"):
                    start = end = t["actor"]
            key = signature(
                t["actor"],
                t["behavior_id"],
                t["subject"].split("#")[0],
                start,
                end,
            )
            predicted.setdefault(key, (sid, index))
    if semantic:
        ids = {}
        mapped = {}
        records = []
        for r in reference["steps"]:
            if not comparable(r["behavior_id"]):
                continue
            key = signature(r["actor"], r["behavior_id"], r["subject"], r["source"], r["target"])
            if key not in ids:
                ids[key] = r["id"]
                records.append(
                    dict(zip(("id", "actor", "behavior_id", "subject", "source", "target"), (r["id"], *key)))
                )
            mapped[r["id"]] = ids[key]
        precedes = {
            (mapped[a], mapped[b])
            for a, b in reference["precedence"]
            if a in mapped and b in mapped and mapped[a] != mapped[b]
        }
        reference = {
            "steps": records,
            "precedence": sorted((a, b) for a, b in precedes if (b, a) not in precedes),
        }
    # 一对一最大匹配。只比较 IR 确实表达的字段，避免较宽泛的记录先占用唯一精确匹配。
    keys = sorted(predicted, key=str) if semantic else sorted(predicted)
    options = {
        r["id"]: [
            k
            for k in keys
            if k[:2] == (r["actor"], r["behavior_id"])
            and all(
                expected is None or expected == actual
                for expected, actual in zip((r["subject"], r["source"], r["target"]), k[2:])
            )
        ]
        for r in reference["steps"]
    }
    assignment = {}

    def match(rid, seen):
        for key in options[rid]:
            if key in seen:
                continue
            seen.add(key)
            if key not in assignment or match(assignment[key], seen):
                assignment[key] = rid
                return True
        return False

    for rid in sorted(options, key=lambda rid: len(options[rid])):
        match(rid, set())
    positions = {rid: predicted[k] for k, rid in assignment.items()}
    matched = {rid: pos[0] for rid, pos in positions.items()}
    ordered = [(a, b) for a, b in reference["precedence"] if a in matched and b in matched]
    reversed_pairs = [
        (a, b)
        for a, b in ordered
        if matched[b] in ancestors[matched[a]]
        or (matched[a] == matched[b] and positions[a][1] > positions[b][1])
    ]
    expected = set()
    actual = {frozenset((e["from"], e["to"])) for e in result.get("flow_edges", [])}
    equivalent = []
    if semantic:
        for step in result.get("steps", []):
            for t in step["transitions"]:
                if t["op"] not in ("transfer", "load_slot", "unload_slot", "assemble"):
                    continue
                for p in (t["from_loc"], t["to_loc"]):
                    point = sag["locations"][p]
                    declared = point.get("declared_owner")
                    if declared in drives and drives[declared] == drives.get(point["owner"]):
                        actual.add(frozenset((declared, t["actor"])))
                        equivalent.append(
                            {
                                "point": p,
                                "declared_owner": declared,
                                "physical_owner": point["owner"],
                                "actor": t["actor"],
                            }
                        )
    if topology:
        paths = [topology.get("main", []), *topology.get("required_paths", [])]
        alternatives = []
        for b in topology.get("bindings", []):
            path = b.get("devices", [])
            if path:
                paths.append(path)
                bindings = {frozenset((b["at"], endpoint)) for endpoint in (path[0], path[-1])}
                if semantic:
                    for variant in b.get("also_devices", []):
                        if all(frozenset(pair) in actual for pair in zip(variant, variant[1:])):
                            bindings.update(frozenset((b["at"], k)) for k in (variant[0], variant[-1]))
                alternatives.append(bindings)
        expected = {frozenset((a, b)) for path in paths for a, b in zip(path, path[1:])}
    else:
        alternatives = []
    universe = len(expected) + len(alternatives)
    hits = len(expected & actual) + sum(bool(c & actual) for c in alternatives)
    n = len(matched)
    return {
        **(
            {
                "equivalent_endpoints": equivalent,
                "missing_bindings": [
                    sorted(sorted(e) for e in choices) for choices in alternatives if not (choices & actual)
                ],
            }
            if semantic
            else {}
        ),
        "plan_valid": result.get("valid", False),
        "step_precision": n / len(predicted) if predicted else None,
        "step_recall": n / len(reference["steps"]) if reference["steps"] else None,
        "matched": n,
        "predicted": len(predicted),
        "reference": len(reference["steps"]),
        "matched_steps": matched,
        "dependency_consistency": 1 - len(reversed_pairs) / len(ordered) if ordered else None,
        "dependency_pairs": len(ordered),
        "reversed_pairs": [list(pair) for pair in reversed_pairs],
        "adjacency_recall": hits / universe if universe else None,
        "adjacency_required": universe,
        "adjacency_matched": hits,
        "missing_adjacencies": [sorted(e) for e in sorted(expected - actual, key=lambda e: sorted(e))],
        "id_hallucinations": result.get("id_hallucinations"),
    }
