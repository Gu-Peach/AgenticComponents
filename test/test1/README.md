# 研究点一 · 异构设备行为契约与工艺 DSL

从[实验报告](results/2026-12-14/README.md)、[六页结果册](results/2026-12-14/实验结果册.pdf)或[交互式逐例结果](results/2026-12-14/report.html)开始。当前被测对象是工作台 [设备契约](../../apps/public/specs/device-contract.md) 和 [工艺 DSL 0.4](../../apps/public/specs/dsl.md)。独立任务书与物理事件用于验收所有方法。

18 个原任务中，17 场完整交付，S06 在第四件带载升降前受控停止。S05 和 S08 删除必需工序后，原实现共错交 13 件。实验版 M 在放行前拦截了两类错交。为 SMACH 和行为树补写等强检查也能做到零错交。

| 需要了解的内容 | 入口 |
| --- | --- |
| 原任务、配对、消融和补充实验 | [逐场数据](results/2026-12-14/scenes.csv) · [逐例结果](results/2026-12-14/matrix.csv) · [补充对照](results/2026-12-14/extensions.csv) |
| FSM、行为树、SkiROS2、完整方法及消融如何比较 | [实施前设计](研究点一实验设计.md) · [外部接入范围](experiments/extensions/README.md) |
| 六个场景各自的原任务、合法变更、错误和反馈注入 | [60 个候选用例](实验用例矩阵.json) |
| 如何复算结论或重新运行 | [实验代码与命令](experiments/README.md) · [逐次运行索引](results/2026-12-14/runs.csv) · [证据归档](results/2026-12-14/evidence.zip) |
| 初期编译盘点、S01 差分和 S08 漏焊案例 | [先导记录](先导实验记录.md) · [先导复跑包](evidence/test1-dsl-pilot.zip) |
| 每篇论文如何验证、采用何种基线、本项目能借用哪些设计 | [论文导读与 PDF](papers/README.md) |
| 早期版本与证据 | [契约资料](docs/设备契约.md) · [声明式原型](dsl_new/README.md) · [符号验证实验](dsl/algorithm/docs/README.md) |

设计文档和候选清单保留实施前的研究假设与输入，实际结论以批次结果为准。新增放行机制只在实验目录启用。先导数据与早期符号验证各有独立的版本和适用范围。
