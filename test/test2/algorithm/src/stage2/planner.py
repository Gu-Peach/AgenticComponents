"""单组订单的第二阶段入口。S01 走共享停位搜索和参考程序回放，其余场景在已标定及可派生的工艺点目录中选点。"""
from types import SimpleNamespace

from artifact_io import fingerprint, save
from entity_labels import dataset_labels
from stage1.legacy import observed_scene
from stage1.prepare_scene import read_json
from .catalog_points import plan_points
from .intent import check_intent, instruction_request, instruction_task, intent_request
from .sorting import solve_sorting


def plan_case(dataset, source, task, folder, model, variant, ask):
    """读取同一场景、同一订单的第一阶段产物，保存点位需求，并按适用的求解规则生成几何结果。"""
    if task["scene_id"] != "S01":
        plan_points(dataset, source, task, folder, model, ask, save, variant=variant)
        return

    scene = read_json(dataset / "scene.json")
    if variant is not None:
        scene = observed_scene(scene, variant)
    route = read_json(folder / "stage1/S01-route.json")
    output = folder / "stage2"
    payload = (intent_request(scene, task, route, False, model) if variant is not None
               else instruction_request(scene, task["instruction"], route, model))

    def record_and_check(intent):
        """先保留模型对 S01 的点位需求，再检查它与已选路线是否相符，使校验失败也能追溯。"""
        save(output / "intent.json", {"model": model, "input_sha256": fingerprint([task, route, scene]),
                                     "intent": intent})
        checked_task = task if variant is not None else instruction_task(scene, task, intent)
        check_intent(intent, scene, checked_task, route)

    intent, _ = ask(payload, record_and_check)
    args = SimpleNamespace(source=source, use_declared_stop=False, replay_budget=5, probe_offset=.025)
    checked_task = task if variant is not None else instruction_task(scene, task, intent)
    solve_sorting(args, output, scene, checked_task, route, intent, model,
                  strict_reference=True, labels=dataset_labels(dataset, scene))
