# 第二章实验证据与图表索引

[阶段说明](../README.md) · [工作台结果](workbench/README.md) · [OpenPLC 结果](openplc/README.md) · [复核程序](../algorithm/verify.py)

| 证据 | 日期 | 阅读与复核 |
| --- | --- | --- |
| 工作台整单、配对、消融、补充对照与变更 | 2026-12-14 | [结果册](workbench/实验结果册.pdf) · [交互查询](workbench/report.html) · [逐项记录](workbench/runs.csv) · [原始证据](workbench/evidence.zip) |
| 跨平台工艺树与 ST 执行 | 2026-12-22 | [结果册](openplc/V4实验结果册.pdf) · [工艺树和 ST 核验](openplc/index.html) · [51 对记录](openplc/pair_verdicts.csv) · [正式证据](openplc/evidence.zip) |
| 软 PLC 计时复验 | 2026-12-22 | [计时对照](openplc/计时复验.md) · [逐轮计数](openplc/checks/replication.csv) · [原始记录](openplc/timing-replication.zip) |

## 论文图与数据来源

[figures](figures/) 按论文第二章现有编号保存 12 张 SVG。图 2-3 是建模示意，放在[建模资料](../docs/fig2-3_behavior_contract_comparison.svg)中。

| 论文位置 | 图 | 数据入口 |
| --- | --- | --- |
| 2.3.1 | [图 2-14　场景和样本构成](figures/图2-14-场景选取与配对实验的样本构成.svg) | [60 个输入](../dataset/workbench/实验用例矩阵.json) · [456 个组合](workbench/matrix.csv) |
| 2.3.2 | [图 2-15　调用签名复用](figures/图2-15-设备行为调用签名的跨场景复用.svg) | [模板与行为声明](workbench/device-coverage.csv) · [表 2-11 统计来源](workbench/order-coverage.csv) · [签名矩阵](workbench/signature-reuse.csv) · [剔除场景](workbench/leave-one-out.csv) |
| 2.3.3 | [图 2-16　修改证据前后的判定](figures/图2-16-执行记录修改前后的验收判定.svg) | [86 项反例](workbench/ledger-controls.csv) · [语义与协议](workbench/micro.csv) · [固定反馈](workbench/open-loop.csv) |
| 2.3.3 | [图 2-17　原任务交付与重复性](figures/图2-17-原任务调用规模、重复回放与交付结果.svg) | [逐场明细](workbench/scenes.csv) · [54 项改名检查](workbench/renames.csv) |
| 2.3.4 | [图 2-18　程序缺陷的直接检出与错误交付](figures/图2-18-程序缺陷的直接检出与错误交付对照.svg) | [表 2-13](workbench/defect-detection.csv) · [配对结论](workbench/pairwise.csv) |
| 2.3.4 | [图 2-19　工序遗漏后的放行与交付](figures/图2-19-工序遗漏时的放行决策与交付事件时序.svg) | [关键工步和交付时刻](workbench/case-evidence.json) |
| 2.3.4 | [图 2-20　SkiROS2 与手写 ST](figures/图2-20-离线技能框架与结构化文本程序的补充验证.svg) | [20 个技能输入与 6 个 ST 输入](workbench/extensions.csv) |
| 2.3.4 | [图 2-21　三项机制消融](figures/图2-21-三项关键机制的逐场配对消融.svg) | [主矩阵](workbench/matrix.csv) · [每种方法的判定](workbench/summary.json) |
| 2.3.4 | [图 2-22　故障注入与停稳](figures/图2-22-六场运行故障的注入时刻与停止处置.svg) | [逐例运行索引](workbench/runs.csv) · [物理证据](workbench/evidence.zip) |
| 2.3.5 | [图 2-23　控制树的双端执行](figures/图2-23-同一工艺控制树的双端执行与独立核验.svg) | [表 2-14](openplc/table2-14.md) · [输入差异](openplc/variant-delta.csv) · [编译清单](openplc/deployment.csv) |
| 2.3.5 | [图 2-24　漏焊正反对照](figures/图2-24-S08%20漏焊工况下两端的放行决策与交付事件.svg) | [表 2-15](openplc/table2-15.md) · [N 事件](openplc/trace_events_N.jsonl) · [P 事件](openplc/trace_events_P.jsonl) |
| 2.3.5 | [图 2-25　双臂汇合与运行开销](figures/图2-25-S01%20双臂并行汇合与软%20PLC%20运行开销.svg) | [逐件验收](openplc/assessments.json) · [扫描统计](openplc/plc_runtime_metrics.csv) · [异常间隔](openplc/overruns.csv) |

表 2-8 至表 2-10 的验证维度、六场任务和各方法设置见[阶段说明](../README.md)。表 2-12 的验收手写例见[13 项测试](../algorithm/workbench/test_oracle.py)。表 2-14 的 22 项变更由[18 项原有变更](workbench/changes.csv)和[4 项追加输入的四种方法核验](workbench/transfer.csv)组成。
