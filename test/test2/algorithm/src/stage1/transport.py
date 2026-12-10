"""第一阶段只比较逻辑设备链和支线挂点。图中顺序、工艺段与模型附注分别留存。"""
from collections import defaultdict, deque
from pathlib import PurePosixPath

from .route_schema import validate_device_route


EXACT_MAIN_VERSION = "stage1-chain-topology/1"
SUPPLY_MAIN_VERSION = "stage1-chain-topology/2"
EVALUATION_VERSION = "stage1-chain-topology/3"
SUPPORTED_VERSIONS = (EXACT_MAIN_VERSION, SUPPLY_MAIN_VERSION, EVALUATION_VERSION)


def topology_reference(expected):
    """提取对照中的主线、支线身份/设备和父线锚点，兼容旧登记表的附加字段。"""
    if expected is None:
        return None
    def path(value):
        return isinstance(value,list) and bool(value) and all(isinstance(d,str) and d for d in value)
    if not isinstance(expected,dict):
        raise ValueError("预期链路应为对象")
    metadata={}
    if "basis" in expected:
        basis=expected["basis"]
        if not isinstance(basis,dict) or not isinstance(basis.get("description"),str) or not basis["description"].strip() or not path(basis.get("sources")):
            raise ValueError("复核依据需要说明和来源行号")
        for source in basis["sources"]:
            name,_,number=source.rpartition(":")
            p=PurePosixPath(name)
            if not name or p.is_absolute() or ".." in p.parts or "\\" in name or ":" in name or not number.isdigit() or int(number)<1:
                raise ValueError(f"无效的场景来源 {source}")
        metadata["basis"]={"description":basis["description"],"sources":list(basis["sources"])}
    if "required_paths" in expected:
        paths=expected["required_paths"]
        if ("main" in expected or "bindings" in expected or not isinstance(paths,list) or not paths
                or any(not path(p) or len(p)<2 or len(p)!=len(set(p)) for p in paths)):
            raise ValueError("必要链段应包含至少一对不同的相邻设备")
        return {"required_paths":paths,**metadata}
    if not path(expected.get("main")) or not isinstance(expected.get("bindings"),list):
        raise ValueError("预期链路应有非空主线设备序列 main 和支线挂点数组 bindings")
    bindings=[]
    for item in expected["bindings"]:
        if (not isinstance(item,dict) or not isinstance(item.get("at"),str) or not item["at"]
                or ("line" not in item and "devices" not in item)
                or any(not isinstance(item[k],str) or not item[k] for k in ("parent","line") if k in item)
                or ("devices" in item and not path(item["devices"]))):
            raise ValueError(f"无效的预期挂点：{item}")
        if "also_devices" in item and ("devices" not in item or not isinstance(item["also_devices"],list)
                                      or not all(path(v) for v in item["also_devices"])):
            raise ValueError("等价支线写法需要主设备序列和有效的备选序列")
        bindings.append({k:item[k] for k in ("parent","at","line","devices","also_devices") if k in item})
    return {"main":expected["main"], "bindings":bindings,**metadata}


def downstream_projection(answer):
    """独立导出阶段二使用的工艺段，缺少的可选待核列表按空数组处理。"""
    return {"routes":answer["routes"], "unresolved":answer.get("unresolved",[])}


def same_line(first, second):
    """整条线反向列写仍有相同的邻接关系，遗漏或打乱中间设备会改变链路。"""
    return first == second or first == second[::-1]


def matching_supply_endpoint(actual, expected, scene, *, extended=False):
    """只允许一端多写一个已登记的供料站，核对其直接接收设备和其余整条主线。"""
    if not actual or not expected or abs(len(actual) - len(expected)) != 1:
        return None
    longer, core = (actual, expected) if len(actual) > len(expected) else (expected, actual)
    for sequence in (longer, longer[::-1]):
        if not same_line(sequence[1:], core):
            continue
        source, receiver = sequence[:2]
        entity = scene["instances"].get(source, {})
        if source == receiver or entity.get("asset_kind") != "device" or entity.get("device_type") != "material_source_station":
            continue
        for supply in scene.get("environment", []):
            kind=supply.get("kind")
            if kind in ("finite_loaded_carrier_supply","finite_material_supply"):
                giver,target=supply.get("source_device"),supply.get("target")
            elif extended and kind=="external_pallet_exchange":
                giver,target=supply.get("source_device"),supply.get("entry")
            elif extended and kind=="parallel_machine_tending":
                giver,target=supply.get("source"),supply.get("infeed")
            else:
                continue
            if giver != source or not isinstance(target, str):
                continue
            owner, _, location = target.partition(".")
            if owner == receiver and (location or kind=="parallel_machine_tending"):
                return {"source_device":source, "receiver":receiver, "target":target, "kind":kind}
    return None


