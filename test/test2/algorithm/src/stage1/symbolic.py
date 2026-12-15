"""把选中的转移编译成偏序工步，检查因果、资源、载荷守恒、批量和订单目标。"""

from collections import Counter, defaultdict
from graphlib import TopologicalSorter, CycleError

from stage1.route_schema import validate_device_route


def auto_compose(candidates, goals):
    """唯一候选由程序采用；多个目标共用的转移只产生一个工步。"""
    steps = []
    assigned = {}
    for gid, paths in candidates["goal_paths"].items():
        if len(paths) != 1:
            continue
        current = None
        for tid in paths[0]:
            t = candidates["transitions"][tid]
            if tid in assigned:
                if gid not in assigned[tid]["goal_ids"]:
                    assigned[tid]["goal_ids"].append(gid)
                current = None
                continue
            transport = t["op"] in (
                "source",
                "source_feed",
                "convey",
                "seam_transfer",
                "dock",
                "deliver_exit",
            )
            if not current or not transport or current["subject"] != t["subject"]:
                current = {
                    "id": f"s{len(steps)+1}",
                    "name": t["op"],
                    "goal_ids": [gid],
                    "subject": t["subject"],
                    "transition_ids": [],
                    "repeat": "per_batch",
                    "rationale": "该目标有唯一候选路径",
                }
                steps.append(current)
            current["transition_ids"].append(tid)
            assigned[tid] = current
            if not transport:
                current = None
    return {"steps": steps, "order_constraints": [], "parallel_groups": [], "unresolved": []}


def step_conditions(transitions):
    """合并一步内的符号转移，保留外部启动条件和执行完仍然成立的效果。"""
    required, produced = {}, {}
    for transition in transitions:
        for fact in transition["requires"]:
            if tuple(fact) not in produced:
                required[tuple(fact)] = fact
        for fact in transition["consume"]:
            produced.pop(tuple(fact), None)
        for fact in transition["effects"]:
            produced[tuple(fact)] = fact
    return list(required.values()), list(produced.values())


