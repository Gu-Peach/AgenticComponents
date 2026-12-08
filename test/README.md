# 数字孪生车间研究 · 三个研究点与当前进展

三个研究点沿同一份生产订单衔接：研究点一提供设备契约、工艺语言和执行依据；研究点二结合三维场景确定物料经过哪些设备、在哪里交接；研究点三接收路径和点位，生成可执行程序，并验证这份程序在不同工况下的表现。

| 研究点 | 当前进展 | 阅读入口 |
| --- | --- | --- |
| **一 · 异构设备建模与行为 DSL** | 基础建模与执行链已基本完成。工作台已有十一类设备模板和 `ac-declarative/0.4`，S01–S18 已接入仿真。S06 的四件任务在第四件因带载净空不足受控停止。 | [声明式 DSL 研究原型](test1/dsl_new/README.md) · [工作台设备契约](../apps/public/specs/device-contract.md) · [工作台 DSL 规范](../apps/public/specs/dsl.md) |
| **二 · 面向三维场景的工艺路径规划** | S01–S18 已完成原订单与仅给生产目标的双输入对照。36 组中 30 组形成有效路线，21 组生成最终点表。保留模型原文、失败诊断和参考程序回放。 | [双输入结果与反馈](test2/algorithm/results-input-comparison/README.md) · [主路线图](test2/algorithm/results-input-comparison/结果视图.md) · [算法与复现](test2/README.md) · [上一轮结果](test2/algorithm/results/README.md) |
| **三 · Agent 生成工艺 DSL 与程序鲁棒性验证** | 已确定任务基线和首个 S01 验收实验。待实现的是由 Agent 选择设备行为、绑定参数、生成确定性 DSL，并在固定程序版本上开展名义、扰动和边界测试。 | [研究任务、输入与验收口径](test3/docs/研究.md) |

## 用 S01 区分规划证据与程序验证

研究点二已得到四段设备路径：满盘经 F1 → C1 → C2，灰件经 R1 → C4，棕件经 R2 → C3，两支清空托盘后由 C2 送出。求解出的停位距 C2 入口约 **1.000004 m**，共记录 **95 条工艺点**。在工作台候选仿真配置下，名义停位和沿线 ±25 mm 两个离散偏移均完成三盘 **36 件**交付和三个空盘退出。[主工艺路径图](test2/algorithm/results/S01/stage2/views/main-route-top.png) · [点表](test2/algorithm/results/S01/stage2/result.json) · [名义回放](test2/algorithm/results/S01/stage2/replays.json) · [偏移回放](test2/algorithm/results/S01/stage2/offset-replays.json)

这些回放使用已有的 S01 参考 DSL，验证的是规划点能否支撑订单执行。研究点三将对 **Agent 实际生成的 DSL** 保留源文件、版本与编译结果，按独立任务书检查逐件交付、空盘退出、预期受控停止等属性，并给出测试范围与通过情况。

## 从 README 读到源码

1. **研究点一**：先看 [DSL 原型 README](test1/dsl_new/README.md)，再沿 [S01 原型工艺](test1/dsl_new/processes/S01/process.py) 阅读 [声明式前端](test1/dsl_new/tools/declarative_frontend.py) 和 [设备契约校验器](test1/dsl_new/asset_contracts/tools/validate_device_specs.py)。此处保存 `0.3` 原型；核对当前发布行为时，对照工作台的 [S01 工艺](../apps/public/scene/S01/process.py) 和 [场景编译器](../apps/scripts/build-scene-catalog.py)。
2. **研究点二**：先读 [研究 README](test2/README.md) 与 [输入格式](test2/dataset/README.md)。沿 [场景观测生成](test2/algorithm/src/stage1/prepare_scene.py) → [设备路线规划](test2/algorithm/src/stage1/planner.py) → [工艺点求解入口](test2/algorithm/src/stage2/planner.py) 阅读。要核对停位怎样选出，查看 [工作空间与 IK](test2/algorithm/src/stage2/rules/motion/arm_workspace.py)、[逐槽筛选](test2/algorithm/src/stage2/rules/motion/shared_pallet_stop.py) 和 [回放接口](test2/algorithm/src/stage2/replay.py)，再对照 [回归测试](test2/algorithm/tests/)。
3. **研究点三**：当前 `test3/` 提供[任务基线](test3/docs/研究.md)。理解待开发接口时，将研究点二的[场景目标](test2/algorithm/results/S01/stage2/scene-target.json)与工作台的[独立任务书](../apps/public/scene/S01/task-spec.json)、[三盘交付验收测试](../apps/tests/assembly/s01-integration.test.ts)对读。