def necessary_paths(expected, chains, links):
    """检查发布工艺必经的逻辑接续。缺失可否决；只满足必要条件时保留待对照。"""
    by_id={c["id"].casefold():c for c in chains}
    edges={frozenset((a,b)) for c in chains for a,b in zip(c["devices"],c["devices"][1:])}
    # 父线挂到整个子线。未规定子端时，可由该支线承接，避免因表示粒度误报漏边。
    for link in links:
        devices=by_id[link["to"].casefold()]["devices"]
        edges.update(frozenset((link["anchor"],d)) for d in devices)
    reasons,checks=[],[]
    for path in expected["required_paths"]:
        missing=[[a,b] for a,b in zip(path,path[1:]) if frozenset((a,b)) not in edges]
        checks.append({"item":"必经链段","expected":path,"missing":missing,"matched":not missing})
        reasons.extend("运输链和挂点均缺少必经接续 "+" — ".join(edge) for edge in missing)
    return {"expected":expected,"mode":"necessary","matched":False if reasons else None,
            "checks":checks,"reasons":list(dict.fromkeys(reasons))}


def compare_example(expected, chains, links, *, scene=None, evaluation_version=EVALUATION_VERSION):
    """仅在评测时使用给定预期。节点、父子线和挂点逐项一一对应。"""
    expected = topology_reference(expected)
    if "required_paths" in expected:
        return necessary_paths(expected,chains,links)
    extended=evaluation_version==EVALUATION_VERSION
    by_id = {c["id"].casefold(): c for c in chains}
    main = by_id.get("l0", {}).get("devices", [])
    reasons, checks = [], []
    main_check = {"item":"主线", "expected":expected["main"], "actual":main, "matched":same_line(main, expected["main"])}
    if not main_check["matched"] and scene is not None:
        endpoint = matching_supply_endpoint(main, expected["main"], scene, extended=extended)
        if endpoint:
            main_check.update(matched=True, supply_endpoint=endpoint)
    checks.append(main_check)
    if not main_check["matched"]:
        reasons.append("主线应为 " + " — ".join(expected["main"]) + "，实际为 " + (" — ".join(main) or "未给出"))
    remaining = list(links)
    missing = defaultdict(list)
    for item in expected["bindings"]:
        parent = item.get("parent", "l0").casefold()
        def child_matches(j):
            key = j["to"].casefold()
            if "line" in item and key!=item["line"].casefold():
                return False
            if "devices" not in item:
                return True
            actual=by_id[key]["devices"]
            return any(same_line(actual,seq) or
                       (extended and scene is not None and matching_supply_endpoint(actual,seq,scene,extended=True))
                       for seq in (item["devices"],*item.get("also_devices",[])))
        match = next((j for j in remaining if j["from"].casefold() == parent
                      and j["anchor"] == item["at"] and child_matches(j)), None)
        checks.append({"item":"挂点", "expected":item, "matched":match is not None,
                       "actual":({"parent":match["from"], "at":match["anchor"], "line":match["to"]} if match else None)})
        if match is not None:
            remaining.remove(match)
        else:
            child = item.get("line") or " — ".join(item["devices"])
            missing[parent,item["at"]].append(child)
    extra = defaultdict(list)
    for j in remaining:
        extra[j["from"].casefold(),j["anchor"]].append(f"{j['to']}（{' — '.join(by_id[j['to'].casefold()]['devices'])}）")
    for parent,anchor in dict.fromkeys([*missing,*extra]):
        wanted,observed=missing[parent,anchor],extra[parent,anchor]
        if wanted and observed:
            reasons.append(f"{parent} 的 {anchor} 挂点支线不符。预期 {'、'.join(wanted)}，实际为 {'、'.join(observed)}")
        elif wanted:
            reasons.append(f"{parent} 的 {anchor} 挂点缺少支线 {'、'.join(wanted)}")
        else:
            reasons.append(f"{parent} 的 {anchor} 挂点多出支线 {'、'.join(observed)}")
    return {"expected":expected, "matched":not reasons, "checks":checks, "reasons":reasons}