def validate_plan(draft, parsed, candidates, sag, *, require_group_manifest=True):
    transitions = candidates["transitions"]
    goals = {g["id"]: g for g in parsed["goals"]}
    issues = []
    obligations = candidates.get("obligations", {})
    illegal = 0
    references = 0

    def issue(code, step, detail):
        item = {"code": code, "step": step, "detail": detail}
        if item not in issues:
            issues.append(item)

    def sequence(v):
        return isinstance(v, list) and all(isinstance(x, str) for x in v)

    if not isinstance(draft, dict):
        draft = {}
        issue("format", None, "工步答案应为对象")
    raw = draft.get("steps")
    if not isinstance(raw, list) or not raw:
        raw = []
        issue("empty_steps", None, "没有可读取的工步")
    steps = {}
    used = {}
    actions = {}
    order = {}
    for i, s in enumerate(raw):
        if (
            not isinstance(s, dict)
            or not isinstance(s.get("id"), str)
            or not s["id"].strip()
            or s["id"] in steps
        ):
            issue("step_id", None, f"工步 {i+1} 编号缺失或重复")
            continue
        sid = s["id"]
        order[sid] = i
        if (
            not isinstance(s.get("name"), str)
            or not s["name"].strip()
            or not isinstance(s.get("subject"), str)
        ):
            issue("step_format", sid, "工步需要名称和载荷说明")
        if set(s) - {"id", "name", "goal_ids", "subject", "transition_ids", "repeat", "rationale"}:
            issue("step_fields", sid, "执行者、路径和依赖必须由已登记的转移推导")
        gids = s.get("goal_ids")
        tids = s.get("transition_ids")
        if not sequence(gids) or not gids or not sequence(tids) or not tids:
            issue("references", sid, "goal_ids 与 transition_ids 须为非空编号数组")
            gids = []
            tids = []
        references += len(gids) + len(tids)
        for gid in gids:
            if gid not in goals:
                illegal += 1
                issue("unknown_goal", sid, gid)
        actions[sid] = []
        allowed = {tid for gid in gids for path in candidates["goal_paths"].get(gid, []) for tid in path}
        for tid in tids:
            if tid not in transitions:
                illegal += 1
                issue("unknown_transition", sid, tid)
                continue
            if tid in used:
                issue("duplicate_transition", sid, f"{tid} 已被 {used[tid]} 使用")
                continue
            if tid not in allowed:
                issue("goal_transition", sid, f"{tid} 不属于此工步声明目标的候选")
            used[tid] = sid
            actions[sid].append(transitions[tid])
        subjects = {t["subject"] for t in actions[sid]}
        if len(subjects) > 1:
            issue("mixed_payload", sid, "独立载荷的转移请拆为不同工步")
        repeat = s.get("repeat", "per_batch")
        if isinstance(repeat, int) and (
            type(repeat) is not int or repeat not in {t["units"] for t in actions[sid]}
        ):
            issue("repeat_count", sid, "工步重复数与候选中的单批数量不一致")
        elif not isinstance(repeat, (str, int)) or (isinstance(repeat, str) and not repeat.strip()):
            issue("repeat_format", sid, "repeat 须说明复用单位或单批件数")
        steps[sid] = {
            "id": sid,
            "name": s.get("name", sid),
            "goal_ids": gids,
            "subject": s.get("subject", ""),
            "repeat": s.get("repeat", "per_batch"),
            "transition_ids": tids,
            "rationale": s.get("rationale", ""),
        }
    initial = Counter({tuple(r["fact"]): r["count"] for r in candidates["initial"]})
    producers = defaultdict(list)
    terminals = defaultdict(list)
    for sid, ts in actions.items():
        for t in ts:
            for f in t["effects"]:
                if not obligations or f not in t["requires"] or f in t["consume"]:
                    producers[tuple(f)].append(sid)
                for gid in steps[sid]["goal_ids"]:
                    if f in candidates["goal_facts"].get(gid, []) and sid not in terminals[gid]:
                        terminals[gid].append(sid)
    parents = {s: set() for s in steps}
    reasons = defaultdict(set)

    def precede(a, b, reason):
        if a != b:
            parents[b].add(a)
            reasons[a, b].add(reason)

    def require_order(edges, *, goal_level):
        nonlocal references, illegal
        if not isinstance(edges, list):
            issue("order_format", None, "顺序约束应为数组")
            return
        for edge in edges:
            if not isinstance(edge, dict):
                issue("order_format", None, "顺序约束应为对象")
                continue
            a, b = edge.get("before"), edge.get("after")
            refs = goals if goal_level else steps
            references += 2
            if not isinstance(a, str) or not isinstance(b, str) or a not in refs or b not in refs or a == b:
                illegal += 1
                issue("order_reference", None, f"无效前后序 {a} → {b}")
                continue
            for x in terminals[a] if goal_level else [a]:
                for y in terminals[b] if goal_level else [b]:
                    precede(x, y, "order")

    cons = parsed["constraints"]
    require_order(cons.get("ordering", []), goal_level=True)
    require_order(draft.get("order_constraints", []), goal_level=False)
    for sid, ts in actions.items():
        local = set()
        for t in ts:
            for f in map(tuple, t["requires"]):
                if f in local:
                    continue
                prod = [p for p in producers[f] if p != sid]
                prior = [p for p in prod if order[p] < order[sid]]
                if obligations and initial[f] and not prior:
                    continue
                if prior:
                    precede(prior[-1], sid, "precondition")
                elif not initial[f] and prod:
                    precede(prod[0], sid, "precondition")
            local.difference_update(map(tuple, t["consume"]))
            local.update(map(tuple, t["effects"]))
    # 载具从停靠位离开前，等待在该处装/卸同一载具的全部步骤。
    for sid, ts in actions.items():
        for t in ts:
            if t["subject"] not in sag["carriers"] or t["op"] not in (
                "convey",
                "lift",
                "carry_rail",
                "agv_group",
                "deliver_exit",
            ):
                continue
            for other, os in actions.items():
                for h in os:
                    if (
                        (not obligations or t["from_loc"] != t["to_loc"])
                        and h.get("carrier") == t["subject"]
                        and any(f[0] == "stopped_at" and f[2] == t["from_loc"] for f in h["requires"])
                    ):
                        precede(other, sid, "carrier_departure")
    # 同件加工、装配、仓储的阶段性事实须在该件交付之前成立。
    for g in goals.values():
        for next_g in goals.values():
            if (
                g["subject"] == next_g["subject"]
                and g["predicate"] in ("processed", "assembled", "stored", "loaded")
                and next_g["predicate"] in ("delivered", "returned_to_origin_slot")
            ):
                for a in terminals[g["id"]]:
                    for b in terminals[next_g["id"]]:
                        precede(a, b, "payload_goal")

    def topo():
        try:
            return list(
                TopologicalSorter({s: sorted(p, key=order.get) for s, p in parents.items()}).static_order()
            )
        except CycleError as exc:
            issue("dependency_cycle", None, str(exc.args[-1]))
            return []

    schedule = topo()
    resources = {}
    last = {}
    for sid in schedule:
        resources[sid] = {a for t in actions[sid] for a in (t["actor"], t.get("partner")) if a}
        for t in actions[sid]:
            if t["op"] in ("assemble", "process_machine", "process_tool", "index") and not t.get(
                "shared_fixture"
            ):
                resources[sid].add(sag["locations"][t["to_loc"]]["owner"])
        for res in sorted(resources[sid]):
            if res in last:
                precede(last[res], sid, "resource:" + res)
            last[res] = sid
    schedule = topo()
    ancestors = {s: set() for s in steps}
    for sid in schedule:
        for p in parents[sid]:
            ancestors[sid].update({p} | ancestors[p])
    parallel = draft.get("parallel_groups", [])
    if not isinstance(parallel, list):
        issue("parallel_format", None, "parallel_groups 应为数组")
        parallel = []
    for group in parallel:
        ids = group.get("steps") if isinstance(group, dict) else None
        if not sequence(ids) or len(set(ids)) < 2 or any(s not in steps for s in ids):
            if sequence(ids):
                illegal += sum(s not in steps for s in ids)
                references += len(ids)
            issue("parallel_reference", None, "并行组须引用不同的已知工步")
            continue
        if any(a in ancestors[b] for a in ids for b in ids):
            issue("parallel_conflict", None, "并行组有因果或资源依赖：" + "、".join(ids))
    for group in cons.get("concurrency", []):
        gids = group["goals"]
        if any(
            a in ancestors[b] or a == b
            for x in gids
            for y in gids
            if x != y
            for a in terminals[x]
            for b in terminals[y]
        ):
            issue("required_parallel", None, "订单并行目标相互依赖：" + "、".join(gids))

    state = initial.copy()
    achieved = Counter()
    coverage = {}
    destinations = {}
    stops = Counter()
    logs = []
    completed = set()
    token_kinds = {"at", "supply", "stored", "on_carrier", "held"}
    tokens = {
        f: [f"{f[1]}@{f[2]}:{i}" for i in range(n)]
        for f, n in initial.items()
        if f[0] in token_kinds - {"on_carrier"}
    }
    origin_slots = {}
    occupied = {}
    split_tokens = set()
    for carrier, c in sag["carriers"].items():
        occupied[carrier] = {}
        for item in c["instances"]:
            for b in item["bindings"]:
                slot = b["location"].split(".", 1)[-1]
                ref = b["prototype_ref"]
                cat = ref + "#" + b["category"]
                subject = cat if initial[("on_carrier", cat, carrier)] else ref
                occupied[carrier][slot] = b["material"]
                origin_slots[carrier, b["material"]] = slot
                source = ("on_carrier", subject, carrier)
                tokens.setdefault(source, []).append(b["material"])
        state["carrier_full", carrier, ""] = int(
            bool(occupied[carrier]) and len(occupied[carrier]) == c["capacity"]
        )

    def need(t, f):
        if t.get("read_once") and f in t["read_once"]:
            return 1
        if f[0] in ("stopped_at", "carrier_empty", "carrier_full", "used"):
            return 1
        if f[0] == "held" and t["op"] != "place_held":
            return 1
        if f[0] == "loaded":
            return max(
                (
                    g["subject"]["count_per_batch"]
                    for g in goals.values()
                    if g["predicate"] == "loaded"
                    and f[1].split("#")[0] == g["subject"]["ref"]
                    and (not g["subject"].get("category") or f[1].endswith("#" + g["subject"]["category"]))
                ),
                default=1,
            )
        return t["units"]

    for sid in schedule:
        if not parents[sid] <= completed:
            issue("blocked", sid, "前序工步未完成")
            continue
        ok = True
        for t in actions[sid]:
            n = t["units"]
            sub = t["subject"]
            op = t["op"]
            missing = [f for f in t["requires"] if state[tuple(f)] < need(t, f)]
            if missing:
                issue("missing_precondition", sid, f"{t['id']} 缺少 " + str(missing))
                ok = False
                break
            if op in (
                "handoff",
                "transfer",
                "unload_slot",
                "load_slot",
                "tool_take",
                "human_transfer",
                "assemble",
            ):
                if any(
                    f[0] == "held" and f[2] in (t["actor"], t.get("partner")) and v > 0
                    for f, v in state.items()
                ):
                    issue("gripper_occupied", sid, t["actor"])
                    ok = False
                    break
            if op == "dock":
                stops[sub] += 1
            if op == "store":
                place = t["to_loc"]
                rack = sag["locations"][place]["owner"]
                limits = sag["devices"][rack].get("rack_capacity", {})
                per_point = sum(v for f, v in state.items() if f[0] == "stored" and f[2] == place)
                per_rack = sum(
                    v
                    for f, v in state.items()
                    if f[0] == "stored" and sag["locations"][f[2]]["owner"] == rack
                )
                if limits and (
                    per_rack + n > limits["total"]
                    or (
                        place.split(".")[-1].startswith(("slot", "cell"))
                        and per_point + n > limits["per_cell"]
                    )
                ):
                    issue("rack_capacity", sid, f"{place} 的单元或整架容量不足")
                    ok = False
                    break
            carried = next(
                (
                    tokens.get(tuple(f), [])[: need(t, f)]
                    for f in t["consume"]
                    if f[0] in token_kinds and f[1] == sub
                ),
                [],
            )
            if op in ("load_slot", "unload_slot"):
                c = t["carrier"]
                occ = occupied[c]
                if op == "unload_slot":
                    slots = [s for s, v in occ.items() if v in carried]
                    if len(slots) < n:
                        issue("slot_stock", sid, f"{c} 中 {sub} 数量不足")
                        ok = False
                        break
                    for s in slots[:n]:
                        del occ[s]
                else:
                    allowed = [
                        s["slot_id"]
                        for s in sag["carriers"][c]["slots"]
                        if s["material_template"] == sub.split("#")[0]
                        and ("#" not in sub or s["category"] == sub.split("#", 1)[1])
                    ]
                    if cons.get("same_origin_slot") or any(
                        f[0] == "returned_to_origin_slot" for f in t["effects"]
                    ):
                        allowed = [
                            origin_slots.get((c, token))
                            for token in carried
                            if origin_slots.get((c, token)) in allowed
                        ]
                    slots = [s for s in allowed if s not in occ]
                    if len(slots) < n:
                        issue("slot_capacity", sid, f"{c} 缺少 {n} 个匹配的空槽")
                        ok = False
                        break
                    if len(carried) != n:
                        issue("payload_identity", sid, "装载物料身份缺失")
                        ok = False
                        break
                    for s, token in zip(slots, carried):
                        occ[s] = token
                state["carrier_empty", c, ""] = int(not occ)
                state["carrier_full", c, ""] = int(bool(occ) and len(occ) == sag["carriers"][c]["capacity"])
            if sub in sag["carriers"] and t["from_loc"] != t["to_loc"]:
                state["stopped_at", sub, t["from_loc"]] = 0
            for f in t["consume"]:
                key = tuple(f)
                take = need(t, f)
                state[key] -= take
                if f[0] in token_kinds:
                    del tokens.setdefault(key, [])[:take]
            for f in t["effects"]:
                key = tuple(f)
                if f[0] == "at" and f in t["requires"] and f not in t["consume"]:
                    continue
                if f[0] in ("stopped_at", "used", "carrier_empty", "carrier_full"):
                    state[key] = 1
                else:
                    state[key] += n
                if f[0] in token_kinds:
                    batch = carried or tokens.get(("at", sub, t["from_loc"]), [])[:n]
                    if f[1] != sub:
                        children = [(token, f[1]) for token in batch]
                        if any(pair in split_tokens for pair in children):
                            issue("duplicate_split", sid, "同一母材重复产生了相同子件")
                        split_tokens.update(children)
                        batch = [f"{token}/{child}" for token, child in children]
                    tokens.setdefault(key, []).extend(batch)
                achieved[key] = max(achieved[key], state[key])
            record = {"step": sid, "transition": t["id"], "units": n, "effects": t["effects"]}
            if obligations:
                record["tokens"] = carried
                if op in ("load_slot", "unload_slot"):
                    record["slots"] = slots[:n]
                if op in ("store", "retrieve"):
                    record["inventory"] = state[
                        "stored", sub, t["to_loc"] if op == "store" else t["from_loc"]
                    ]
            logs.append(record)
        if ok:
            completed.add(sid)
    storage_owners = {}
    for gid, g in goals.items():
        n = g["subject"]["count_per_batch"]
        facts = candidates["goal_facts"].get(gid, [])
        finished = [s for s in terminals[gid] if s in completed]
        reached = [
            f
            for f in facts
            if achieved[tuple(f)] >= n and any(f in t["effects"] for s in finished for t in actions[s])
        ]
        for f in facts:
            if f[0] in ("carrier_empty", "carrier_full") and state[tuple(f)] >= n:
                reached.append(f)
        hard = set(g["required_devices"] + g["required_actors"])
        related = set(finished)
        for s in finished:
            related.update(ancestors[s])
        present = {
            x
            for s in related
            for t in actions[s]
            for x in (
                t["actor"],
                t.get("partner"),
                sag["locations"][t["from_loc"]]["owner"],
                sag["locations"][t["to_loc"]]["owner"],
            )
        }
        if hard - present:
            issue("required_device", gid, "遗漏 " + str(sorted(hard - present)))
        if not candidates["goal_paths"].get(gid):
            issue("no_candidate", gid, "SAG 中没有满足该目标及硬约束的候选路径")
        choices = candidates["goal_paths"].get(gid, [])
        complete_path = any(all(t in used and used[t] in completed for t in path) for path in choices)
        if choices and not complete_path:
            issue("incomplete_path", gid, "至少一条完整候选路径及其前置转移必须兑现")
        coverage[gid] = bool(reached and complete_path and not hard - present)
        subject = g["subject"]["ref"] + (
            "#" + g["subject"]["category"] if g["subject"].get("category") else ""
        )
        contracted_pickup = any(
            t.get("rack_pickup") and t["subject"] == subject for s in related for t in actions[s]
        )
        group_sizes = cons.get("group_sizes", [])
        if (
            require_group_manifest
            and g["predicate"] == "delivered"
            and contracted_pickup
            and not any(item["goal"] == gid for item in group_sizes)
        ):
            coverage[gid] = False
            issue("group_size_missing", gid, "成组接货缺少能够与单次载荷核对的数量约束")
        for group in group_sizes:
            if group["goal"] != gid:
                continue
            moves = [
                t
                for s in related
                if s in completed
                for t in actions[s]
                if t["op"] == "agv_group" and t["subject"] == subject
            ]
            if not moves or any(t["units"] != group["count"] for t in moves):
                coverage[gid] = False
                issue("group_size", gid, f"缺少一次承载 {group['count']} 件的成组运输")
            if group.get("separate_storage"):
                racks = {
                    t["actor"]
                    for s in related
                    for t in actions[s]
                    if t["op"] == "store" and t["subject"] == subject
                }
                if not racks:
                    coverage[gid] = False
                    issue("separate_storage", gid, "分箱目标缺少已选的存放设备")
                for rack in racks:
                    if rack in storage_owners and storage_owners[rack] != subject:
                        coverage[gid] = False
                        issue("separate_storage", gid, f"{subject} 与 {storage_owners[rack]} 共用 {rack}")
                    storage_owners[rack] = subject
        if not coverage[gid]:
            issue("goal_unmet", gid, f"{g['predicate']} 的单批数量 {n} 未达成")
        destinations[gid] = {f[2] for f in reached}
    for group in cons.get("distinct_targets", []):
        seen = set()
        for gid in group:
            current = {sag["locations"].get(p, {}).get("owner", p) for p in destinations[gid]}
            if current & seen:
                issue("distinct_targets", gid, "多个目标使用同一交付设备")
            seen.update(current)
    if parsed["batches"]["unit"] == "assembly" or any(g["predicate"] == "assembled" for g in goals.values()):
        for gid, g in goals.items():
            ref = g["subject"]["ref"]
            if g["predicate"] not in ("delivered", "assembled") or not sag["materials"].get(ref, {}).get(
                "components"
            ):
                continue
            parts = [ref, *sag["materials"][ref]["components"]]
            sites = [
                {
                    sag["locations"][f[2]]["owner"]
                    for f, n in achieved.items()
                    if f[0] == "assembled"
                    and f[1].split("#")[0] == part
                    and n >= g["subject"]["count_per_batch"]
                }
                for part in parts
            ]
            if not set.intersection(*sites):
                coverage[gid] = False
                issue("assembly_members", gid, "总成及各配合件尚未在同一支承上完成装配：" + ", ".join(parts))
    if cons.get("stops_per_batch") is not None and sum(stops.values()) != cons["stops_per_batch"]:
        issue("stop_count", None, f"单批实际停靠 {sum(stops.values())}，要求 {cons['stops_per_batch']}")
    batches = parsed["batches"]
    if batches["count"] is None and not obligations:
        issue("batch_count_unknown", None, "订单未给出总批数，仅能验证单批工步")
    elif batches["count"] and batches["count"] > 1 and not batches["repeat_same_workflow"]:
        issue("batch_scope", None, "多批工艺不同，单份代表批不能证明所有批次")
    for ref, m in sag["materials"].items():
        available = m.get("initial_count")
        if (
            available is None
            or (m.get("sources") and not m.get("finite_supply"))
            or m.get("bound_counts")
            or (obligations and ref in candidates.get("inventory_sets", {}))
        ):
            continue
        demand = max(
            (
                g["subject"]["count_per_batch"]
                for g in goals.values()
                if g["subject"]["ref"] == ref and g["predicate"] in ("delivered", "assembled", "stored")
            ),
            default=0,
        ) * (batches["count"] or 1)
        if demand > available:
            issue("batch_stock", None, f"{ref} 需 {demand} 件，观测只登记 {available} 件且没有补料来源")
    unresolved = draft.get("unresolved", [])
    if not sequence(unresolved):
        issue("unresolved_format", None, "unresolved 应为字符串数组")
        unresolved = []
    for detail in [*parsed.get("unresolved", []), *unresolved]:
        issue("unresolved", None, detail)
    routes = []
    flow = []
    resolved = []
    for sid in schedule:
        ts = actions[sid]
        devices = []
        for t in ts:
            seq = [sag["locations"][t["from_loc"]]["owner"], t["actor"]]
            if obligations and t.get("positioning_only"):
                continue
            if t.get("partner"):
                seq.append(t["partner"])
            seq.append(sag["locations"][t["to_loc"]]["owner"])
            if obligations and t.get("device_path"):
                seq = t["device_path"]
            local = []
            for key in seq:
                if (
                    sag["devices"][key]["device_type"] not in ("workpiece", "workpiece_carrier")
                    and key not in local
                ):
                    local.append(key)
            for key in local:
                if not devices or key != devices[-1]:
                    devices.append(key)
            if not obligations or sag["schema_version"] != "scene-affordances/4":
                flow.extend(
                    {"step": sid, "subject": t["subject"], "from": a, "to": b}
                    for a, b in zip(local, local[1:])
                )
        if obligations and sag["schema_version"] == "scene-affordances/4" and ts:
            flow.extend(
                {"step": sid, "subject": ts[0]["subject"], "from": a, "to": b}
                for a, b in zip(devices, devices[1:])
            )
        s = steps[sid]
        after = sorted(parents[sid], key=schedule.index)
        subject = (
            "、".join(dict.fromkeys(f"{t['subject']} × {t['units']}" for t in ts)) + " " + str(s["name"])
        )
        row = {"id": sid, "subject": subject.strip(), "devices": devices, "after": after}
        explicit = {
            goals[g]["target"]
            for g in s["goal_ids"]
            if g in goals and sid in terminals[g] and goals[g]["target"]
        }
        if len(explicit) == 1:
            row["destination"] = explicit.pop()
        routes.append(row)
        if sag["schema_version"] != "scene-affordances/1":
            requires, effects = step_conditions(ts)
        else:
            # 按已冻结的前一版语义复核旧档。
            requires = [f for t in ts for f in t["requires"]]
            effects = [f for t in ts for f in t["effects"]]
        resolved.append(
            {
                **s,
                "after": after,
                "actors": sorted(resources[sid]),
                "devices": devices,
                "requires": requires,
                "effects": effects,
                "transitions": ts,
            }
        )
    projection = {"routes": routes, "unresolved": [i["detail"] for i in issues]}
    try:
        validate_device_route(
            projection,
            {
                "instances": {
                    k: {
                        "device_type": v["device_type"],
                        "asset_kind": "fixture" if v["device_type"] == "workbench" else "device",
                    }
                    for k, v in sag["devices"].items()
                }
            },
        )
    except (ValueError, TypeError, KeyError) as exc:
        issue("projection", None, str(exc))
    result = {
        "schema_version": "process-step-dag/1",
        "batches": parsed["batches"],
        "steps": resolved,
        "parallel_groups": parallel,
        "pending_geometry": [
            {"step": s, "transition": t["id"], "evidence": t["evidence"]}
            for s in schedule
            for t in actions[s]
            if t["evidence"] in ("walk_zone_unverified", "mobile_dock_candidate")
            or (
                obligations
                and (
                    t.get("pending_geometry")
                    or t["evidence"] in ("sampled_fk", "axis_dock_contact", "support_corridor")
                )
            )
        ],
        "dependencies": [{"before": a, "after": b, "reasons": sorted(rs)} for (a, b), rs in reasons.items()],
        "goal_counts": {
            gid: {
                "per_batch": g["subject"]["count_per_batch"],
                "total": (
                    g["subject"]["count_per_batch"] * batches["count"]
                    if batches["count"] is not None
                    else None
                ),
            }
            for gid, g in goals.items()
        },
        "flow_edges": flow,
        "valid": not issues,
        "goal_coverage": coverage,
        "errors": issues,
        "simulation": logs,
        "id_hallucinations": {
            "invalid": illegal,
            "references": references,
            "rate": illegal / references if references else None,
        },
    }
    return result, projection
