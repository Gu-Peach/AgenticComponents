"""One versioned job. Each stage produces its own serialisable evidence."""

from pathlib import Path
import json
import time
from algorithms.contracts import Issue, require, read, save, digest, VERSIONS
from algorithms.scene.assembly import assemble
from algorithms.verification import task_spec
from algorithms.scene.observe import observe, load_observation
from algorithms.planning.order import parse
from algorithms.planning.routes import build_graph, plan_routes
from algorithms.planning.points import solve, problem
from .agents import Agent, proposal, check_waves


def run(
    folder,
    snapshot,
    order,
    mode="plan",
    provider="local",
    emit=lambda *a, **kw: None,
    resume=None,
    control_call=False,
    submission_hash=None,
    parent_job_id=None,
    trial_limit_ms=None,
):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    result = {
        "schema": "ac-job/1",
        "versions": VERSIONS,
        "sceneId": snapshot["sceneId"],
        "revision": snapshot["revision"],
        "snapshotHash": submission_hash or digest(snapshot),
        "canonicalSnapshotHash": digest(snapshot),
        "jobId": folder.name,
        "orderHash": digest(order),
        "provider": provider,
        "status": "working",
    }
    if parent_job_id:
        result["parentJobId"] = parent_job_id
    stage = "observation"
    agent = Agent(provider, folder, lambda event, message, **kw: emit(stage, message, event=event, **kw))

    def finish(status):
        result.update(status=status, duration_s=round(time.monotonic() - started, 3), modelCalls=agent.calls)
        save(folder / "result.json", result)
        return result

    try:
        emit(stage, "读取当前场景和设备契约")
        scene = assemble(snapshot, folder.parent.parent / "assets", folder / "source")
        obs_dir = folder / "observation"
        if resume:
            import shutil

            prior = read(resume / "result.json")
            require(
                prior["status"] == "planned"
                and all(result[k] == prior[k] for k in ("versions", "snapshotHash", "orderHash", "provider")),
                "STALE",
                "已选方案与当前输入不匹配，请重新规划",
            )
            for required_file in (
                "observation/id-map.json",
                "observation/scene.json",
                "observation/top.png",
                "observation/oblique.png",
                "proposal.json",
                "stage1/steps.json",
                "stage1/execution.json",
                "stage1/status.json",
                "sag.json",
                "points.json",
                "trajectory.json",
            ):
                require(
                    (resume / required_file).is_file(),
                    "MISSING_ARTIFACT",
                    f"修订 v{scene.revision} 缺少 {required_file}，请重新规划",
                    file=required_file,
                )
            shutil.copytree(resume / "observation", obs_dir)
            obs, ids = load_observation(scene, obs_dir)
        else:
            obs, ids = observe(scene, obs_dir)
        result["mapping"] = ids["entities"]
        result["views"] = obs["views"]
        result["modelHash"] = scene.model_hash
        sag = build_graph(scene, obs, ids)
        save(folder / "sag.json", sag)
        emit(
            stage, f"已核对 {len(scene.devices)} 个实例、{len(obs['connections'])} 条连接和双视图", done=True
        )
        stage = "routes"
        task = parse(scene, order, ids)
        save(folder / "tasks.json", [task])
        result["order"] = task
        emit(stage, "解析物料和目标，编排设备动作")
        network = plan_routes(scene, task, sag)
        selected = task["requirements"].get("required_actor")
        if selected is not None:
            require(isinstance(selected, str) and any(
                selected == t["actor"] for step in network.steps for t in step["transitions"]
            ), "ACTOR_MISMATCH", f"{selected} 未承担本单可调度的工步，请核对设备选择")
            network.meta["required_actor"] = selected
        if resume:
            schedule = read(resume / "proposal.json")
            require(schedule == prior["proposal"], "STALE", "原调度提案已变化")
            check_waves(network.steps, schedule["waves"])
        else:
            schedule = proposal(network, agent, obs, ids)
        save(folder / "proposal.json", schedule)
        plan, execution, status = network.freeze()
        plan["waves"] = schedule["waves"]
        status["steps_sha256"] = digest(plan)
        for key, data in (
            ("steps", plan),
            ("execution", execution),
            ("status", status),
            ("validation", {"valid": True, "order_complete": True, "route_valid": True}),
        ):
            save(folder / "stage1" / (key + ".json"), data)
        result.update(
            steps=plan["steps"], batches=plan["batches"], proposal=schedule, routeHash=status["steps_sha256"]
        )
        emit(stage, f"整单核验通过 · {len(plan['steps'])} 个工步 · {len(execution['runs'])} 批", done=True)
        stage = "points"
        emit(stage, "解析世界坐标系，检查工作空间和支承条件")
        # The second stage consumes the published documents, also on a cold run.
        loaded = [
            read(folder / name)
            for name in ("sag.json", "stage1/steps.json", "stage1/execution.json", "stage1/status.json")
        ]
        if resume:
            originals = [
                read(resume / name)
                for name in ("sag.json", "stage1/steps.json", "stage1/execution.json", "stage1/status.json")
            ]
            require(
                loaded == originals and prior["routeHash"] == digest(plan),
                "STALE",
                "原场景图、工步或执行展开已经变化",
            )
        data = problem(scene, *loaded, read(obs_dir / "id-map.json"))
        save(folder / "problem.json", data)
        if resume:
            points = read(resume / "points.json")
            motion = read(resume / "trajectory.json")
            require(
                digest({k: v for k, v in points.items() if k != "candidate_sha256"})
                == points["candidate_sha256"]
                == prior["points"]["candidate_sha256"]
                and points["input_hashes"] == data["input_hashes"]
                and digest(motion) == prior["motionHash"],
                "STALE",
                "冻结点表输入或内容发生变化",
            )
        else:
            points, motion = solve(scene, data, ids, task["kind"])
        save(folder / "points.json", points)
        save(folder / "trajectory.json", motion)
        result.update(points=points, motionHash=digest(motion))
        if not points["geometry_feasible"]:
            err = points["error"]
            raise Issue(
                err["code"], err["message"], **{k: v for k, v in err.items() if k not in ("code", "message")}
            )
        request = {
            "scene_id": scene.sid,
            "input_hashes": data["input_hashes"],
            "bindings": points["bindings"],
            "mapping": ids["inverse"],
            "candidate_sha256": points["candidate_sha256"],
            "trajectory_sha256": digest(motion),
        }
        save(folder / "request.json", request)
        save(
            folder / "run.json",
            {
                "inputs": data["input_hashes"],
                "geometry_feasible": True,
                "candidate_sha256": points["candidate_sha256"],
            },
        )
        emit(stage, f"已冻结 {len(points['points'])} 个工艺点、{len(points['segments'])} 条路径段", done=True)
        if mode == "plan":
            return finish("planned")
        stage = "generate"
        # Freeze the independently built acceptance criteria before asking for any code.
        goal = task_spec(scene, network.order, network.roles, network.meta)
        save(folder / "task-spec.json", goal)
        goal_hash = digest(goal)
        emit(stage, "调用工艺代码生成子 Agent，检查载荷与资源依赖")
        if control_call:
            control = proposal(network, agent, obs, ids, True, points)
            save(folder / "control-proposal.json", control)
            result["controlProposal"] = control
        else:
            control = schedule
        from algorithms.generation import generate, compile_program

        program = generate(scene, network, plan, execution, points, control, folder, goal_hash,
                           trial_limit_ms=trial_limit_ms)
        result["program"] = program
        emit(stage, "已生成确定性工艺程序 · " + program["hash"][:12], done=True)
        stage = "compile"
        emit(stage, "独立重编译，核对设备行为与任务书")
        compiled = compile_program(scene, program, points, folder)
        result.update(compiled=compiled)
        emit(stage, "编译与版本校验完成，等待仿真准备", done=True)
        return finish("ready")
    except Issue as exc:
        issue = exc
    except Exception as exc:
        # Diagnostics are data only and never include process environment or a stack trace.
        issue = Issue(
            "VALIDATION",
            (
                str(exc)[:360]
                if isinstance(exc, (KeyError, ValueError, TypeError))
                else "平台处理失败 · " + type(exc).__name__
            ),
        )
    result["error"] = {"stage": stage, "code": issue.code, "message": str(issue), **issue.details}
    emit(
        stage,
        str(issue),
        level="warning" if issue.code == "CLARIFY" else "error",
        code=issue.code,
        details=issue.details,
    )
    return finish("clarify" if issue.code == "CLARIFY" else "blocked")
