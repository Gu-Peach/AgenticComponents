"""独立复核阶段二提交、动作实物、控制器回执和计分分母。该模块不被搜索器使用。"""

from collections import Counter
from functools import lru_cache
from math import dist, isfinite, degrees, acos
from zipfile import ZipFile
from hashlib import sha256
import numpy as np
from scipy.spatial.transform import Rotation

from artifact_io import fingerprint, save
from project_paths import SOURCE
from stage1.prepare_scene import read_json
from .problem import file_sha, center

NAMES = {"B0": "几何默认", "B1": "逐步贪心", "B2": "均匀联合采样", "Ours": "能力引导联合求解"}
LABELS = {
    "feasible": "已知可行",
    "unknown": "未独立定性",
    "fixed_blocked": "固定轨迹受阻",
    "model_rejected": "编译拒绝",
}
PARAMS = {
    "base_world_x_delta_m": ("基座平移", "m"),
    "body_height_m": ("箱体高度", "m"),
    "handoff_world_y_yaw_center_delta_deg": ("交接偏航", "°"),
    "stroke_upper_limit_m": ("行程上限", "m"),
    "passage_width_m": ("通道净宽", "m"),
}


def change_text(change):
    if not change:
        return "原始布局"
    name, unit = PARAMS[change["parameter"]]
    return f"{name} {change['value']:g} {unit}"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def brief_error(err):
    """保留错误类型、实际工步和量纲。仅在详情展开原始引擎消息。"""
    key = err["check"]
    if key == "loaded_sweep":
        return f"{err['obstacle'].split('/')[0]} 带载扫掠与门架相交，实体重叠 {-err['physical_gap_m']*1000:.1f} mm"
    if key == "stroke":
        return f"第 {err['row']} 排需推程 {err['value_m']:.4f} m，超出上限 {-err['margin']*1000:.1f} mm"
    if key == "agv_route":
        action = "空载" if err["phase"] == "empty" else "带载"
        return f"{action}半径 {err['radius_m']:.3f} m，{err['grid_m']:g} m 网格未找到通往 {err['reference']} 的路径"
    if key == "tcp_position":
        return f"{err['actor']} 逆解残差 {err['residual_m']*1000:.1f} mm，容差 {err['scale']*1000:.1f} mm"
    if key == "reach_reserve":
        return f"{err['actor']} 目标超出连杆最大伸展范围 {-err['margin']*1000:.1f} mm"
    if key == "tool_axis":
        return f"{err['actor']} 工具接近方向偏差 {degrees(err['angular_error_rad']):.1f}°"
    if key in ("tool_sweep", "payload_gap"):
        word = "末端工具" if key == "tool_sweep" else "载荷"
        return f"{err['actor']} {word}与 {err['obstacle']} 代理体重叠 {-err['margin']*1000:.1f} mm"
    if key == "joint_clearance":
        return f"{err['actor']} 非相邻关节代理体间距不足"
    if key == "dual_arm_gap":
        return "多臂共同操作点相互干涉"
    if key == "missing_input":
        return err["reason"]
    return f"{key} 未满足，余量 {err.get('margin',0):.5g}"


@lru_cache(maxsize=2)
def fixtures(sid):
    raw = read_json(SOURCE.parent / sid / ".generated/scene.bundle.json")
    return {d["instance_id"]: d for d in raw["devices"]}, raw["process"]["task"]


def record_fields(act):
    return {**act.get("arguments", {}), **(act.get("payload") or {}).get("fields", {})}


