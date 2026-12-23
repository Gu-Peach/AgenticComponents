# 第二章图表与实测证据

[工作台结果](workbench/README.md) · [双端结果](openplc/README.md) · [复核说明](../algorithm/README.md)

图 2-14 的三幅子图与图 2-16 至图 2-18 均为 SVG。表 2-10 为可编辑的 Word 三线表，按 18 份原始订单逐一列出编译与任务结果。

| 论文位置 | 图表 | 证据 |
| --- | --- | --- |
| 2.3.1 | [图 2-14（a）三维资产](figures/图2-14a-三维资产集合.svg) · [（b）工艺场景](figures/图2-14b-工艺场景集合.svg) | [模型库](../../../apps/public/modles/) · [18 份场景输入](../dataset/scenes/) |
| 2.3.1 | [图 2-14（c）方法与输入](figures/图2-14c-配对实验的输入类别与方法组合.svg) · 表 2-8、表 2-9 | [六场任务要求](../dataset/workbench/实验用例矩阵.json) · [方法与检查设置](../dataset/workbench/protocol.json) · [456 组结果](workbench/matrix.csv) |
| 2.3.2 | [图 2-15 工业场景行为仿真平台的组成与执行流程](figures/图2-15-工业场景行为仿真平台的组成与执行流程.svg) | [S08 工艺程序](../dataset/scenes/S08/process.py) · [工作台行为引擎](../../../apps/src/runtime/engine/SceneRuntimeProgram.ts) · [三维位姿更新](../../../apps/src/renderer/bindSceneVisuals.ts) |
| 2.3.2 | [表 2-10 代码编译与任务完成情况](表2-10-代码编译与任务完成情况.docx) · [交互报告](workbench/report.html#orders) | [编译记录](workbench/environment.json) · [任务交付](workbench/scenes.csv) |
| 2.3.3 | [图 2-16 双端执行与独立核验](figures/图2-16-同一工艺控制树的双端执行与独立核验.svg) | [控制树至 ST 的实现](../algorithm/openplc/实现边界.md) · [生成的程序](openplc/programs/) |
| 2.3.3 | [图 2-17 双臂并行与漏焊放行](figures/图2-17-双臂并行与漏焊放行的双端对照.svg) · [表 2-11 逐例记录](openplc/table2-11.md) | [N 事件](openplc/trace_events_N.jsonl) · [P 事件](openplc/trace_events_P.jsonl) · [51 对轨迹](openplc/pair_verdicts.csv) |
| 2.3.4 | [表 2-12 六方法对比](workbench/defect-detection.csv) · [图 2-18 漏加工与发盘](figures/图2-18-漏加工时的发盘决策与交付结果.svg) | [设备请求、放行与实际离场](workbench/case-evidence.json) · [全部方法判定](workbench/summary.json) |
| 2.3.5 | [表 2-13 关键机制消融](workbench/ablations.csv) | [配对输入与结果](workbench/matrix.csv) · [封存原始回执](workbench/evidence.zip) |

工作台数据来自 2026-12-14 的三个有效批次。跨平台数据来自 2026-12-22 的 102 次正式运行。另行进行的 51 次 PLC 计时复验只用于解释调度间隔，详见[计时报告](openplc/计时复验.md)。静态拒绝、正常订单、程序缺陷、故障注入和负对照的分母各自独立。
