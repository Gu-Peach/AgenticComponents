"""Separate product baseline using the same new plan proposals with deterministic binding.
A platform result is never substituted for a failed direct authoring attempt.
"""

from algorithms.contracts import read, save, APPS, digest, require
from algorithms.generation import compile_program, generate
from algorithms.planning.routes import plan_routes
from algorithms.planning.points import problem, solve
from algorithms.scene.assembly import assemble
from algorithms.harness.agents import check_waves, local_waves
from algorithms.verification import task_spec
from .transport import ROOT, IDS, PROVIDERS
from .planning import grade


def build(provider, key):
    shared = ROOT / "shared" / key
    model = ROOT / provider / key / "plan/0"
    dest = ROOT / "assisted" / provider / key
    if (dest / "result.json").exists():
        return
    snap = read(shared / "snapshot.json")
    task = read(shared / "tasks.json")[0]
    sag = read(shared / "sag.json")
    ids = read(shared / "observation/id-map.json")
    scene = assemble(snap, APPS / ".agentic/assets")
    net = plan_routes(scene, task, sag)
    plan, execution, status = net.freeze()
    score = grade(read(model / "answer.json"), plan, read(shared / "score-key.json"))
    waves = score["waves"] if score["valid"] else local_waves(plan["steps"])
    check_waves(plan["steps"], waves)
    plan["waves"] = waves
    status["steps_sha256"] = digest(plan)
    data = problem(scene, sag, plan, execution, status, ids)
    points, motion = solve(scene, data, ids, task["kind"])
    shared_points = read(shared / "points.json")
    require(
        points["points"] == shared_points["points"] and points["segments"] == shared_points["segments"],
        "GEOMETRY",
        "坐标与公共题目不同",
    )
    for file, doc in (
        ("snapshot", snap),
        ("stage1/steps", plan),
        ("stage1/status", status),
        ("stage1/execution", execution),
        ("points", points),
        ("trajectory", motion),
    ):
        save(dest / (file + ".json"), doc)
    result = {
        "jobId": key,
        "sceneId": scene.sid,
        "revision": scene.revision,
        "provider": provider,
        "steps": plan["steps"],
        "order": task,
        "motionHash": digest(motion),
        "routeHash": digest(plan),
        "points": points,
        "usedPlannerFallback": not score["valid"],
    }
    if points["geometry_feasible"]:
        goal = task_spec(scene, task, net.roles, net.meta)
        require(goal == read(shared / "task-spec.json"), "GOAL", "验收目标不同")
        save(dest / "task-spec.json", goal)
        program = generate(
            scene, net, plan, execution, points, dict(waves=waves, valid=score["valid"]), dest, digest(goal)
        )
        result.update(status="ready", program=program, compiled=compile_program(scene, program, points, dest))
    else:
        require(key == "S06" and points["error"]["material"] == "M04", "BLOCK", "意外阻断")
        result.update(status="blocked", error=points["error"])
    save(dest / "result.json", result)
    print(provider, key, result["status"], flush=True)


if __name__ == "__main__":
    for k in IDS:
        for name in PROVIDERS:
            build(name, k)
