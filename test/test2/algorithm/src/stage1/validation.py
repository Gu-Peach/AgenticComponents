"""按模型原文检查路线、能力和交接依据。只产生诊断，保留模型自己的段 ID、设备、顺序和缺口。"""
from graphlib import TopologicalSorter
import re

from .planner import CHAIN_METHOD, project_scene
from .route_schema import index_records, validate_device_route


def route_projection(answer):
    """逐字段投影下游沿用的路线格式，不改写回答。"""
    return {key: answer[key] for key in ("routes", "unresolved")}


def inspect_plan(answer, scene, method=CHAIN_METHOD, *, revision=3, expected=None):
    """结构、证据和路线投影分别核对。视觉候选和未解前提可随合法计划一起归档。"""
    if method == CHAIN_METHOD:
        from .transport import inspect_transport
        return inspect_transport(answer,scene,expected)
    errors, observations = [], []
    result = {"route_valid": False, "errors": errors, "evidence": observations}
    if not isinstance(answer, dict):
        errors.append("回答应为 JSON 对象")
        return result
    try:
        validate_device_route(route_projection(answer), scene, fixtures=revision>=3)
        result["route_valid"] = True
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        errors.append(f"routes · {exc}")
    fields = {"routes", "unresolved"}
    if method == "work-areas":
        fields |= {"work_areas", "transport_chains", "links"}
    if set(answer) != fields:
        errors.append(f"顶层缺少 {sorted(fields - set(answer))}，多出 {sorted(set(answer) - fields)}")
    if method == "route-only" or not result["route_valid"]:
        return result
    try:
        areas, chains, links, routes = (index_records(answer[k], k) for k in
                                        ("work_areas","transport_chains","links","routes"))
    except (KeyError, TypeError, ValueError) as exc:
        errors.append(f"实体索引 · {exc}")
        return result
    if len(set(areas) | set(chains) | set(links) | set(routes)) != sum(map(len, (areas,chains,links,routes))):
        errors.append("工作区、运输链、交接和段的 ID 有重名")
    if not areas:
        errors.append("缺少订单所需的工作区")
    projection = project_scene(scene)
    devices = {k:v for k,v in projection["entities"].items()
               if (v["asset_kind"] == "device" and v["device_type"] != "workpiece")
               or (revision>=3 and v["asset_kind"]=="fixture")}
    visible = {v["view"]: {r["instance_id"] for r in v["visible"]} for v in scene["views"]}
    connections = {c["id"]:c for c in projection["connections"]}
    gaps = "\n".join(answer["unresolved"])
    def has_gap(key):
        if revision < 3:
            return key in gaps
        return bool(re.search(r"(?<![A-Za-z0-9_-])"+re.escape(key)+r"(?![A-Za-z0-9_-])",gaps))
    members, explained = {}, set()
    parents = {k:set(r["after"]) for k,r in routes.items()}
    for key in TopologicalSorter(parents).static_order():
        for prior in list(parents[key]):
            parents[key].update(parents[prior])

    def refs(key, values, allowed, *, empty=False):
        if not isinstance(values,list) or (not empty and not values) or any(not isinstance(v,str) or v not in allowed for v in values):
            raise ValueError(f"{key} 引用无效：{values!r}")
        if len(values) != len(set(values)):
            raise ValueError(f"{key} 重复引用")
        return values

    def evidence(key, record, pair, transfer=False):
        refs("端点", pair, devices)
        if len(pair) != 2:
            raise ValueError(f"{key} 的交接需要两个不同端点")
        if "connection" in record:
            c = connections.get(record["connection"])
            if not c or {c[s]["instanceId"] for s in ("a","b")} != set(pair):
                raise ValueError(f"{key} 的连接 {record['connection']} 与端点 {pair} 不匹配")
            roles = [c[s]["role"] for s in ("a","b")]
            kind = "接缝" if roles == ["conveyor_end","conveyor_end"] else "安装或随动"
            locs = {c[s]["instanceId"]: c[s]["locations"] for s in ("a","b")}
            if kind == "接缝" and (any(x.endswith(".entry") for x in locs[pair[0]]) and
                                    any(x.endswith(".exit") for x in locs[pair[1]])):
                raise ValueError(f"{key} 的输送方向与登记出入口相反")
            observations.append({"id":key, "kind":kind, "devices":pair, "connection":c["id"]})
            if transfer and kind != "接缝" and not has_gap(key):
                raise ValueError(f"{key} 以挂载支持物料交接，需记录交接依据缺口")
        if "views" in record:
            refs("views", record["views"], visible)
            for view in record["views"]:
                if not set(pair) <= visible[view]:
                    raise ValueError(f"{key} 在 {view} 无法同时看见 {pair}")
            observations.append({"id":key, "kind":"视图候选", "devices":pair, "views":record["views"]})
        if "connection" not in record and "views" not in record:
            if not has_gap(key):
                raise ValueError(f"{key} 缺少连接、视角或关联的待核说明")
            observations.append({"id":key,"kind":"待核","devices":pair})

    for key, node in {**areas, **chains}.items():
        try:
            if not isinstance(node["name"],str) or not node["name"].strip():
                raise ValueError("缺少名称")
            segments = refs("route_ids",node["route_ids"],routes)
            explained.update(segments)
            members[key] = {d for r in segments for d in routes[r]["devices"]}
            if key in areas:
                choices = node["device_skills"]
                if not isinstance(choices,dict) or not choices:
                    raise ValueError("device_skills 应为实例到能力数组的映射")
                members[key] = (members[key] | set(choices)) if revision>=3 else set(choices)
                for d, picked in choices.items():
                    ref = devices[d].get("skill_ref")
                    published = projection["skills"][ref]["capabilities"] if ref else []
                    refs(d, picked, published, empty=not published)
                for group in node.get("parallel",[]):
                    refs("parallel",group,segments)
                    if len(group)<2 or any(parents[r].intersection(group) for r in group):
                        raise ValueError("并行组包含前后依赖或不足两段")
            else:
                if node["role"] not in ("main","branch") or not isinstance(node["evidence"],list):
                    raise ValueError("role 或 evidence 类型错误")
                cited = set()
                for item in node["evidence"]:
                    pair = item.get("devices")
                    if revision>=3 and pair is None and item.get("connection") in connections:
                        c=connections[item["connection"]]
                        ends={c[s]["instanceId"] for s in ("a","b")}
                        matches={p for rid in segments for p in zip(routes[rid]["devices"],routes[rid]["devices"][1:])
                                 if set(p)==ends}
                        if len(matches)==1:
                            pair=list(matches.pop())
                    if pair is None:
                        raise KeyError("devices")
                    if not set(pair) <= members[key]:
                        raise ValueError(f"证据端点超出该链路线：{pair}")
                    if revision>=3 and len(pair)==1 and len(members[key])==1 and "connection" not in item:
                        refs("views",item["views"],visible)
                        if not all(pair[0] in visible[v] for v in item["views"]):
                            raise ValueError(f"{key} 的设备在所引视角不可见")
                        observations.append({"id":key,"kind":"单设备可见","devices":pair,"views":item["views"]})
                        continue
                    evidence(key,item,pair)
                    cited.add(tuple(pair))
                for rid in (segments if revision>=2 else ()):
                    path = routes[rid]["devices"]
                    for start,end in zip(path,path[1:]):
                        if (start,end) in cited or (end,start) in cited:
                            continue
                        observations.append({"id":key,"kind":"待核","devices":[start,end],"route":rid})
                        if not has_gap(key) and not has_gap(rid):
                            raise ValueError(f"{rid} 的 {start} → {end} 未给出接续依据或待核说明")
        except (TypeError, KeyError, ValueError, AttributeError) as exc:
            errors.append(f"{key} · {exc}")
    for key, link in links.items():
        try:
            left, right = members[link["from"]], members[link["to"]]
            if link["from"] == link["to"] or not isinstance(link["subject"],str) or not link["subject"].strip():
                raise ValueError("无有效交接来源、去向或载荷")
            segments = refs("route_ids",link["route_ids"],routes)
            via = refs("via",link["via"],devices)
            if len(via)==1:
                if via[0] not in left & right:
                    raise ValueError(f"两侧未共用设备 {via[0]}")
                observations.append({"id":key,"kind":"共用设备","devices":via})
            else:
                if len(via)!=2 or via[0] not in left or via[1] not in right:
                    raise ValueError(f"交接两端与区或链不符 {via}")
                if revision>=3 and "evidence" in link:
                    records=link["evidence"]
                    if not isinstance(records,list):
                        raise ValueError("交接证据须为数组")
                    for item in records:
                        if item.get("devices",via)!=via:
                            raise ValueError("证据端点与 via 不同")
                        evidence(key,item,via,transfer=True)
                    if not records or "connection" in link or "views" in link:
                        evidence(key,link,via,transfer=True)
                else:
                    evidence(key,link,via,transfer=True)
            for node in (link["from"],link["to"]):
                if not set(segments).intersection((areas.get(node) or chains[node])["route_ids"]):
                    raise ValueError(f"缺少 {node} 一侧的关联路线段")
        except (TypeError, KeyError, ValueError, AttributeError) as exc:
            errors.append(f"{key} · {exc}")
    if set(routes) - explained:
        errors.append(f"未归属工作区或链的路线段 {sorted(set(routes)-explained)}")
    return result