def inspect_transport(answer, scene, expected=None, *, evaluation_version=EVALUATION_VERSION):
    """只用现场设备身份、模型首答及预期链路。工艺段能否导出单列，供第二阶段读取。"""
    chains, links, issues = [], [], []
    if evaluation_version not in SUPPORTED_VERSIONS:
        raise ValueError(f"未知链路评测版本 {evaluation_version}")
    result = {"evaluation_version":evaluation_version, "route_valid":False, "route_issue":None,
              "structure_valid":False, "passed":False, "expected_check":None, "errors":issues,
              "selected_devices":[], "transport_chains":chains, "links":links}
    if not isinstance(answer, dict):
        issues.append("首答中没有可读取的运输链")
        return result
    selected = answer.get("selected_devices")
    if isinstance(selected, list):
        result["selected_devices"] = [d for d in selected if isinstance(d, str)]
    try:
        validate_device_route(downstream_projection(answer), scene)
        result["route_valid"] = True
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        result["route_issue"] = str(exc)
    routes = answer["routes"] if result["route_valid"] else []
    equipment = {key for key, entity in scene["instances"].items() if entity["asset_kind"] == "fixture"
                 or (entity["asset_kind"] == "device" and entity["device_type"] != "workpiece")}
    by_id, owner = {}, {}

    def records(field):
        value = answer.get(field)
        if not isinstance(value, list):
            issues.append(f"{field} 应为数组")
            return []
        return value

    for row in records("transport_chains"):
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"].strip():
            issues.append("有一条线路缺少可引用的编号")
            continue
        ident = row["id"]
        key = ident.casefold()
        if key in by_id:
            issues.append(f"线路编号重复：{ident}")
            continue
        path = row.get("devices")
        if not isinstance(path, list) or not path or not all(isinstance(d, str) and d for d in path):
            issues.append(f"{ident} 没有可读取的设备序列")
            continue
        role = "main" if key == "l0" else "branch"
        if row.get("role", role) != role:
            issues.append(f"{ident} 的主支线标记与线路编号冲突")
        chain = {"id":ident, "name":str(row.get("name","")), "role":role, "devices":path,
                 "route_ids":[r["id"] for r in routes if set(path).intersection(r["devices"])], "depth":None}
        by_id[key] = chain
        chains.append(chain)
        if len(path) != len(set(path)):
            issues.append(f"{ident} 的线内设备重复")
        for d in dict.fromkeys(path):
            if d not in equipment:
                issues.append(f"{ident} 中的 {d} 并非现场设备或固定支承")
            if d in owner:
                issues.append(f"独立线路 {owner[d]} 和 {ident} 重复占用 {d}")
            else:
                owner[d] = ident
    if "l0" not in by_id:
        issues.append("缺少主线 l0")

    # links 表示挂接。用主线作根求层级，兼容从支线一侧开始书写的历史记录。
    neighbors = defaultdict(set)
    pairs = []
    for index, row in enumerate(records("links"), 1):
        if not isinstance(row, dict):
            issues.append(f"第 {index} 个挂点无法读取")
            continue
        ident = str(row.get("id") or f"j{index}")
        a, b = (str(row.get(k, "")).casefold() for k in ("from","to"))
        if a not in by_id or b not in by_id or a == b:
            issues.append(f"{ident} 引用了无效的线路关系 {a} — {b}")
            continue
        neighbors[a].add(b)
        neighbors[b].add(a)
        pairs.append((ident, a, b, row))
    depths = {}
    if "l0" in by_id:
        depths["l0"] = 0
        queue = deque(["l0"])
        while queue:
            parent = queue.popleft()
            for child in sorted(neighbors[parent] - depths.keys()):
                depths[child] = depths[parent] + 1
                queue.append(child)
    for key, chain in by_id.items():
        chain["depth"] = depths.get(key)
        if key not in depths:
            issues.append(f"{chain['id']} 未挂到主线或已连接的支线")
        elif key != "l0" and sum(depths.get(n) == depths[key]-1 for n in neighbors[key]) > 1:
            issues.append(f"{chain['id']} 有多个父线，支线归属不唯一")
    seen = set()
    for ident, a, b, row in pairs:
        if a not in depths or b not in depths:
            continue
        if depths[a] == depths[b]:
            issues.append(f"{ident} 在同层线路 {a} 与 {b} 间形成环")
            continue
        parent, child = (a,b) if depths[a] < depths[b] else (b,a)
        via = row.get("via", [])
        via = [via] if isinstance(via,str) else via
        members = by_id[parent]["devices"]
        anchor = row.get("at")
        if anchor is None and isinstance(via,list):
            # 只读取父线设备；旧字段里的子线端部和 in/out 仅是模型附注。
            candidates = {d for d in via if isinstance(d,str) and d in members}
            if len(candidates)>1:
                issues.append(f"{ident} 给出了多个不同的父线挂点")
                continue
            anchor = next(iter(candidates), None)
        if not isinstance(anchor,str) or anchor not in members:
            issues.append(f"{ident} 未给出属于 {by_id[parent]['id']} 的设备挂点")
            continue
        signature = (parent,anchor,child)
        if signature in seen:
            continue
        seen.add(signature)
        tip = next((d for d in via if isinstance(d,str) and d in by_id[child]["devices"]), None) if isinstance(via,list) else None
        links.append({"id":ident, "from":by_id[parent]["id"], "to":by_id[child]["id"], "anchor":anchor,
                      "via":[anchor,tip] if tip else [anchor], "subject":str(row.get("subject",""))})
    result["structure_valid"] = not issues
    if expected is not None:
        result["expected_check"] = compare_example(expected, chains, links,
                                                   scene=None if evaluation_version==EXACT_MAIN_VERSION else scene,
                                                   evaluation_version=evaluation_version)
        issues.extend(result["expected_check"]["reasons"])
    result["passed"] = False if issues else (result["expected_check"]["matched"] if expected is not None else None)
    issues[:] = dict.fromkeys(issues)
    return result


def case_reference(registry, sid, variant, labels=None):
    """对照表引用发布场景的身份，评分时转换为本次快照的编号。"""
    expected = registry.get(f"{sid}/{variant}", registry.get(sid) if variant == "deterministic" else None)
    return labels.reference(expected) if labels else expected


def state_for(check):
    """计算统一的阶段一状态，区分已发现的错误与尚无预期可对照的线路。"""
    if check["passed"] is None:
        return "awaiting_reference"
    return "produced" if check["passed"] else "failed"
