# 从章节论断找到原始证据

先读[设备契约](../../../../apps/public/specs/device-contract.md)、[工艺 DSL](../../../../apps/public/specs/dsl.md)和[研究总览](../../../../test/README.md)，再进入目标章。以下目录对应本地归档。换批次时重新读取协议和明细，数字不随章节模板继承。部分归档只存在于本机，路径打不开时如实记录，不以网页截图或另一轮汇总补数。

## 第二章 · 契约、语言与行为引擎

- [研究点一](../../../../test/test1/README.md)给出论文小节与实验分组。对照[契约校验与签名](../../../../apps/scripts/lib/device_library.py)和[场景编译器](../../../../apps/scripts/build-scene-catalog.py)。以 [S08 的分度调用](../../../../apps/public/scene/S08/process.py)为例，区分给定绝对目标角、[分度反馈](../../../../apps/src/devices/rotary_table/behavior.ts)和[独立任务验收](../../../../apps/public/scene/S08/task-spec.json)。
- [逐场表](../../../../test/test1/results/workbench/scenes.csv)按 `method` 筛选后以 `scene` 计原始订单，核对 `complete`、`stop`、`delivered`。同订单的多次回放只作为一致性依据。S06 受控停止时核对交付端的件数，不把中间入库数当成交付数。
- [双端明细](../../../../test/test1/results/platform_metrics.csv)区分 `case_id`、`rep`、`cohort`，主输入与负对照分列。双端一致可包含共同失败。交付、错交、检出缺陷和反馈误关联分别按[缺陷表](../../../../test/test1/results/workbench/defect-detection.csv)与[消融表](../../../../test/test1/results/workbench/ablations.csv)的对应单位报告，注明共同输入范围。

## 第三章 · 工步编排与工艺点求解

- [研究点二](../../../../test/test2/README.md)与[数据集](../../../../test/test2/dataset/README.md)规定订单组及编号。跨用工作台与图册时查同场映射，如 [S01](../../../../test/test2/dataset/S01/id-map.json)。从[工步编排](../../../../test/test2/algorithm/src/stage1/process_steps.py)追踪实际采用的分支。[v10 工步明细](../../../../test/test2/algorithm/results/stage1-process-steps-v10/summary.json)按 `scene_id / variant / group` 筛选，`plan_valid` 仅说明规划核验情况。
- 从[求解入口](../../../../test/test2/algorithm/src/stage2/planner.py)追到[逐槽求点](../../../../test/test2/algorithm/src/stage2/rules/motion/shared_pallet_stop.py)、[执行核验](../../../../test/test2/algorithm/src/stage2/assessment.py)和[归档测试](../../../../test/test2/algorithm/tests/test_stage2_archive.py)。v3 用参考程序核验候选参数。工作台配置的联合通过要求几何可行、参数绑定正确、动作核验无误及整单目标达成。仅导航配置单独说明，禁止将全配置的通过率称作整单交付率。
- [逐次运行](../../../../test/test2/algorithm/results/stage2-geometry-v3/tables/runs.csv)保留方法与种子。[统计程序](../../../../test/test2/algorithm/src/stage2/statistics_report.py)先在同场景、配置和方法内平均种子，再按配置等权，或先在各父场景内平均配置再按场景等权。[求解代价](../../../../test/test2/algorithm/results/stage2-geometry-v3/tables/search-costs.csv)中各时限对应几何可行率。发表配对点图时对照[方法比较](../../../../test/test2/algorithm/results/stage2-geometry-v3/comparison.json)核实所选子集。
- **同一失败有两份不同证据。** S06 原布局 Ours 的[点表](../../../../test/test2/algorithm/results/stage2-geometry-v3/S06/original/Ours/points.json)中 `errors` 的 `t42 / loaded_sweep` 支持求解时检测干涉。[诊断回放](../../../../test/test2/algorithm/results/stage2-geometry-v3/S06/original/Ours/replay.json)的 `error` 和 `final_state["world/state"].owners` 支持回放时第四件受阻。记录该候选与工况，不推断全部布局或全部轨迹均无解。

## 第四章 · 生成、修复与跨工况验证

- [任务基线](../../../../test/test3/docs/研究.md)中 3.1、3.2、3.3 是研究点三的子任务编号。沿[数据来源](../../../../test/test3/dataset/README.md)、[上游点表](../../../../test/test2/algorithm/results/stage2-geometry-v3/S01/original/Ours/points.json)、[任务书](../../../../apps/public/scene/S01/task-spec.json)、[集成测试](../../../../apps/tests/assembly/s01-integration.test.ts)核对交付目标，再找[生成程序自己的验收](../../../../test/test3/results/2026-12-15/programs/S01/M/acceptance.json)。
- [第二轮生成](../../../../test/test3/results/2026-12-16/tables/generation.csv)以 `case / trial` 数尝试，分别复算 `old_first`、`raw_pass`、`passed`，按 `source` 去重再谈程序种数。可行配置含 S06-low，原 S06 阻断另列。[修复明细](../../../../test/test3/results/2026-12-16/tables/repairs.csv)按 `kind` 和 `uid` 分组，交代开发集、看过样本后的追加试验，以及重排或大改所占比例。
- [第一轮工况](../../../../test/test3/results/2026-12-15/tables/conditions.csv)的 `case / program` 对应任务与冻结源码，另核对 `condition`、`expected`、`triggered` 和 `passed`。[冻结实现](../../../../test/test3/algorithm/ac3/robustness/freeze.py)还会核查输入、运行器及允许变化的条件。第一轮 240 条记录不能替代[第二轮](../../../../test/test3/results/2026-12-16/README.md)新程序的扰动试验。

## 证据表写法

每个关键方法判断、数值、图表和引文一行。用稳定编号关联修改记录。写仓库相对路径或文献标识、函数名或字段及筛选条件，必要时附输入哈希或复算命令。标明本次实际核验到哪一层，区分阅读汇总、复算归档、重新执行。未决项给出缺失材料、影响范围和已采取的降级表达。

| 编号与位置 | 论断及版本 | 来源与复核方法 | 结果和边界 |
|---|---|---|---|
| E1 · 第三章原布局对照 | v3 能力引导联合求解的原布局首次联合通过率 | `test/test2/algorithm/results/stage2-geometry-v3/tables/runs.csv`，筛选配置 `original`、方法 `Ours`，确认每场一行后统计 `首次联合通过=1` | 该版本明细为 17/18，S06 未通过。仅限参考程序与原布局 |

此行演示证据表粒度，使用时从仓库根目录复算当前归档。若场次不全、主键重复或状态异常，先核对协议和缺口。

```powershell
$rows = @(Import-Csv -Encoding UTF8 -LiteralPath 'test/test2/algorithm/results/stage2-geometry-v3/tables/runs.csv' |
    Where-Object { $_.配置 -eq 'original' -and $_.方法 -eq 'Ours' })
$rows | Group-Object 场景 | Format-Table Name,Count
$rows | Group-Object 首次联合通过 | Format-Table Name,Count
$rows | Where-Object { $_.首次联合通过 -ne '1' } | Format-Table 场景,首个失败原因
```
