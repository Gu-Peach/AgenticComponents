"""正式对比前的独立标签。只读取开发回放，禁止用待测方法自己的成功或失败回填标签。"""

from project_paths import RESULTS

from artifact_io import save
from stage1.prepare_scene import read_json
from .problem import file_sha


def register(out):
    path = out / "preflight.json"
    if path.exists():
        return read_json(path)
    protocol = read_json(out / "protocol.json")
    table = {}
    for job in protocol["jobs"]:
        name = job["scene"] + "/" + job["layout"]
        if name in table:
            continue
        sid = job["scene"]
        change = job["change"]
        category = "unknown"
        reason = "缺少完全相同布局的独立成功见证"
        scope = "navigation" if change and change["parameter"] == "passage_width_m" else "workbench"
        entry = {"scope": scope, "change": change}
        source = out / "development" / sid
        stage = protocol["plan"]["stage1"]
        ledger = read_json(RESULTS / stage["run"] / sid / stage["variant"] / "stage1/execution.json")
        ordered_stock = len(ledger["runs"]) > 1 and any(r.get("stock") for r in ledger["runs"])
        grouped = any(
            t.startswith("GLB/") for r in ledger["runs"] for line in r["receipts"] for t in line["tokens"]
        )
        for file in sorted(source.glob("*/replay.json"), key=lambda p: p.stat().st_mtime):
            check = read_json(file)
            req = read_json(file.parent / "request.json")
            # 库存换序和分组上料必须有与第一阶段账本对齐的独立运行，不能以原发布顺序代替。
            allocation = {r["kind"] for r in check.get("injection", [])}
            if grouped and "grouped_load" not in allocation:
                continue
            if ordered_stock and "stock_order" not in allocation:
                continue
            delta = req.get("change")
            if change is None and delta is not None or change is not None and delta is None:
                continue
            if delta and (delta["parameter"], delta["value"]) != (change["parameter"], change["value"]):
                continue
            if check["input_hashes"]["steps"] != req["input_hashes"]["steps"] or check[
                "request_sha256"
            ] != file_sha(file.parent / "request.json"):
                raise ValueError("开发回放请求与归档不一致")
            if check.get("goal_succeeded") and check.get("binding_verified"):
                category = "feasible"
                reason = "同一分工与布局的开发回放交付成功"
            elif check.get("error") and "loaded lift motion intersects" in check["error"]:
                category = "fixed_blocked"
                reason = "给定层位和轴序列带载碰撞，仅作为固定轨迹负例"
            elif check["status"] == "compile_error":
                category = "model_rejected"
                reason = "工作台编译期拒绝，排除于可行分母"
            else:
                continue
            entry.update(witness=file.relative_to(out).as_posix(), sha256=file_sha(file))
            break
        if scope == "navigation":
            reason = "仅改变导航障碍，未生成碰撞实体。" + reason
        table[name] = {**entry, "label": category, "reason": reason}
    save(path, table)
    return table
