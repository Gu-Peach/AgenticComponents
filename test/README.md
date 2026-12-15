# 数字孪生车间研究 · 三个研究点与当前进展

三个研究点沿同一份生产订单衔接：研究点一提供设备契约、工艺语言和执行依据；研究点二结合三维场景确定物料经过哪些设备、在哪里交接；研究点三接收路径和点位，生成可执行程序，并验证这份程序在不同工况下的表现。

| 研究点 | 当前进展 | 阅读入口 |
| --- | --- | --- |
| **一 · 异构设备建模与行为 DSL** | 工作台已有十一类设备模板和 `ac-declarative/0.4`。18 场原任务中 17 场完整交付，S06 第四件因带载净空不足受控停止。另对六场 60 个输入开展配对、消融与独立验收。 | [结果与复核](test1/README.md) · [实验设计](test1/研究点一实验设计.md) · [论文导读](test1/papers/README.md) · [声明式 DSL 研究原型](test1/dsl_new/README.md) · [工作台设备契约](../apps/public/specs/device-contract.md) · [工作台 DSL 规范](../apps/public/specs/dsl.md) |
| **二 · 面向三维场景的工艺路径规划** | v10 的 18 份原始订单均通过工步核验。第二阶段 v3 有 17 场通过整单验证，S06 第四件升降受阻。 | [两阶段结果](test2/report/index.html) · [工艺落点](test2/algorithm/results/stage2-geometry-v3/figures/index.html) · [算法与复现](test2/README.md) |
| **三 · Agent 生成工艺 DSL 与程序鲁棒性验证** | 已确定任务基线和首个 S01 验收实验。待实现的是由 Agent 选择设备行为、绑定参数、生成确定性 DSL，并在固定程序版本上开展名义、扰动和边界测试。 | [研究任务、输入与验收口径](test3/docs/研究.md) |

## 用 S01 区分规划证据与程序验证

按当前数据集编号，S01 由 R2 向 C3 分拣灰件，R1 向 C2 分拣棕件，空盘由 C1 退出。Ours 共享停位距 C1 入口约 1.1131 m。名义值及 −25 mm 偏移完成交付，+25 mm 偏移时控制器姿态误差超限。[工艺落点和执行记录](test2/algorithm/results/stage2-geometry-v3/S01/index.html) · [偏移试验](test2/algorithm/results/stage2-geometry-v3/tables/fixed-offsets.csv)

这些回放使用已有的 S01 参考 DSL，验证的是规划点能否支撑订单执行。研究点三将对 **Agent 实际生成的 DSL** 保留源文件、版本与编译结果，按独立任务书检查逐件交付、空盘退出、预期受控停止等属性，并给出测试范围与通过情况。

## 从 README 读到源码

1. **研究点一**：先看 [DSL 原型 README](test1/dsl_new/README.md)，再沿 [S01 原型工艺](test1/dsl_new/processes/S01/process.py) 阅读 [声明式前端](test1/dsl_new/tools/declarative_frontend.py) 和 [设备契约校验器](test1/dsl_new/asset_contracts/tools/validate_device_specs.py)。此处保存 `0.3` 原型；核对当前发布行为时，对照工作台的 [S01 工艺](../apps/public/scene/S01/process.py) 和 [场景编译器](../apps/scripts/build-scene-catalog.py)。
2. **研究点二**：先读 [研究 README](test2/README.md) 与 [输入格式](test2/dataset/README.md)。沿 [场景观测生成](test2/algorithm/src/stage1/prepare_scene.py) → [设备路线规划](test2/algorithm/src/stage1/planner.py) → [工艺点求解入口](test2/algorithm/src/stage2/planner.py) 阅读。要核对停位怎样选出，查看 [工作空间与 IK](test2/algorithm/src/stage2/rules/motion/arm_workspace.py)、[逐槽筛选](test2/algorithm/src/stage2/rules/motion/shared_pallet_stop.py) 和 [回放接口](test2/algorithm/src/stage2/replay.py)，再对照 [回归测试](test2/algorithm/tests/)。
3. **研究点三**：当前 `test3/` 提供[任务基线](test3/docs/研究.md)。理解待开发接口时，将研究点二的[工艺点表](test2/algorithm/results/stage2-geometry-v3/S01/original/Ours/points.json)与工作台的[独立任务书](../apps/public/scene/S01/task-spec.json)、[三盘交付验收测试](../apps/tests/assembly/s01-integration.test.ts)对读。