def action_checks(req, actions, receipts, frames):
    """核对实际下发、动作完成和支承位置，提示还原时换掉的锚点、分箱、装载顺序和交付数量。"""
    sid = req["scene"]
    devices, task = fixtures(sid)
    errors = []

    def need(state, reason):
        if not state and reason not in errors:
            errors.append(reason)

    end = {x["tick"]: x["samples"] for x in frames}
    w = receipts.get("world/state", {})
    details = []
    valid = [
        a
        for a in actions
        if a.get("status") == "succeeded" and "end" in a and a.get("accepted", a["tick"]) <= a["end"]
    ]
    need(len(valid) == len(actions) > 0, "动作未全部取得成功回执")
    need(len(valid) > 0 and all(a["end"] in end for a in valid), "动作完成时缺少对应物理观测")
    need(len({a["requestId"] for a in actions}) == len(actions), "动作回执编号重复")
    counts = Counter((a["device"], a["behavior"]) for a in valid)
    inspected = set()
    parts = {item["material"]: p["id"] for p in task.get("pallets", []) for item in p["items"]}
    pallets = task.get("pallets", [])
    for op in req["operations"]:
        if op["op"] in (
            "load_slot",
            "unload_slot",
            "handoff",
            "place_held",
            "assemble",
            "tool_take",
            "tool_return",
            "transfer",
            "process_tool",
            "index",
            "process_machine",
            "human_transfer",
            "agv_group",
        ):
            key = op["device"], op["behavior"]
            inspected.add(key)
            need(counts[key] > 0, "缺少 " + "/".join(key) + " 的执行记录")
    for binding in req["bindings"]:
        ref = "scene.sorting" if binding["sorting"] else binding["reference"]
        device = binding["controller"]
        actual = [t for t in valid if t["device"] == device and record_fields(t).get("target") == ref]
        need(len(actual) > 0, "控制器未请求 " + ref)
        intended = binding["position_m"]
        prototype = devices[binding["payload"]]
        delta = center(prototype["geometry"]["bounds"]) - prototype["geometry"]["world_position"]
        if binding["kind"] == "handoff":
            delta = np.zeros(3)
        for ix, t in enumerate(actual):
            field = record_fields(t)
            obj = field.get("material")
            if not obj:
                obj = next(
                    (
                        id
                        for id, d in devices.items()
                        if d.get("subject_id") is not None and str(d["subject_id"]) == str(t.get("subjectId"))
                    ),
                    None,
                )
            if not obj:
                obj = pallets[ix]["id"] if ix < len(pallets) else binding["payload"]
            poses = end.get(t["end"], {}).get("world/state", {}).get("activePoses", {})
            pose = poses.get(obj + "/body")
            if not pose:
                need(False, f"{ref} 的实物 {obj} 缺少停稳位置")
                continue
            measured = np.asarray(pose["p"]) - delta
            error = dist(measured, intended)
            tol = 0.01 if binding["kind"] == "handoff" else 0.025
            angle = None
            if binding.get("orientation_xyzw"):
                # 引擎中的刚体旋转乘以网格初始旋转才是工件工艺帧，见 MaterialPoseObserver.targetPose。
                measured_q = (
                    Rotation.from_quat(pose["r"])
                    * Rotation.from_quat(prototype["geometry"]["world_rotation"])
                ).as_quat()
                angle = degrees(
                    2 * acos(np.clip(abs(np.dot(binding["orientation_xyzw"], measured_q)), 0.0, 1.0))
                )
                need(angle <= 2.0, f"{ref} 交接姿态偏差 {angle:.2f}°")
            need(error <= tol, f"{ref} 停位误差 {error*1000:.1f} mm")
            details.append(
                {
                    "target": ref,
                    "device": device,
                    "material": obj,
                    "request": t["requestId"],
                    "position_m": measured.tolist(),
                    "intended_m": intended,
                    "error_m": error,
                    "tolerance_m": tol,
                    "angle_deg": angle,
                    "tick": t["end"],
                }
            )
    # 箱组由控制器一次发出一条抓放请求，按实际组回执展开，检查所有组员恰好绑定到指定托盘。
    slots = req["slot_ids"]
    resolved = Counter()
    placements = []
    pick_calls = [a for a in valid if a["behavior"] == "pick_and_place"]
    grouped = receipts.get("packaging", {})
    groups = {g["members"][0]: g for g in grouped.get("groups", [])}
    catalog = {
        item["material"]: item.get("target", item.get("source")) for p in pallets for item in p["items"]
    }
    expectation = Counter()
    for entry in slots:
        if req["push"]:
            continue
        for batch in entry["batches"]:
            pid = pallets[batch - 1]["id"]
            expectation[(pid + "." + entry["slot"], entry["device"], entry["action"])] += 1
    for a in pick_calls:
        field = record_fields(a)
        source = field.get("source", "")
        target = field.get("target", "")
        material = field.get("material")
        pose = (
            end.get(a["end"], {}).get("world/state", {}).get("activePoses", {}).get(str(material) + "/body")
        )
        if pose:
            placements.append(
                {
                    "request": a["requestId"],
                    "source": source,
                    "target": target,
                    "device": a["device"],
                    "material": material,
                    "tick": a["end"],
                    "position_m": pose["p"],
                }
            )
        if not slots:
            continue
        if material in groups:
            g = groups[material]
            need(source == g["source"], "箱组实际来源与请求不符")
            for part in g["members"]:
                need(parts.get(part) == g["pallet"], "跨盘搬运箱组")
                resolved[(catalog[part], a["device"], "slot_place")] += 1
            continue
        for ref, role in ((source, "slot_pick"), (target, "slot_place")):
            if (ref, a["device"], role) in expectation:
                resolved[(ref, a["device"], role)] += 1
                if material in catalog:
                    need(catalog[material] == ref, "实际物料与槽位身份不符")
    if expectation:
        need(
            resolved == expectation,
            f"槽位分配不符，应有 {sum(expectation.values())} 条，匹配 {sum((resolved&expectation).values())} 条",
        )
    if groups:
        for i, p in enumerate(pallets, 1):
            assigned = [t for t in req["operations"] if t["op"] == "load_slot" and i in t["batches"]]
            sources = [t["source"] for t in assigned for _ in range(t["units"] // t["grip_size"])]
            actual = [g["source"] for g in groups.values() if g["pallet"] == p["id"]]
            need(actual == sources, "物料来源或四件组合顺序与选定工步不符")
            for t in assigned:
                need(
                    any(
                        a["device"] == t["target"].split(".")[0]
                        and record_fields(a).get("target") == t["target"]
                        and str(a.get("subjectId")) == str(devices[p["id"]].get("subject_id"))
                        for a in valid
                    ),
                    "分盘未到规划工位",
                )
        need(len(set(g for t in groups.values() for g in t["members"])) == len(catalog), "箱组或垫板身份缺失")
    if req["push"]:
        actor = next(t["device"] for t in req["operations"] if t["op"] == "load_slot")
        strokes = [
            a["arguments"]["position_m"]["value"]
            for a in valid
            if a["device"] == actor
            and "position_m" in a["arguments"]
            and a["arguments"]["position_m"]["value"] > 0
        ]
        need(
            len(strokes) == len(req["push"]) and np.max(np.abs(np.subtract(strokes, req["push"]))) < 0.002,
            "推板执行行程与冻结值不符",
        )
        need(len(w.get("loaded", [])) == len(catalog), "推排未全数入盘")
    if req.get("axis"):
        for a in req["axis"]:
            name = "position_m" if a["role"] == "rail" else "move_to_level"
            need(
                any(
                    t["device"] == a["key"]
                    and name in t["arguments"]
                    and abs(t["arguments"][name]["value"] - a["value"]) < 1e-5
                    for t in valid
                ),
                "执行轴未使用 " + a["reference"] + " 的投影值",
            )
    if req.get("bins"):
        for d in w.get("deposits", []):
            name = devices[d["material"]]["prototype_ref"]
            need(req["bins"][name] == d["bin"], "实际投箱设备与分配不符")
        need(
            len(w.get("deposits", [])) == sum(op["units"] for op in req["operations"] if op["op"] == "store"),
            "入箱件数不完整",
        )
    if req.get("stock") and len(req["stock"]) > 1 and any(g["ids"] for g in req["stock"]):
        installed = [record_fields(a)["material"] for a in valid if a["behavior"] == "carry_material"]
        need(installed == [k for group in req["stock"] for k in group["ids"]], "库存件实际装载顺序不符")
    planned = req["agv"]
    routes = grouped.get("routes", w.get("routes", []))
    path_error = []
    if planned:
        need(len(planned) == 2 * len(routes), "AGV 接近与带载行程数量不一致")
        for i, job in enumerate(planned[: 2 * len(routes)]):
            r = routes[i // 2]
            k = "approach" if job["phase"] == "empty" else "loaded"
            got = r[k]
            pp = job["path"]
            if len(got) != len(pp):
                need(False, "工作台重新规划了不同折线")
                continue
            err = max(dist(a, b) for a, b in zip(got, pp))
            path_error.append(err)
            need(
                err <= 0.001 and abs(r[job["phase"] + "Radius"] - job["radius_m"]) < 0.001,
                "工作台的 AGV 路径或外廓与提交不一致",
            )
    # 只对具有实际回执和物理观测的动作确认执行。控制器重算的关节曲线不提升为 E3。
    independent = any(
        w.get(k) for k in ("records", "delivered", "receipts", "deliveries", "parked", "deliveredCount")
    )
    independent = independent or any(
        receipts.get(k, {}).get("delivered") for k in ("handoff/state", "packaging")
    )
    independent = independent or bool(receipts.get("indexing/state", {}).get("operations"))
    need(independent, "未找到可核验的接收、交付或结束记录")
    return {
        "issues": errors,
        "actions_checked": len(valid),
        "behaviors_checked": len(inspected),
        "control_positions": details,
        "release_observations": placements,
        "slot_matches": sum((expectation & resolved).values()),
        "expected_slots": sum(expectation.values()),
        "group_count": len(groups),
        "agv_trips": len(routes),
        "maximum_route_error_m": max(path_error, default=None),
        "maximum_control_error_m": max((p["error_m"] for p in details), default=None),
    }


def verify_artifacts(folder, summary=None, *, probe=False):
    """每项文件均从冻结清单或上游见证追溯；接收失败回执，但不接受伪造或串单。"""
    req = read_json(folder / "request.json")
    replay = read_json(folder / "replay.json")
    for field in ("scene", "candidate_sha256", "input_hashes"):
        check(req[field] == replay[field], f"{folder} 回放与请求的 {field} 不同")
    check(replay["request_sha256"] == file_sha(folder / "request.json"), f"{folder} 被回放的请求已改变")
    for fn, digest in {**req["frozen_files"], **replay["artifact_sha256"]}.items():
        check(file_sha(folder / fn) == digest, f"{folder} 的 {fn} 内容已改变")
    if not probe:
        check(req["candidate_sha256"] == summary["candidate_sha256"], f"{folder} 提交不匹配")
        check(req["input_hashes"] == summary["hashes"], f"{folder} 输入不匹配")
    return req, replay


def measured_landings(folder, req, events, receipts, frames):
    """动作完成帧中的实物中心。将槽内中心或接收设备上的物料中心与相同坐标基准的目标配对。"""
    if "points.json" not in req["frozen_files"]:
        return []
    points = read_json(folder / "points.json")["points"]
    defs = {t["transition"]: t for t in req["operations"]}
    by_tick = {x["tick"]: x["samples"].get("world/state", {}).get("activePoses", {}) for x in frames}
    _, task = fixtures(req["scene"])
    cfg = {q["material"]: q["target"] for p in task.get("pallets", []) for q in p["items"] if "target" in q}
    grip = {x["members"][0]: x["members"] for x in receipts.get("packaging", {}).get("groups", [])}
    actual = []
    catalog = {}
    for pt in points:
        op = defs[pt["transition"]]
        if pt["role"] == "slot_place":
            for batch in pt["batches"]:
                name = task["pallets"][batch - 1]["id"] + "." + pt["slot"]
                catalog[(op["device"], name)] = pt
        if pt["role"] == "deposit":
            for key in pt.get("slots", []):
                catalog[(op["device"], op["target"], key)] = pt
    for event in events:
        if event.get("status") != "succeeded" or event["behavior"] != "pick_and_place":
            continue
        f = record_fields(event)
        first = f.get("material")
        for mat in grip.get(first, [first]):
            ref = cfg.get(mat) if first in grip else f.get("target")
            item = catalog.get((event["device"], ref)) or catalog.get(
                (event["device"], ref, f.get("source", "").split(".")[-1])
            )
            state = by_tick.get(event["end"], {}).get(str(mat) + "/body")
            if not item or not state:
                continue
            actual.append(
                {
                    "id": item["id"],
                    "material": mat,
                    "actor": item["actor"],
                    "tick": event["end"],
                    "reference": ref,
                    "target_m": item["position_m"],
                    "measured_m": state["p"],
                    "error_m": dist(item["position_m"], state["p"]),
                }
            )
    return actual


def run_evidence(folder, req, replay):
    if not replay.get("goal_succeeded"):
        receipt = folder / "receipts.json"
        state = read_json(receipt)["samples"].get("world/state", {}) if receipt.exists() else {}
        inventory = state.get("inventory", {})
        occupancy = inventory.get("occupancy") if isinstance(inventory, dict) else None
        return {
            "held_at_stop": state.get("owners", {}),
            "occupied_at_stop": occupancy,
            "received_at_stop": len(state.get("receipts", [])) if occupancy is not None else None,
            "issues": [],
            "actions_checked": replay["completed"],
            "maximum_route_error_m": None,
            "maximum_control_error_m": None,
            "agv_trips": 0,
            "slot_matches": 0,
            "control_positions": [],
        }
    events = read_json(folder / "actions.json")
    receipts = read_json(folder / "receipts.json")
    frames = read_json(folder / "observations.json")
    check(
        len(events) == replay["actions"] and len(frames) == replay["measured_frames"],
        f"{folder} 观测与回执数量不符",
    )
    audit = action_checks(req, events, receipts["samples"], frames)
    audit["measured_landings"] = measured_landings(folder, req, events, receipts["samples"], frames)
    audit["landing_max_m"] = max((a["error_m"] for a in audit["measured_landings"]), default=None)
    return audit


def grade(folder, job, label, probe=False, first=False):
    """对已归档的几何、执行动作和独立回放打分，明确诊断性复算不能救回主实验。"""
    meta = None if probe else read_json(folder / "run.json")
    req, replay = verify_artifacts(folder, meta, probe=probe)
    audit = run_evidence(folder, req, replay)
    complete = bool(replay["goal_succeeded"] and replay.get("binding_verified") and not audit["issues"])
    geometry = bool(req["geometry_feasible"])
    level = "E2" if complete else ("E1" if replay.get("binding_verified") else "E0")
    state = replay["status"]
    is_nav = label["scope"] == "navigation"
    if not geometry:
        verdict = "几何受阻"
    elif not replay.get("goal_succeeded"):
        verdict = "回放未通过"
    elif audit["issues"]:
        verdict = "执行待核"
    else:
        verdict = "导航通过" if is_nav else "整单通过"
    if probe:
        reason = "" if geometry else "偏移后超出完整支承区间"
        record = {"s_m": req["probe"]["s_m"], "offset_m": req["probe"]["offset_m"]}
    else:
        c = read_json(folder / "points.json")
        m = read_json(folder / "trajectory.json")
        check(
            meta["geometry_feasible"] == geometry == c["geometry_feasible"] == (not c["errors"]),
            str(folder) + " 的几何状态冲突",
        )
        token = fingerprint(
            [[meta["hashes"], meta["change"]], c["variables"], c["injection"], c["points"], m]
        )
        check(token == req["candidate_sha256"], str(folder) + " 的点表与候选指纹不一致")
        operations = {x["transition"]: n for n, x in enumerate(req["operations"])}
        check(len(operations) == meta["total_operations"], str(folder) + " 的转移数量错误")
        seen = set(p["transition"] for p in c["points"])
        check(seen == set(operations), str(folder) + " 的工步见证不完整")
        check(
            all(len(p["position_m"]) == 3 and all(map(isfinite, p["position_m"])) for p in c["points"]),
            "点位无效",
        )
        check(len(c["points"]) == len({p["id"] for p in c["points"]}), str(folder) + " 的落点编号重复")
        err = min(c["errors"], key=lambda x: operations[x["transition"]]) if c["errors"] else None
        reason = f"{err['step']} / {err['transition']}  " + brief_error(err) if err else ""
        counts = meta["budget"]["used"]
        selected = meta["ordinal"]
        if not first:
            trace = read_json(folder / "search.json")
            check(
                len(trace) == meta["candidate_count"] and trace[selected - 1]["variables"] == c["variables"],
                "候选未在搜索流内",
            )
            valid = [k for k in trace if k["feasible"]]
            check(bool(valid) == geometry, "遗漏可行候选")
            if valid:
                check(
                    abs(max(x["margin"] for x in valid) - c["normalized_margin"]) < 1.0e-9,
                    "选解与目标函数不符",
                )
        record = {
            "points": len(c["points"]),
            "operations": len(seen),
            "checks": len(c["checks"]),
            "variables": c["variables"],
            "phase": err["step"] if err else "",
            "first_error": err["check"] if err else "",
            "margin": c["normalized_margin"],
            "ordinal": selected,
            "candidates": meta["candidate_count"],
            "n_feasible": meta["feasible_count"],
            "ik": counts.get("ik_targets", 0),
            "sweep": counts.get("sweep_queries", 0),
            "astar": counts.get("astar_expansions", 0),
            "common_s": meta["common_preprocess_s"] + meta["layout_s"],
            "prepare_s": meta["preparation_s"],
            "solver_s": meta["budget"]["elapsed_s"],
            "first_s": meta["budget"]["first_feasible_s"],
            "checkpoints": meta["budget"]["checkpoints"],
            "limit": meta["budget"]["exhausted"] or "",
            "cache_hits": meta["cache_hits"],
            "backtracks": meta["backtracks"],
            "geometry_hash": meta.get("geometry_hash"),
            "original_geometry_hash": meta.get("original_geometry_hash"),
            "agv_length_m": sum(k.get("length_m", 0.0) for k in m if k["kind"].startswith("agv_")),
            "agv_gap_m": min((k["min_gap_m"] for k in m if "min_gap_m" in k), default=None),
            "first_hash": meta.get("first_candidate"),
            "first_ordinal": meta.get("first_ordinal"),
        }
    # 一条路径受阻、网格无路和数值逆解未收敛不能合并成整个布局不可行。
    failure = record.get("first_error")
    if state == "compile_error":
        verdict = "编译拒绝"
    elif not geometry:
        if failure == "agv_route":
            verdict = "网格未找到路"
        elif failure in ("tcp_position", "joint_limit", "tool_axis", "reach_reserve"):
            verdict = "未找到可行位姿"
        elif failure in ("loaded_sweep", "payload_gap", "tool_sweep", "joint_clearance"):
            verdict = "检测到干涉"
        elif failure == "missing_input":
            verdict = "缺少输入"
    runtime_reason = str(replay.get("error") or "")
    if not reason and runtime_reason:
        reason = runtime_reason
    if not reason and audit["issues"]:
        reason = "、".join(audit["issues"][:3])
    if not reason and not complete:
        reason = "缺少工艺参数或实物交付证据"
    save(
        folder / "audit.json",
        {
            "level": level,
            "candidate_sha256": req["candidate_sha256"],
            "scope": "仅核对实际下发的工艺锚点、动作和整单回执。控制器重算 IK 或 A*。",
            "passed": geometry and complete,
            "evidence": audit,
        },
    )
    return {
        **job,
        **record,
        "layout_label": change_text(job["change"]),
        "label": label["label"],
        "scope": label["scope"],
        "level": level,
        "verdict": verdict,
        "accepted": geometry and complete,
        "geometry": geometry,
        "goal": bool(replay["goal_succeeded"]),
        "status": state,
        "admissible": not is_nav and label["label"] == "feasible",
        "diagnostic": not geometry,
        "reason": reason,
        "runtime_reason": runtime_reason,
        "actions": replay["actions"],
        "completed": replay["completed"],
        "ticks": replay["ticks"],
        "replay_s": replay["wall_seconds"],
        "error_m": audit["maximum_control_error_m"],
        "route_error_m": audit["maximum_route_error_m"],
        "agv_trips": audit["agv_trips"],
        "slot_checks": audit["slot_matches"],
        "landing_max_m": audit.get("landing_max_m"),
        "landing_count": len(audit.get("measured_landings", [])),
        "candidate_sha256": req["candidate_sha256"],
    }


def assess(out):
    """对每个方法、配置和种子恰好计分一次。附加回放与主实验分开。"""
    proto = read_json(out / "protocol.json")
    preflight = read_json(out / "preflight.json")
    cfg = proto["plan"]
    jobs = proto["jobs"]
    with ZipFile(out / "solver-source.zip") as z:
        check(set(z.namelist()) == set(proto["sha256"]), "源码快照的文件清单变化")
        for path, h in proto["sha256"].items():
            check(sha256(z.read(path)).hexdigest() == h, "源码快照损坏 " + path)
    for name, l in preflight.items():
        if "witness" in l:
            check(file_sha(out / l["witness"]) == l["sha256"], "独立标签已变更 " + name)
    rows = []
    selectors = []
    probes = []
    by_layout = {}
    by_scene = {}
    for job in jobs:
        folder = out / job["path"]
        sid = job["scene"]
        key = sid + "/" + job["layout"]
        label = preflight[key]
        row = grade(folder, job, label)
        check(
            by_layout.setdefault(key, row["geometry_hash"]) == row["geometry_hash"], "同配置输入不一致 " + key
        )
        check(
            by_scene.setdefault(sid, row["original_geometry_hash"]) == row["original_geometry_hash"],
            "布局基准不一致",
        )
        for cnt, param in [
            ("ik", "ik_targets"),
            ("sweep", "sweep_queries"),
            ("astar", "astar_expansions"),
            ("candidates", "full_candidates"),
        ]:
            check(row[cnt] <= cfg["development_limits"][param], "查询次数超预算 " + job["path"])
        rows.append(row)
        for selector in ("selected", "first") if job["method"] == "Ours" else ("selected",):
            s = row
            if selector == "first":
                if row["first_hash"] and row["first_hash"] != row["candidate_sha256"]:
                    s = grade(folder / "first", {**job, "path": job["path"] + "/first"}, label, first=True)
                    check(s["candidate_sha256"] == row["first_hash"], "首个可行解回放错配")
                selectors.append(
                    {
                        "scene": sid,
                        "layout": job["layout"],
                        "status": row["verdict"],
                        "first_pass": s["accepted"],
                        "max_pass": row["accepted"],
                        "first_margin": s["margin"] if s["geometry"] else None,
                        "max_margin": row["margin"] if row["geometry"] else None,
                        "first_ordinal": row["first_ordinal"],
                        "max_ordinal": row["ordinal"] if row["geometry"] else None,
                        "same": s["candidate_sha256"] == row["candidate_sha256"],
                        "reason": s["reason"],
                    }
                )
            test = cfg["fixed_solution_probes"]
            if sid != test["scene"] or job["layout"] != "original":
                continue
            for offset in test["offsets_m"]:
                sample = s
                if offset and s["geometry"]:
                    probe = folder / "probes" / selector / f"{offset*1000:+.0f}mm"
                    check(
                        read_json(probe / "probe.json")["source"] == s["candidate_sha256"], "扰动更换了候选"
                    )
                    sample = grade(
                        probe, {**job, "path": probe.relative_to(out).as_posix()}, label, probe=True
                    )
                probes.append(
                    {
                        "method": job["method"],
                        "seed": job["seed"],
                        "selector": selector,
                        "offset_m": offset,
                        "nominal": s["accepted"],
                        "passed": sample["accepted"],
                        "reason": sample["reason"],
                        "path": sample["path"],
                        "source": s["candidate_sha256"],
                    }
                )
    check(
        len(rows) == len({r["path"] for r in rows}) == cfg["expected_counts"]["main_runs_with_seeds"],
        "主实验遗漏或重复",
    )
    check(len(by_layout) == cfg["expected_counts"]["configurations"], "配置数不一致")
    check(len(selectors) == len(preflight), "没有记录完整的同池对照")
    save(out / "runs.json", rows)
    save(out / "selection.json", selectors)
    save(out / "probes.json", probes)
    return rows
