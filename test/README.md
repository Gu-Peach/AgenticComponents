# 数字孪生车间研究 · 三个研究点与当前进展

三个研究点沿同一份生产订单衔接：研究点一提供设备契约、工艺语言和执行依据；研究点二结合三维场景确定物料经过哪些设备、在哪里交接；研究点三沿用已有技能分工，绑定参数、合成工艺控制树、生成并修复程序，最后在不同工况下验证固定提交。

| 研究点 | 当前进展 | 阅读入口 |
| --- | --- | --- |
| **一 · 异构设备建模与行为 DSL** | 第二章从编译与整单执行、OpenPLC 跨平台验证、六种方法对比和三项消融评价工艺语言。18 场原任务、六场 60 个配对输入，以及 S01、S08 的 OpenPLC 双端验证均已封存。 | [阶段说明](test1/README.md) · [数据集](test1/dataset/README.md) · [算法](test1/algorithm/README.md) · [结果](test1/results/README.md) · [文献](test1/papers/README.md) |
| **二 · 面向三维场景的工艺路径规划** | v10 的 18 份原始订单均通过工步核验。第二阶段 v3 有 17 场通过整单验证，S06 第四件升降受阻。 | [两阶段结果](test2/report/index.html) · [工艺落点](test2/algorithm/results/stage2-geometry-v3/figures/index.html) · [算法与复现](test2/README.md) |
| **三 · Agent 生成工艺 DSL 与程序鲁棒性验证** | 18 个已有可行配置上，第二轮首稿交付从 19/54 提至 54/54，无模型对照 18/18。18 份原自然失败稿中 10 份局部修好，加入重排和大改后 18 份通过。第一轮 240 条跨工况记录保留。 | [实验总览](test3/README.md) · [第二轮交互结果](test3/results/2026-12-16/index.html) · [源码与复核](test3/algorithm/OPTIMIZATION.md) · [原始工况](test3/results/2026-12-15/index.html) |

## 用 S01 区分规划证据与程序验证

按当前数据集编号，S01 由 R2 向 C3 分拣灰件，R1 向 C2 分拣棕件，空盘由 C1 退出。Ours 共享停位距 C1 入口约 1.1131 m。名义值及 −25 mm 偏移完成交付，+25 mm 偏移时控制器姿态误差超限。[工艺落点和执行记录](test2/algorithm/results/stage2-geometry-v3/S01/index.html) · [偏移试验](test2/algorithm/results/stage2-geometry-v3/tables/fixed-offsets.csv)

以上是研究点二用 S01 参考 DSL 验证规划点的结果。研究点三的三份 M 首稿在同一组离散停位下均完成交付。使用旧完成帧取代当前反馈时，出现无法确认停稳的情况。可对照[生成源码](test3/results/2026-12-15/programs/S01/M/process.py)、[名义验收](test3/results/2026-12-15/programs/S01/M/acceptance.json)和[工况证据](test3/results/2026-12-15/programs/S01/M/conditions.json)。

## 从 README 读到源码

1. **研究点一**　先读[第二章实验说明](test1/README.md)与[工作台设备契约](../apps/public/specs/device-contract.md)、[工艺语言](../apps/public/specs/dsl.md)。从 [S01 工艺](test1/dataset/scenes/S01/process.py)沿[场景编译器](../apps/scripts/build-scene-catalog.py)、[工作台放行规则](test1/algorithm/workbench/guard.ts)、[独立裁判](test1/algorithm/workbench/oracle.py)及 [ST 生成器](test1/algorithm/openplc/generate.py)阅读。
2. **研究点二**：先读 [研究 README](test2/README.md) 与 [输入格式](test2/dataset/README.md)。沿 [场景观测生成](test2/algorithm/src/stage1/prepare_scene.py) → [设备路线规划](test2/algorithm/src/stage1/planner.py) → [工艺点求解入口](test2/algorithm/src/stage2/planner.py) 阅读。要核对停位怎样选出，查看 [工作空间与 IK](test2/algorithm/src/stage2/rules/motion/arm_workspace.py)、[逐槽筛选](test2/algorithm/src/stage2/rules/motion/shared_pallet_stop.py) 和 [回放接口](test2/algorithm/src/stage2/replay.py)，再对照 [回归测试](test2/algorithm/tests/)。
3. **研究点三**从[实验设计](test3/docs/研究点三方案评估与实验设计.md)和[样本来源](test3/dataset/README.md)开始。沿[生成入口](test3/algorithm/ac3/generation/submit.py)、[诊断](test3/algorithm/ac3/verification/inspect_dsl.py)、[冻结回放](test3/algorithm/ac3/robustness/freeze.py)读到[实验结果与局限](test3/results/2026-12-15/README.md)。
