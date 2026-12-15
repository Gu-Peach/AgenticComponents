"""第二阶段入口。工步协议走四类几何求解器，历史文件仅通过旧协议入口复算。"""

from artifact_io import save
from project_paths import ALGORITHM
from stage1.prepare_scene import read_json
from .problem import configure, load_problem
from .search import solve
from .validation import freeze_submission, replay_batch

CONFIG = ALGORITHM / "experiments/stage2-validation.json"


def plan_case(*args, **kwargs):
    """兼容历史运输链的调用签名，旧模块不进入工步规划。"""
    from .legacy_planner import plan_case as legacy

    return legacy(*args, **kwargs)


def publish(folder, root, problem, result, candidate=None):
    """候选、轨迹、指标、搜索流分文件保存。主记录最后落盘，供中断后安全续跑。"""
    selected = candidate if candidate is not None else result["candidate"]
    if selected is not None:
        freeze_submission(folder, root, problem, selected)
    summary = {k: v for k, v in result.items() if k not in ("candidate", "first_feasible", "search")}
    summary["candidate_sha256"] = selected["candidate_sha256"] if selected else None
    summary["ordinal"] = selected["ordinal"] if selected else None
    summary["candidate_count"] = len(result["search"])
    summary["feasible_count"] = sum(c["feasible"] for c in result["search"])
    if candidate is None:
        save(folder / "search.json", result["search"])
    save(folder / "run.json", summary)
    return summary


def plan_steps(root, sid, variant, folder, *, replay=True):
    """供 both 和单场 stage2 使用。阶段一未形成完整订单时不得调用历史脚本补答案。"""
    status = read_json(root / sid / variant / "stage1/status.json")
    if status["status"] != "produced":
        state = {"status": "blocked_by_stage1", "error": status.get("error")}
    else:
        data = configure(load_problem(root, sid, variant))
        if not (folder / "run.json").exists():
            result = solve(data, read_json(CONFIG))
            publish(folder, root, data, result)
        summary = read_json(folder / "run.json")
        if (
            summary["hashes"] != data["input_hashes"]
            or summary["scene"] != sid
            or summary["variant"] != variant
        ):
            raise ValueError("已有记录使用了不同的输入，需指定新的结果目录")
        state = {
            "status": "produced" if summary["geometry_feasible"] else "geometry_blocked",
            "geometry_feasible": summary["geometry_feasible"],
            "candidate_sha256": summary["candidate_sha256"],
        }
        if replay and summary["candidate_sha256"]:
            queue = folder / "queue.json"
            save(queue, [str(folder.resolve())])
            process = replay_batch(queue)
            if process.returncode:
                raise RuntimeError(process.stderr[-1600:])
            recorded = read_json(folder / "replay.json")
            state["replay_status"] = recorded["status"]
            state["goal_succeeded"] = recorded["goal_succeeded"]
    save(folder / "status.json", state)
    return state
