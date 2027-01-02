# 开发方案记录

每轮开发建立独立文档，命名为 `编号-日期-主题.md`。文档包含需求、当前依据、实现方案、文件改动清单、验收标准和实施结论；计划与已完成结果明确区分。

| 编号 | 日期       | 主题                                                                                                             | 阶段                                                                          |
| ---- | ---------- | ---------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------- |
| 001  | 2026-10-29 | [公共模型资产、参数明细与接口可视化](001-2026-10-29-public-model-assets-and-interface-visualization.md)          | 已实现并验证                                                                  |
| 002  | 2026-10-29 | [模型移动与接口吸附](002-2026-10-29-model-transform-and-interface-snapping.md)                                   | 已实现并验证                                                                  |
| 003  | 2026-10-30 | [运行引擎架构与设备模板](003-2026-10-30-runtime-engine-and-device-templates.md)                                  | 首个接触输送闭环已实现并验证                                                  |
| 004  | 2026-10-30 | [行为与物理引擎前置知识](004-2026-10-30-behavior-and-physics-foundations.md)                                     | 声明式刚体与真实物料闭环已实现                                                |
| 005  | 2026-10-30 | [robot_UR10 建模与机械臂运行脚本](005-2026-10-30-robot-ur10-modeling-and-runtime.md)                             | 机械臂运动与固定约束抓放已实现并验证                                          |
| 006  | 2026-11-05 | [场景DSL、真实资产执行与PLC实时模块](006-2026-11-05-scene-dsl-runtime-and-live-plc.md)                           | 场景包、目录及契约模块基础已接入；真实场景执行待完成                          |
| 007  | 2026-11-05 | [工艺调度层与真实信号闭环](007-2026-11-05-process-scheduler-and-signal-loop.md)                                  | 调度与信号核心已接入；整场装配待完成                                          |
| 008  | 2026-11-06 | [通用场景运行装配器与S01整场闭环](008-2026-11-06-generic-scene-runtime-assembly.md)                              | 通用装配与 S01 候选仿真闭环已实现；见[实现说明](../scene-runtime-assembly.md) |
| 009  | 2026-11-06 | [统一条件表达式与场景实时梯形图](009-2026-11-06-condition-expressions-and-live-ladder.md)                        | 条件引擎、决策轨迹与只读梯形图已接入；S01 整场验收通过                        |
| 010  | 2026-11-17 | [S07 仓储设备绑定与滑轨契约](010-2026-11-17-s07-warehouse-contracts.md)                                          | 八个实体设备、十六格位与 DSL 已编译验证；运动和交接适配待实现                 |
| 011  | 2026-11-17 | [升降台虚拟交接、滑轨定位与仓储运行](011-2026-11-17-warehouse-runtime-and-semantic-targets.md)                   | 已接入候选仿真；单件/三件成功，原四件任务正确检测不可达                       |
| 012  | 2026-11-23 | [场景播放控制、动画刷新与 PLC 面板](012-2026-11-23-scene-playback-and-plc.md)                                    | 顶栏控制、播放倍率、逐帧位姿和独立 PLC 场景已接入，S02/S07 浏览器验证通过     |
| 016  | 2026-11-24 | [确定性 DSL、设备行为校验与滑轨挂载](016-2026-11-24-deterministic-dsl-and-device-mounts.md)                      | 场景参数迁移与滑轨挂载已接入                                                  |
| 017  | 2026-12-28 | [网页工作台的工业场景搭建、订单规划与 Agent 驱动仿真](017-2026-12-28-web-scene-planning-and-agent-simulation.md) | M1–M6 已接入 · [验收报告](evidence/017/index.html) · [五场景包](evidence/017/workcells.zip) |
| 018  | 2026-12-30 | [网页 Agent 对话、工具编排与工作台交互重构](018-2026-12-30-conversational-agent-and-tool-orchestration.md) | 已实现 · [场景验收 25/25](evidence/018/agent018-llm-20261230/index.html) · [输入](fixtures/018/cases.json) · [用量](evidence/018/agent018-llm-20261230/attempts.csv) · [联网实测](evidence/018/tavily-20261230/result.json) |
| 019  | 2026-12-30 | [普通对话下的订单决策、现场选型与执行修订](019-2026-12-30-autonomous-order-dialogue-and-recovery.md) | [两轮对比](evidence/019/index.html) · [修正版逐场结果](evidence/019/autonomy-019-final-20270102/index.html) · [121 条输入](fixtures/019/cases.json) · [生产构建时限对照](evidence/019/autonomy-019-20261230/production/bounds.json) |
| 020 | 2027-01-02 | [工作台助手联网搜索与答复复核](020-2027-01-02-assistant-web-search.md) | [操作说明](../workbench-assistant.md#020-联网搜索) · [真实检索回执](evidence/020/search-receipts.json) |
